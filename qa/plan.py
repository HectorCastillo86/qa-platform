"""Plan de certificación: stacks, archivos cambiados, suites a ejecutar y clave Jira."""
import fnmatch
import json
import os
import re
import subprocess

from . import records
from .detect import resolve_stacks
from .policy import floor_findings, get, repo_exception_note


def match(path, pattern):
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])


def load_event():
    path = os.environ.get("GITHUB_EVENT_PATH")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _git_lines(args):
    proc = subprocess.run(["git", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    return [line for line in proc.stdout.splitlines() if line]


def compare_ref(base_ref, event):
    if base_ref:
        return f"origin/{base_ref}"
    before = (event or {}).get("before") or ""
    if before and set(before) != {"0"}:
        return before
    return ""


def changed_files(ref):
    if not ref:
        return None
    return _git_lines(["diff", "--name-only", f"{ref}...HEAD"])


RISK_ORDER = {"bajo": 0, "medio": 1, "alto": 2}


def select_suites(policy, files, risk_level="medio"):
    selected = []
    for suite, cfg in (policy.get("suites") or {}).items():
        cfg = cfg or {}
        if cfg.get("enabled", True) is False:
            continue
        requires = cfg.get("requires")
        if isinstance(requires, str):
            requires = [requires]
        if requires and not any(get(policy, r) for r in requires):  # basta con una clave configurada
            continue
        if RISK_ORDER.get(risk_level, 1) < RISK_ORDER.get(cfg.get("min_risk", "bajo"), 0):
            continue
        if cfg.get("always") or any(match(f, g) for f in files for g in cfg.get("paths", [])):
            selected.append(suite)
    return selected


def find_jira_key(policy, texts):
    pattern = get(policy, "jira.key_pattern", "[A-Z][A-Z0-9]+-[0-9]+")
    rx = re.compile(r"(?<![A-Za-z0-9])(" + pattern + r")(?![A-Za-z0-9])")
    for text in texts:
        m = rx.search(text or "")
        if m:
            return m.group(1)
    return ""


def write_outputs(outputs):
    target = os.environ.get("GITHUB_OUTPUT")
    lines = [f"{k}={v}" for k, v in outputs.items()]
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def run(policy, repo_dir="."):
    event = load_event()
    base_ref = os.environ.get("QA_BASE_REF", "")
    head_ref = os.environ.get("QA_HEAD_REF", "")
    stacks = resolve_stacks(repo_dir, policy)
    ref = compare_ref(base_ref, event)
    files = changed_files(ref)
    scope = "archivos cambiados"
    if files is None:
        files = _git_lines(["ls-files"]) or []
        scope = "todo el repositorio (sin rama de comparación)"
    from .risk import run_for_plan
    risk = run_for_plan(policy, ref)
    suites = select_suites(policy, files, risk["level"])

    pr = event.get("pull_request") or {}
    key = find_jira_key(policy, [head_ref, pr.get("title", "")])
    if key:
        records.add("plan", "Clave Jira", "ok", True, key)
    elif os.environ.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"):
        records.add("plan", "Clave Jira", "skip", False, "Ejecución programada o manual: no hay PR ni historia")
    elif get(policy, "jira.require_key", True):
        records.add("plan", "Clave Jira", "fail", True,
                    "No se encontró la clave en la rama ni en el título del PR (ej. feature/PAY-142-descripcion).")
    else:
        records.add("plan", "Clave Jira", "skip", False, "Opcional según la política")
    exc = repo_exception_note(policy)
    if exc:
        if exc["aplicada"]:
            cambios = ", ".join(f"{k}: {v}" for k, v in (exc.get("cambios") or {}).items())
            records.add("plan", "Excepción del repositorio", "warn", False,
                        f"Rigen umbrales menores por excepción ({exc['motivo']}). {cambios}")
        else:
            records.add("plan", "Excepción del repositorio", "warn", False,
                        f"Excepción {exc['jira'] or ''} no aplicada: {exc['motivo']}. Rigen los mínimos de la plataforma.")
    if get(policy, "fiscalizacion.pisos", False):
        ajustes = floor_findings(policy)
        if ajustes:
            records.add("plan", "Mínimos de la plataforma", "warn", False,
                        "El .qa/policy.yml del repo pide menos de lo permitido; se aplicó el mínimo:\n"
                        + "\n".join(f"- {a}" for a in ajustes))
        else:
            records.add("plan", "Mínimos de la plataforma", "ok", False, "La política del repo respeta los mínimos")
    records.add("plan", "Stacks detectados", "ok" if stacks else "warn", False,
                ", ".join(f"{s['stack']} ({s['dir']})" for s in stacks) or "Ninguno")
    records.add("plan", "Suites seleccionadas", "ok", False, f"{', '.join(suites)} — según {scope}")

    names = sorted({s["stack"] for s in stacks})
    write_outputs({
        "stacks": json.dumps(stacks, separators=(",", ":")),
        "stack_names": json.dumps(names, separators=(",", ":")),
        "suites": json.dumps(suites, separators=(",", ":")),
        "toolchain": json.dumps(policy.get("toolchain", {}), separators=(",", ":")),
        "jira_key": key,
        "risk_level": risk["level"],
        "risk_score": risk["score"],
        "base_ref": base_ref,
        "head_ref": head_ref,
    })
    return 0
