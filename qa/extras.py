"""Comandos por stack, planes de consulta de BD y comparación de rendimiento."""
import glob
import json
import os
import subprocess

from . import records
from .policy import get


def exec_stack(policy, stacks, suite, kind, name, quiet_missing=False):
    recorded = False
    for stack in stacks:
        cfg_stack = policy["stacks"].get(stack["stack"], {})
        cmd = (cfg_stack.get("commands") or {}).get(kind)
        if not cmd or not cmd.get("run"):
            continue
        where = "" if stack["dir"] == "." else f" ({stack['dir']})"
        label = f"{name} · {stack['stack']}{where}"
        when = cmd.get("when") or []
        if when and not any(glob.glob(os.path.join(stack["dir"], w)) for w in when):
            records.add(suite, label, "skip", False, f"No se encontró {', '.join(when)}")
            recorded = True
            continue
        prepare = cfg_stack.get("prepare", "") if cmd.get("prepare", True) else ""
        script = "set -eo pipefail\n" + (prepare.strip() + "\n" if prepare else "") + cmd["run"]
        os.environ["QA_STACK_DIR"] = stack["dir"]
        records.run_cmd(suite, label, ["bash", "-c", script], cwd=stack["dir"], blocking=cmd.get("blocking", True))
        recorded = True
    if not recorded and not quiet_missing:
        records.add(suite, name, "skip", False, f"Ningún stack define el comando «{kind}» en la política.")
    return 0


def setup_custom(policy, stacks):
    """Instala toolchains de stacks sin acción de setup integrada (clave stacks.<stack>.setup)."""
    code = 0
    for name in sorted({s["stack"] for s in stacks}):
        script = (policy["stacks"].get(name) or {}).get("setup")
        if not script:
            continue
        print(f"::group::Setup {name}", flush=True)
        proc = subprocess.run(["bash", "-c", "set -eo pipefail\n" + script])
        print("::endgroup::", flush=True)
        if proc.returncode != 0:
            print(f"::error::Falló el setup del stack {name}")
            code = 1
    return code


def _walk(plan):
    yield plan
    for child in plan.get("Plans", []) or []:
        yield from _walk(child)


def db_explain(policy, container):
    path = get(policy, "database.explain_file", "")
    if not path or not os.path.exists(path):
        records.add("bd", "Planes de consulta críticos", "skip", False, "database.explain_file no configurado")
        return 0
    large = set(get(policy, "database.large_tables", []) or [])
    with open(path, encoding="utf-8") as fh:
        chunks = [q.strip() for q in fh.read().split(";")]
    queries = [q for q in chunks if q and not all(line.strip().startswith("--") for line in q.splitlines())]
    problems = []
    for i, query in enumerate(queries, 1):
        proc = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", "qa", "-qAt", "-v", "ON_ERROR_STOP=1"],
            input=f"SET enable_seqscan = off;\nEXPLAIN (FORMAT JSON) {query};\n", capture_output=True, text=True,
        )
        if proc.returncode != 0:
            problems.append(f"Consulta {i}: {proc.stderr.strip()[:300]}")
            continue
        plan = json.loads(proc.stdout)[0]["Plan"]
        for node in _walk(plan):
            if node.get("Node Type") == "Seq Scan" and (not large or node.get("Relation Name") in large):
                problems.append(f"Consulta {i}: Seq Scan sobre {node.get('Relation Name')} (falta un índice utilizable)")
    records.add("bd", "Planes de consulta críticos", "fail" if problems else "ok", True,
                "\n".join(problems) or f"{len(queries)} consultas sin full scan en tablas grandes")
    return 0


def perf_compare(summary_path, baseline_path, max_pct):
    def p95(path):
        with open(path, encoding="utf-8") as fh:
            return float(json.load(fh)["metrics"]["http_req_duration"]["p(95)"])

    if not os.path.exists(baseline_path):
        records.add("rendimiento", "p95 frente a la línea base", "skip", False, "Sin línea base en la rama destino")
        return 0
    current, base = p95(summary_path), p95(baseline_path)
    delta = (current - base) * 100.0 / base if base else 0.0
    records.add("rendimiento", "p95 frente a la línea base", "fail" if delta > max_pct else "ok", True,
                f"p95 {current:.0f} ms vs {base:.0f} ms ({delta:+.1f} %, máximo +{max_pct} %)")
    return 0



_LEVEL = {"error": "error", "warning": "warning", "warn": "warning", "note": "info", "info": "info",
          "none": "info", "critical": "error", "high": "error", "medium": "warning", "low": "info"}


def findings_gate(path, levels):
    """Falla si hay hallazgos en los niveles bloqueantes (error, warning, info).

    Acepta la salida JSON de Semgrep (extra.severity) o un SARIF (level del resultado o de la regla).
    Todos los hallazgos se publican igual en Code scanning; aquí solo se decide qué bloquea."""
    block = {_LEVEL.get(x.strip().lower(), x.strip().lower()) for x in levels if x.strip()}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"No se pudo leer {path}: {exc}")
        return 1
    items = []  # (nivel, regla, ubicación)
    if "runs" in data:
        for run in data.get("runs", []):
            rules = {r.get("id"): (r.get("defaultConfiguration") or {}).get("level", "warning")
                     for r in (run.get("tool", {}).get("driver", {}).get("rules") or [])}
            for res in run.get("results", []):
                loc = (res.get("locations") or [{}])[0].get("physicalLocation", {})
                where = f"{loc.get('artifactLocation', {}).get('uri', '?')}:{loc.get('region', {}).get('startLine', '?')}"
                items.append((res.get("level") or rules.get(res.get("ruleId"), "warning"), res.get("ruleId") or "", where))
    else:
        for res in data.get("results", []):
            items.append((res.get("extra", {}).get("severity", "WARNING"), res.get("check_id", ""),
                          f"{res.get('path', '?')}:{res.get('start', {}).get('line', '?')}"))
    count = {}
    lines = []
    for level, rule, where in items:
        level = _LEVEL.get(str(level).lower(), "warning")
        count[level] = count.get(level, 0) + 1
        if level in block:
            lines.append(f"  [{level}] {rule.split('.')[-1]} en {where}")
    print("Hallazgos por nivel: " + (", ".join(f"{k}={v}" for k, v in sorted(count.items())) or "ninguno"))
    print("Bloquean: " + ", ".join(sorted(block)))
    if lines:
        print("\n".join(lines))
        return 1
    return 0
