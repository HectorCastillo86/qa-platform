"""Riesgo del cambio y guardián de pruebas.

Riesgo: un puntaje 0-100 por PR a partir de señales objetivas del repositorio. El nivel (bajo, medio, alto)
decide qué suites corren (min_risk) y la profundidad de las E2E (smoke en riesgo bajo).

Guardián: detecta aserciones eliminadas y pruebas desactivadas en el diff. En PRs de agentes bloquea,
porque un agente que «arregla» una prueba debilitándola es el riesgo principal de la generación automática.
"""
import fnmatch
import json
import os
import re
import subprocess

from . import gitdiff, records
from .plan import compare_ref, load_event
from .policy import get

LEVELS = ("bajo", "medio", "alto")


def _match_any(path, globs):
    for g in globs or []:
        if fnmatch.fnmatchcase(path, g) or (g.startswith("**/") and fnmatch.fnmatchcase(path, g[3:])):
            return True
    return False


def is_test(policy, path):
    return _match_any(path, get(policy, "risk.test_globs", []))


def _fix_history(policy, files):
    """Cuántos commits de corrección tocaron cada archivo en la ventana configurada."""
    days = int(get(policy, "risk.history_days", 180))
    rx = re.compile(get(policy, "risk.fix_pattern", r"(?i)\b(fix|bug|hotfix)"))
    proc = subprocess.run(["git", "log", f"--since={days}.days.ago", "--no-merges", "--format=%x00%s", "--name-only"],
                          capture_output=True, text=True, errors="replace")
    counts = {}
    if proc.returncode != 0:
        return counts
    for block in proc.stdout.split("\x00")[1:]:
        lines = [x for x in block.splitlines() if x.strip()]
        if not lines or not rx.search(lines[0]):
            continue
        for f in lines[1:]:
            if f in files:
                counts[f] = counts.get(f, 0) + 1
    return counts


def assess(policy, diff):
    """Devuelve {score, level, factors}. diff=None (sin comparación) ⇒ riesgo medio por precaución."""
    if diff is None:
        return {"score": 50, "level": "medio",
                "factors": ["Sin rama de comparación: se asume riesgo medio"]}
    cfg = get(policy, "risk", {}) or {}
    w = cfg.get("weights", {})
    docs = cfg.get("ignore_globs", [])
    prod = [f for f in diff if not is_test(policy, f) and not _match_any(f, docs)]
    tests = [f for f in diff if is_test(policy, f)]
    factors, score = [], 0

    lines = sum(len(diff[f]["added"]) + len(diff[f]["removed"]) for f in prod)
    pts = min(w.get("size", 25), round(lines / max(1, cfg.get("size_lines_for_max", 400)) * w.get("size", 25)))
    if pts:
        factors.append(f"Tamaño: {lines} líneas de producción (+{pts})")
    score += pts

    pts = min(w.get("spread", 10), len(prod) * 2)
    if pts:
        factors.append(f"Dispersión: {len(prod)} archivos de producción (+{pts})")
    score += pts

    critical = [f for f in prod if _match_any(f, cfg.get("critical_paths", []))]
    if critical:
        score += w.get("critical", 25)
        factors.append(f"Rutas críticas: {', '.join(critical[:5])} (+{w.get('critical', 25)})")

    if prod and not tests:
        score += w.get("no_tests", 15)
        factors.append(f"Cambia código de producción sin tocar pruebas (+{w.get('no_tests', 15)})")

    schema = [f for f in diff if _match_any(f, cfg.get("schema_globs", []))]
    if schema:
        score += w.get("schema", 20)
        factors.append(f"Esquema o configuración: {', '.join(schema[:3])} (+{w.get('schema', 10)})")

    history = _fix_history(policy, set(prod))
    hot = sorted((f for f, n in history.items() if n >= cfg.get("hotspot_fixes", 2)), key=lambda f: -history[f])
    if hot:
        pts = min(w.get("hotspots", 15), 5 * len(hot))
        score += pts
        factors.append("Zonas con correcciones recientes: "
                       + ", ".join(f"{f} ({history[f]} fixes)" for f in hot[:3]) + f" (+{pts})")

    score = min(100, score)
    thresholds = cfg.get("levels", {"medio": 30, "alto": 60})
    level = "alto" if score >= thresholds.get("alto", 60) else "medio" if score >= thresholds.get("medio", 30) else "bajo"
    return {"score": score, "level": level, "factors": factors or ["Cambio acotado sin señales de riesgo"]}


def run_for_plan(policy, ref):
    result = assess(policy, gitdiff.changes(ref))
    records.add("plan", "Riesgo del cambio", "ok", False,
                f"{result['level'].upper()} ({result['score']}/100)\n" + "\n".join(result["factors"]))
    with open(os.path.join(records.suite_dir("plan"), "risk.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


# ---------- guardián de pruebas ----------

def _is_agent_pr(policy, event, head_ref):
    pr = event.get("pull_request") or {}
    labels = {label.get("name") for label in pr.get("labels", [])}
    user = pr.get("user") or {}
    return (bool(labels & set(get(policy, "guard.agent_labels", []) or []))
            or any(head_ref.startswith(p) for p in get(policy, "guard.agent_branch_prefixes", []) or [])
            or user.get("type") == "Bot" or (user.get("login") or "").endswith("[bot]"))


def guard(policy):
    event = load_event()
    head = os.environ.get("QA_HEAD_REF", "") or (event.get("pull_request") or {}).get("head", {}).get("ref", "")
    diff = gitdiff.changes(compare_ref(os.environ.get("QA_BASE_REF", ""), event))
    if not diff:
        records.add("practicas", "Guardián de pruebas", "skip", False, "Sin rama de comparación")
        return 0
    asserts = re.compile(get(policy, "guard.assert_pattern"))
    skips = re.compile(get(policy, "guard.skip_pattern"))
    agent = _is_agent_pr(policy, event, head)
    weakened, disabled = [], []
    for path, d in diff.items():
        if not is_test(policy, path):
            continue
        removed = sum(1 for line in d["removed"] if asserts.search(line))
        added = sum(1 for line in d["added_text"] if asserts.search(line))
        if removed > added:
            weakened.append(f"{path}: {removed} aserciones eliminadas, {added} agregadas")
        new_skips = sum(1 for line in d["added_text"] if skips.search(line)) - \
            sum(1 for line in d["removed"] if skips.search(line))
        if new_skips > 0:
            disabled.append(f"{path}: {new_skips} pruebas desactivadas")
    who = "PR de agente: " if agent else ""
    for name, items in (("Aserciones eliminadas en pruebas", weakened), ("Pruebas desactivadas", disabled)):
        if items:
            records.add("practicas", name, "fail" if agent else "warn", agent,
                        who + "\n".join(items) + ("\nUn agente no puede debilitar pruebas para pasar."
                                                  if agent else "\nRevise que sea intencional."))
        else:
            records.add("practicas", name, "ok", agent, "Sin cambios que debiliten las pruebas")
    return 0
