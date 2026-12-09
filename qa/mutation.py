"""Pruebas de mutación sobre el código cambiado.

La cobertura dice qué líneas ejecutaron las pruebas; la mutación dice si las pruebas detectan un error
en esas líneas. Se inyectan cambios pequeños (un < por <=, un + por -, un return distinto) y se corre la
suite: si sigue en verde, el mutante «sobrevive» y esa línea no está realmente verificada.

- Java: PIT (requiere pitest-maven en el pom; ver docs). Lee target/pit-reports/mutations.xml.
- Angular / JS: Stryker (requiere stryker.config.*). Lee reports/mutation/mutation.json.
- Python: mutador integrado (AST) que muta solo las líneas cambiadas y corre pytest por mutante.

El puntaje se calcula solo sobre las líneas agregadas o modificadas en el PR. La auditoría programada
(QA_MUTACION_COMPLETA=1) muta todo el código de producción y solo informa: da la línea base del repo.
"""
import ast
import glob
import hashlib
import json
import os
import subprocess
import time
import xml.etree.ElementTree as ET

from . import gitdiff, records
from .plan import compare_ref, load_event, match
from .policy import deep_merge, get

SUITE = "mutacion"
KILLED = {"KILLED", "TIMED_OUT", "Killed", "Timeout", "killed", "timeout"}
REPORT_ARTIFACT = "qa-mutacion-reporte"
LIVE = {"SURVIVED", "NO_COVERAGE", "Survived", "NoCoverage", "survived", "no_coverage"}


# ---------- lectura de reportes ----------

def _module_dir(report_path):
    parts = os.path.abspath(report_path).split(os.sep)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] in ("target", "build"):
            return os.sep.join(parts[:i]) or os.sep
    return os.path.dirname(os.path.abspath(report_path))


def parse_pit(path, repo, source_roots):
    module = _module_dir(path)
    out = []
    for m in ET.parse(path).getroot().iter("mutation"):
        cls = (m.findtext("mutatedClass") or "").split("$")[0]
        pkg = cls.rsplit(".", 1)[0].replace(".", "/") if "." in cls else ""
        src = os.path.join(pkg, m.findtext("sourceFile") or "")
        full = next((os.path.join(module, r, src) for r in source_roots
                     if os.path.exists(os.path.join(module, r, src))),
                    os.path.join(module, source_roots[0] if source_roots else "", src))
        out.append({"file": os.path.relpath(full, repo).replace(os.sep, "/"),
                    "line": int(m.findtext("lineNumber") or 0),
                    "status": m.get("status", ""),
                    "mutator": (m.findtext("mutator") or "").rsplit(".", 1)[-1]})
    return out


def parse_stryker(path, repo, base_dir):
    with open(path, encoding="utf-8") as fh:
        report = json.load(fh)
    root = report.get("projectRoot") or base_dir
    out = []
    for fname, data in (report.get("files") or {}).items():
        full = fname if os.path.isabs(fname) else os.path.join(root, fname)
        rel = os.path.relpath(full, repo).replace(os.sep, "/")
        for mut in data.get("mutants", []):
            out.append({"file": rel, "line": int(((mut.get("location") or {}).get("start") or {}).get("line", 0)),
                        "status": mut.get("status", ""), "mutator": mut.get("mutatorName", "")})
    return out


# ---------- mutador de Python ----------

_SWAP_CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
             ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
             ast.In: ast.NotIn, ast.NotIn: ast.In}
_SWAP_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult,
             ast.FloorDiv: ast.Mult, ast.Mod: ast.Mult}


def _candidates(tree, lines):
    """(nodo, descripción, función que aplica el cambio) para nodos en las líneas indicadas."""
    out = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", None)
        if line not in lines:
            continue
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in _SWAP_CMP:
                    new = _SWAP_CMP[type(op)]
                    out.append((line, f"{type(op).__name__}→{new.__name__}",
                                lambda n=node, i=i, new=new: n.ops.__setitem__(i, new())))
        elif isinstance(node, ast.BinOp) and type(node.op) in _SWAP_BIN:
            new = _SWAP_BIN[type(node.op)]
            out.append((line, f"{type(node.op).__name__}→{new.__name__}",
                        lambda n=node, new=new: setattr(n, "op", new())))
        elif isinstance(node, ast.BoolOp):
            new = ast.Or if isinstance(node.op, ast.And) else ast.And
            out.append((line, f"{type(node.op).__name__}→{new.__name__}",
                        lambda n=node, new=new: setattr(n, "op", new())))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            out.append((line, f"{node.value}→{not node.value}",
                        lambda n=node: setattr(n, "value", not n.value)))
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float) and not isinstance(node.value, bool):
            out.append((line, f"{node.value}→{node.value}+1", lambda n=node: setattr(n, "value", n.value + 1)))
        elif isinstance(node, ast.Return) and node.value is not None:
            out.append((line, "return→None", lambda n=node: setattr(n, "value", ast.Constant(value=None))))
        elif isinstance(node, ast.If):
            out.append((line, "if→not if", lambda n=node: setattr(n, "test", ast.UnaryOp(op=ast.Not(), operand=n.test))))
    return out


def _clear_pyc(path):
    cache = os.path.join(os.path.dirname(path), "__pycache__")
    stem = os.path.splitext(os.path.basename(path))[0]
    for pyc in glob.glob(os.path.join(cache, f"{stem}.*.pyc")):
        try:
            os.remove(pyc)
        except OSError:
            pass


def run_python(changed, test_cmd, max_mutants, budget_s, per_mutant_s, cwd=".", compile_cmd="python -m py_compile"):
    """Muta las líneas cambiadas de cada .py y corre test_cmd; devuelve la lista de mutantes."""
    plan = []
    for path, lines in sorted(changed.items()):
        full = os.path.join(cwd, path)
        if not os.path.exists(full):
            continue
        source = open(full, encoding="utf-8").read()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for idx, (line, desc, _apply) in enumerate(_candidates(tree, lines)):
            plan.append((path, idx, line, desc))
    if len(plan) > max_mutants:  # muestra determinista y repartida
        plan.sort(key=lambda p: hashlib.sha1(f"{p[0]}:{p[2]}:{p[3]}:{p[1]}".encode()).hexdigest())
        plan = sorted(plan[:max_mutants])
    results, start = [], time.time()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for path, idx, line, desc in plan:
        if time.time() - start > budget_s:
            results.append({"file": path, "line": line, "status": "SKIPPED", "mutator": desc})
            continue
        full = os.path.join(cwd, path)
        original = open(full, encoding="utf-8").read()
        tree = ast.parse(original)
        _candidates(tree, changed[path])[idx][2]()
        mutated = ast.unparse(ast.fix_missing_locations(tree))
        try:
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            _clear_pyc(full)
            # El mutante debe compilar con el Python del proyecto; si no, no cuenta (evita falsos «detectados»).
            check = subprocess.run(["bash", "-c", f'{compile_cmd} "$1"', "_", path], cwd=cwd, env=env,
                                   capture_output=True)
            if check.returncode != 0:
                status = "COMPILE_ERROR"
            else:
                try:
                    proc = subprocess.run(["bash", "-c", test_cmd], cwd=cwd, env=env, capture_output=True,
                                          timeout=per_mutant_s)
                    status = "SURVIVED" if proc.returncode == 0 else "KILLED"
                except subprocess.TimeoutExpired:
                    status = "TIMED_OUT"
        finally:
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(original)
            _clear_pyc(full)
        results.append({"file": path, "line": line, "status": status, "mutator": desc})
        print(f"{status:13} {path}:{line} {desc}", flush=True)
    return results


# ---------- evaluación ----------

def score(mutants):
    killed = sum(1 for m in mutants if m["status"] in KILLED)
    live = sum(1 for m in mutants if m["status"] in LIVE)
    return (round(killed * 100.0 / (killed + live), 2) if killed + live else None), killed, live


def _policy_for(policy, stack):
    override = get(policy, f"mutation.by_stack.{stack}") or {}
    return deep_merge(policy.get("mutation", {}), override)


def collect_reports(policy, stacks, repo="."):
    """Lee los reportes de PIT y Stryker generados por los comandos «mutation» de cada stack."""
    found = []
    for stack in stacks:
        cfg = policy["stacks"].get(stack["stack"], {})
        for pattern in cfg.get("mutation_reports", []):
            for path in glob.glob(os.path.join(repo, stack["dir"], pattern), recursive=True):
                if "node_modules" in path.split(os.sep):
                    continue
                if path.endswith(".xml"):
                    muts = parse_pit(path, repo, cfg.get("source_roots", ["src/main/java"]))
                else:
                    muts = parse_stryker(path, repo, os.path.join(repo, stack["dir"]))
                found.append((stack["stack"], muts))
    py = os.path.join(records.suite_dir(SUITE), "python-mutants.json")
    if os.path.exists(py):
        found.append(("python", json.load(open(py, encoding="utf-8"))))
    return found


def full_audit():
    """Auditoría programada: muta todo el código de producción en vez de solo las líneas del PR."""
    return os.environ.get("QA_MUTACION_COMPLETA", "") in ("1", "true", "True")


def gate(policy, stacks, repo="."):
    audit = full_audit()
    ref = None if audit else compare_ref(os.environ.get("QA_BASE_REF", ""), load_event())
    diff = {} if audit else (gitdiff.changes(ref) or {})
    summary = {}
    reports = collect_reports(policy, stacks, repo)
    if not reports:
        records.add(SUITE, "Puntaje de mutación", "skip", False, "Ningún stack generó reporte de mutación")
        return 0
    by_stack = {}
    for stack, muts in reports:
        by_stack.setdefault(stack, []).extend(muts)
    for stack, muts in sorted(by_stack.items()):
        cfg = _policy_for(policy, stack)
        on_diff = [m for m in muts if m["line"] in (diff.get(m["file"], {}).get("added") or set())] if diff else muts
        value, killed, live = score(on_diff)
        survivors = [m for m in on_diff if m["status"] in LIVE][:15]
        scope = "en todo el código" if audit else "en líneas cambiadas"
        detail = f"{killed} detectados, {live} sobrevivientes {scope}"
        if survivors:
            detail += "\nSobrevivientes (agregue o fortalezca pruebas):\n" + "\n".join(
                f"{m['file']}:{m['line']} {m['mutator']} ({m['status']})" for m in survivors)
            detail += "\n" + (f"Detalle de cada mutante: python-mutants.json en el artefacto «qa-result-{SUITE}»."
                              if stack == "python" else
                              f"Reporte HTML línea por línea: artefacto «{REPORT_ARTIFACT}» de esta ejecución.")
        minimum = float(cfg.get("min_score", 60))
        # La auditoría informa la línea base del repo; lo que bloquea es el puntaje de cada PR.
        blocking = bool(cfg.get("blocking", False)) and not audit
        name = f"{'Auditoría de mutación' if audit else 'Puntaje de mutación'} · {stack}"
        if value is None:
            records.add(SUITE, name, "skip", False,
                        "Sin mutantes en el código" if audit else "Sin mutantes en las líneas cambiadas")
        else:
            ok = value >= minimum
            records.add(SUITE, name, "ok" if ok else ("fail" if blocking else "warn"),
                        blocking, f"{value:.1f} % (mínimo {minimum:.0f} %). {detail}")
        summary[stack] = {"score": value, "killed": killed, "survived": live, "alcance": "completo" if audit else "pr"}
    with open(os.path.join(records.suite_dir(SUITE), "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    return 0


def _all_python(prefix, excludes):
    """Todas las líneas de los .py versionados del stack (auditoría completa)."""
    out = subprocess.run(["git", "ls-files", "*.py"], capture_output=True, text=True).stdout.split()
    found = {}
    for path in out:
        if not path.startswith(prefix) or any(match(path, g) for g in excludes):
            continue
        try:
            n = sum(1 for _ in open(path, encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if n:
            found[path] = {"added": set(range(1, n + 1))}
    return found


def python_command(policy, stack_dir="."):
    """Ejecuta el mutador de Python sobre los .py cambiados del stack (sin pruebas)."""
    prefix = "" if stack_dir in (".", "") else stack_dir.rstrip("/") + "/"
    excludes = get(policy, "mutation.exclude", []) or []
    audit = full_audit()
    if audit:
        diff = _all_python(prefix, excludes)
    else:
        ref = compare_ref(os.environ.get("QA_BASE_REF", ""), load_event())
        diff = gitdiff.changes(ref)
        if not diff:
            print("Sin rama de comparación: la mutación solo corre en pull requests.")
            return 78
    changed = {}
    for path, info in diff.items():
        if not path.endswith(".py") or not path.startswith(prefix) or not info["added"]:
            continue
        if any(match(path, g) for g in excludes):
            continue
        changed[path[len(prefix):]] = info["added"]
    if not changed:
        print("No hay código Python de producción cambiado.")
        return 78
    cfg = _policy_for(policy, "python")
    if audit:
        cfg = deep_merge(cfg, get(policy, "mutation.auditoria", {}) or {})
    results = run_python(changed, os.environ.get("QA_MUTATION_TEST_CMD", "python -m pytest -x -q -p no:cacheprovider"),
                         int(cfg.get("max_mutants", 60)), int(cfg.get("budget_minutes", 15)) * 60,
                         int(cfg.get("per_mutant_seconds", 120)), cwd=".",
                         compile_cmd=os.environ.get("QA_MUTATION_COMPILE_CMD", "python -m py_compile"))
    for r in results:
        r["file"] = prefix + r["file"]
    out = os.path.join(records.suite_dir(SUITE), "python-mutants.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    print(f"{len(results)} mutantes → {out}")
    return 0

