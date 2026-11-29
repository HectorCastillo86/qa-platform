"""Carga de la política (defaults de la plataforma + .qa/policy.yml del repo) y reglas de cobertura."""
import copy
import fnmatch
import os

import yaml

from . import PLATFORM_DIR

DEFAULTS = os.path.join(PLATFORM_DIR, "policy", "defaults.yml")
MODES = {"report": 0, "block-new-code": 1, "block": 2}


def deep_merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load(repo_dir=".", defaults_path=DEFAULTS):
    with open(defaults_path, encoding="utf-8") as fh:
        policy = yaml.safe_load(fh) or {}
    local = os.path.join(repo_dir, ".qa", "policy.yml")
    if os.path.exists(local):
        with open(local, encoding="utf-8") as fh:
            policy = deep_merge(policy, yaml.safe_load(fh) or {})
    return policy


def get(policy, dotted, default=None):
    node = policy
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def branch_rule(policy, branch):
    cov = policy.get("coverage", {})
    rules = cov.get("branches", {}) or {}
    if branch in rules:
        return dict(rules[branch], pattern=branch)
    for pattern, rule in rules.items():
        if fnmatch.fnmatchcase(branch, pattern):
            return dict(rule, pattern=pattern)
    default = cov.get("default") or {"global": "report", "new_code": 0, "mode": "report"}
    return dict(default, pattern="(por defecto)")


def combine(rules):
    numeric = [r["global"] for r in rules if isinstance(r.get("global"), (int, float))]
    return {
        "global_min": max(numeric) if numeric else None,
        "no_decrease": any(r.get("global") == "no-decrease" for r in rules),
        "new_code_min": max((r.get("new_code") or 0) for r in rules),
        "mode": max((r.get("mode", "report") for r in rules), key=lambda m: MODES.get(m, 0)),
        "patterns": [r["pattern"] for r in rules],
    }


def for_stack(policy, stack):
    """Política de cobertura con las sobrescrituras de coverage.by_stack.<stack>."""
    override = get(policy, f"coverage.by_stack.{stack}") if stack else None
    if not override:
        return policy
    return dict(policy, coverage=deep_merge(policy.get("coverage", {}), override))


def resolve(policy, head, base=None, stack=None):
    """Regla efectiva para un stack. Con resolve=strictest combina la regla de la rama origen y la de destino."""
    policy = for_stack(policy, stack)
    rules = [branch_rule(policy, head)]
    strategy = get(policy, "coverage.resolve", "strictest")
    if base and base != head and strategy == "strictest":
        rules.append(branch_rule(policy, base))
    elif base and strategy == "base":
        rules = [branch_rule(policy, base)]
    return combine(rules)


def _fmt(value):
    return "s/d" if value is None else f"{value:.2f} %"


def evaluate(rule, global_pct, new_pct, baseline_pct=None, tolerance=0.0, exception=False):
    checks = []
    blocking_global = rule["mode"] == "block"
    if rule["global_min"] is not None:
        checks.append({
            "name": "Cobertura global",
            "value": global_pct,
            "target": f">= {rule['global_min']} %",
            "ok": global_pct >= rule["global_min"],
            "blocking": blocking_global,
        })
    if rule["no_decrease"]:
        if baseline_pct is None:
            checks.append({
                "name": "Cobertura global no baja",
                "value": global_pct,
                "target": "sin línea base",
                "ok": True,
                "blocking": False,
                "note": "No se encontró línea base de la rama destino; se omite la comparación.",
            })
        else:
            checks.append({
                "name": "Cobertura global no baja",
                "value": global_pct,
                "target": f">= {baseline_pct:.2f} % (línea base)",
                "ok": global_pct + tolerance >= baseline_pct,
                "blocking": blocking_global,
            })
    if rule["global_min"] is None and not rule["no_decrease"]:
        checks.append({
            "name": "Cobertura global (informativa)",
            "value": global_pct,
            "target": "informativa",
            "ok": True,
            "blocking": False,
        })
    if new_pct is None:
        checks.append({
            "name": "Cobertura de código nuevo",
            "value": None,
            "target": f">= {rule['new_code_min']} %",
            "ok": True,
            "blocking": False,
            "note": "Sin líneas nuevas medibles o sin rama de comparación.",
        })
    else:
        checks.append({
            "name": "Cobertura de código nuevo",
            "value": new_pct,
            "target": f">= {rule['new_code_min']} %",
            "ok": new_pct >= rule["new_code_min"],
            "blocking": rule["mode"] in ("block", "block-new-code"),
        })
    failed = [c for c in checks if not c["ok"] and c["blocking"]]
    return {
        "passed": not failed or bool(exception),
        "exception_applied": bool(failed) and bool(exception),
        "checks": checks,
        "summary": f"global {_fmt(global_pct)} · código nuevo {_fmt(new_pct)}",
    }
