"""Validador de cobertura: lee el reporte nativo de cada stack, lo normaliza a Cobertura y aplica la política."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from . import jira, records
from .plan import compare_ref, load_event, match
from .policy import get, evaluate, resolve

SUITE = "cobertura"


# ---------- lectura de formatos ----------

def sniff(path):
    with open(path, encoding="utf-8", errors="ignore") as fh:
        head = fh.read(4096)
    if head.startswith("mode:"):
        return "gocover"
    if re.search(r"^(TN|SF):", head, re.M) and "<" not in head[:10]:
        return "lcov"
    if "<report" in head:
        return "jacoco"
    if "<coverage" in head:
        return "clover" if "clover=" in head or "<project" in head else "cobertura"
    return None


def _rel(repo, path):
    return os.path.relpath(os.path.abspath(path), os.path.abspath(repo)).replace(os.sep, "/")


def _put(data, key, line, hits):
    lines = data.setdefault(key, {})
    lines[line] = max(lines.get(line, 0), hits)


def parse_lcov(path, repo, base_dir):
    data, current = {}, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if line.startswith("SF:"):
                sf = line[3:]
                full = sf if os.path.isabs(sf) else os.path.join(base_dir, sf)
                current = _rel(repo, full)
                data.setdefault(current, {})
            elif line.startswith("DA:") and current:
                parts = line[3:].split(",")
                _put(data, current, int(parts[0]), int(float(parts[1])))
            elif line == "end_of_record":
                current = None
    return data


def parse_gocover(path, repo, base_dir):
    module = ""
    gomod = os.path.join(base_dir, "go.mod")
    if os.path.exists(gomod):
        with open(gomod, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("module "):
                    module = line.split()[1].strip()
                    break
    data = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("mode:"):
                continue
            fname, rest = line.rsplit(":", 1)
            rng, _stmts, count = rest.split()
            start, end = rng.split(",")
            first, last = int(start.split(".")[0]), int(end.split(".")[0])
            rel = fname[len(module) + 1:] if module and fname.startswith(module + "/") else fname
            full = rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
            key = _rel(repo, full)
            for n in range(first, last + 1):
                _put(data, key, n, int(count))
    return data


def parse_jacoco(path, repo, base_dir, source_roots):
    parts = os.path.abspath(path).split(os.sep)
    module = None
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] in ("target", "build"):
            module = os.sep.join(parts[:i]) or os.sep
            break
    module = module or os.path.abspath(base_dir)
    roots = [os.path.join(module, r) for r in source_roots] or [module]
    data = {}
    root = ET.parse(path).getroot()
    for pkg in root.iter("package"):
        pname = pkg.get("name", "")
        for sf in pkg.findall("sourcefile"):
            rel_src = os.path.join(pname, sf.get("name")) if pname else sf.get("name")
            full = next((os.path.join(r, rel_src) for r in roots if os.path.exists(os.path.join(r, rel_src))),
                        os.path.join(roots[0], rel_src))
            key = _rel(repo, full)
            data.setdefault(key, {})
            for ln in sf.findall("line"):
                _put(data, key, int(ln.get("nr")), 1 if int(ln.get("ci", 0)) > 0 else 0)
    return data


def parse_cobertura(path, repo, base_dir):
    root = ET.parse(path).getroot()
    candidates = []
    for src in root.iter("source"):
        text = (src.text or "").strip()
        if text:
            candidates.append(text if os.path.isabs(text) else os.path.join(base_dir, text))
    candidates.append(base_dir)
    data = {}
    for cls in root.iter("class"):
        fname = cls.get("filename")
        lines = cls.find("lines")
        if not fname or lines is None:
            continue
        if os.path.isabs(fname):
            full = fname
        else:
            full = next((os.path.join(c, fname) for c in candidates if os.path.exists(os.path.join(c, fname))),
                        os.path.join(candidates[0], fname))
        key = _rel(repo, full)
        data.setdefault(key, {})
        for ln in lines.findall("line"):
            _put(data, key, int(ln.get("number")), int(float(ln.get("hits", 0))))
    return data


def parse(path, repo, base_dir, source_roots=()):
    fmt = sniff(path)
    if fmt == "lcov":
        return fmt, parse_lcov(path, repo, base_dir)
    if fmt == "gocover":
        return fmt, parse_gocover(path, repo, base_dir)
    if fmt == "jacoco":
        return fmt, parse_jacoco(path, repo, base_dir, list(source_roots))
    if fmt == "cobertura":
        return fmt, parse_cobertura(path, repo, base_dir)
    raise ValueError(f"Formato no soportado ({fmt or 'desconocido'}): {path}. Use Cobertura, JaCoCo, LCOV o go cover.")


def merge(target, data):
    for key, lines in data.items():
        for n, hits in lines.items():
            _put(target, key, n, hits)
    return target


def totals(data):
    total = sum(len(lines) for lines in data.values())
    covered = sum(1 for lines in data.values() for h in lines.values() if h > 0)
    return covered, total


def pct(covered, total):
    return round(covered * 100.0 / total, 2) if total else 0.0


def write_cobertura(data, out, repo="."):
    covered, total = totals(data)
    root = ET.Element("coverage", {
        "line-rate": f"{(covered / total) if total else 0:.4f}", "branch-rate": "0",
        "lines-covered": str(covered), "lines-valid": str(total),
        "version": "qa-platform", "timestamp": str(int(time.time() * 1000)),
    })
    ET.SubElement(ET.SubElement(root, "sources"), "source").text = os.path.abspath(repo)
    packages = ET.SubElement(root, "packages")
    by_dir = {}
    for key in sorted(data):
        by_dir.setdefault(os.path.dirname(key) or ".", []).append(key)
    for directory, files in by_dir.items():
        c, t = totals({f: data[f] for f in files})
        pkg = ET.SubElement(packages, "package", {"name": directory, "line-rate": f"{(c / t) if t else 0:.4f}"})
        classes = ET.SubElement(pkg, "classes")
        for f in files:
            c, t = totals({f: data[f]})
            cls = ET.SubElement(classes, "class", {
                "name": os.path.basename(f), "filename": f,
                "line-rate": f"{(c / t) if t else 0:.4f}", "branch-rate": "0",
            })
            ET.SubElement(cls, "methods")
            lines_el = ET.SubElement(cls, "lines")
            for n in sorted(data[f]):
                ET.SubElement(lines_el, "line", {"number": str(n), "hits": str(data[f][n])})
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    ET.ElementTree(root).write(out, encoding="utf-8", xml_declaration=True)
    return covered, total


# ---------- comandos ----------

def collect(policy, stacks, out, repo="."):
    """Lee los reportes de cada stack, los consolida y guarda a qué stack pertenece cada archivo."""
    merged, found, owner = {}, [], {}
    for stack in stacks:
        cfg = policy["stacks"].get(stack["stack"], {})
        paths = set()
        for pattern in cfg.get("reports", []):
            for f in glob.glob(os.path.join(repo, stack["dir"], pattern), recursive=True):
                if "node_modules" not in f.split(os.sep):
                    paths.add(os.path.normpath(f))
        for f in sorted(paths):
            try:
                fmt, data = parse(f, repo, os.path.join(repo, stack["dir"]), cfg.get("source_roots", []))
            except (ValueError, ET.ParseError) as exc:
                records.add(SUITE, f"Lectura de {f}", "fail", True, str(exc))
                continue
            merge(merged, data)
            for key in data:
                owner.setdefault(key, stack["stack"])
            found.append({"file": _rel(repo, f), "format": fmt, "stack": stack["stack"]})
    excludes = get(policy, "coverage.exclude", []) or []
    merged = {k: v for k, v in merged.items() if v and not any(match(k, g) for g in excludes)}
    if not found:
        records.add(SUITE, "Reportes de cobertura", "fail", True,
                    "No se encontraron reportes. Revise 'reports' del stack en la política y que las pruebas generen cobertura.")
        return 0
    covered, total = write_cobertura(merged, out, repo)
    with open(os.path.join(os.path.dirname(os.path.abspath(out)), "stack-map.json"), "w", encoding="utf-8") as fh:
        json.dump({k: owner[k] for k in merged}, fh, ensure_ascii=False)
    records.add(SUITE, "Reportes de cobertura", "ok", False,
                f"{len(found)} reporte(s): " + ", ".join(f"{x['file']} ({x['stack']}, {x['format']})" for x in found))
    print(f"Cobertura consolidada: {covered}/{total} líneas en {len(merged)} archivos → {out}")
    return 0


def _diff_cover_bin():
    candidate = os.path.join(os.path.dirname(sys.executable), "diff-cover")
    return candidate if os.path.exists(candidate) else (shutil.which("diff-cover") or "diff-cover")


def diff_stats(xml_path, ref, out_dir):
    """Líneas nuevas cubiertas y sin cubrir por archivo (diff-cover contra ref)."""
    if not ref:
        return None, ""
    json_path = os.path.join(out_dir, "diff-cover.json")
    md_path = os.path.join(out_dir, "diff-cover.md")
    proc = subprocess.run(
        [_diff_cover_bin(), xml_path, "--compare-branch", ref, "--format", f"json:{json_path},markdown:{md_path}"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not os.path.exists(json_path):
        print(proc.stdout + proc.stderr)
        return None, ""
    with open(json_path, encoding="utf-8") as fh:
        report = json.load(fh)
    md = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
    stats = {f: (len(v.get("covered_lines") or []), len(v.get("violation_lines") or []))
             for f, v in (report.get("src_stats") or {}).items()}
    return stats, md


def new_code_pct(stats, files=None):
    if stats is None:
        return None
    selected = [v for f, v in stats.items() if files is None or f in files]
    covered = sum(c for c, _ in selected)
    missing = sum(m for _, m in selected)
    return pct(covered, covered + missing) if covered + missing else None


def check_exception(policy, event):
    exc = get(policy, "coverage.exceptions", {}) or {}
    pr = event.get("pull_request") or {}
    labels = [label.get("name") for label in pr.get("labels", [])]
    if not exc.get("label") or exc["label"] not in labels:
        return False, ""
    m = re.search(exc.get("body_pattern", r"Excepci[oó]n-QA:\s*([A-Z][A-Z0-9]+-[0-9]+)"), pr.get("body") or "")
    if not m:
        return False, f"Tiene la etiqueta «{exc['label']}» pero el PR no indica el ticket de excepción."
    key = m.group(1)
    status = jira.issue_status(key)
    if status is None:
        if exc.get("require_jira", True):
            return False, f"Excepción {key} no aplicada: no se pudo verificar su aprobación en Jira."
        return True, f"Excepción {key} aceptada sin verificar su estado (Jira no configurado)."
    ok = status in (exc.get("approved_statuses") or [])
    return ok, f"Excepción {key} en estado «{status}»" + ("" if ok else " (no aprobada)")


def _load_json(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def gate(policy, xml_path, repo="."):
    """Aplica la política de cobertura por stack: cada tecnología con sus umbrales según la rama."""
    out_dir = records.suite_dir(SUITE)
    if not os.path.exists(xml_path):
        return 0
    data = parse_cobertura(xml_path, repo, repo)
    owner = _load_json(os.path.join(os.path.dirname(os.path.abspath(xml_path)), "stack-map.json"))
    groups = {}
    for f in data:
        groups.setdefault(owner.get(f), set()).add(f)

    event = load_event()
    base = os.environ.get("QA_BASE_REF", "")
    head = os.environ.get("QA_HEAD_REF", "") or base
    ref = compare_ref(base, event)
    stats, diff_md = diff_stats(xml_path, ref, out_dir)
    baseline = _load_json(os.environ.get("QA_COVERAGE_BASELINE", ""))
    exception, exc_note = check_exception(policy, event)
    tolerance = float(get(policy, "coverage.no_decrease_tolerance", 0.0) or 0.0)

    summary = {"compare_ref": ref, "exception": exc_note, "stacks": {}}
    any_exception = False
    for stack in sorted(groups, key=lambda s: s or ""):
        files = groups[stack]
        global_pct = pct(*totals({f: data[f] for f in files}))
        new_pct = new_code_pct(stats, files)
        base_pct = (baseline.get("stacks") or {}).get(stack) if stack else baseline.get("global")
        rule = resolve(policy, head, base or None, stack)
        result = evaluate(rule, global_pct, new_pct, base_pct, tolerance, exception)
        any_exception = any_exception or result["exception_applied"]
        suffix = f" · {stack}" if stack else ""
        for c in result["checks"]:
            value = "s/d" if c["value"] is None else f"{c['value']:.2f} %"
            detail = f"{value} (meta {c['target']}; reglas: {', '.join(rule['patterns'])})"
            if c.get("note"):
                detail += f". {c['note']}"
            status = "ok" if c["ok"] else ("fail" if c["blocking"] else "warn")
            if not c["ok"] and c["blocking"] and result["exception_applied"]:
                status = "warn"
                detail += f". {exc_note}"
            records.add(SUITE, c["name"] + suffix, status, c["blocking"], detail)
        summary["stacks"][stack or "todos"] = {"global": global_pct, "new_code": new_pct, "baseline": base_pct,
                                               "rule": rule, "passed": result["passed"]}
    if exc_note and not any_exception:
        records.add(SUITE, "Excepción de cobertura", "warn", False, exc_note)

    overall = pct(*totals(data))
    summary["global"] = overall
    summary["new_code"] = new_code_pct(stats)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "coverage-baseline.json"), "w", encoding="utf-8") as fh:
        json.dump({"global": overall,
                   "stacks": {k: v["global"] for k, v in summary["stacks"].items() if k != "todos"},
                   "sha": os.environ.get("GITHUB_SHA", ""), "ref": head}, fh)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary and diff_md:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write("<details><summary>Detalle de cobertura del código nuevo</summary>\n\n" + diff_md + "\n</details>\n\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0
