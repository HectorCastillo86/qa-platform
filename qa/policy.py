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


def load(repo_dir=".", defaults_path=DEFAULTS, repo_name=None, today=None, jira_status=None):
    with open(defaults_path, encoding="utf-8") as fh:
        platform = yaml.safe_load(fh) or {}
    platform, nota = repo_exception(platform, repo_name, today, jira_status)
    policy = platform
    local = os.path.join(repo_dir, ".qa", "policy.yml")
    if os.path.exists(local):
        with open(local, encoding="utf-8") as fh:
            repo = yaml.safe_load(fh) or {}
        policy = apply_floors(deep_merge(platform, repo), platform, repo)
    if nota:
        policy = dict(policy, _excepcion_repo=nota)
    return policy


# ---------- excepción de repositorio aprobada en Jira ----------

EXCEPTION_KEYS = ("coverage", "mutation")


def repo_exception(platform, repo_name=None, today=None, jira_status=None):
    """Aplica a la política de la plataforma la excepción vigente del repositorio, si la hay.

    Las excepciones viven en la plataforma (fiscalizacion.excepciones_repo), no en el repo: cambiarlas
    exige un PR a qa-platform. Cada una necesita un ticket de Jira en estado aprobado y una fecha de
    vencimiento; vencida o sin aprobar, rigen los mínimos normales. Devuelve (política, nota|None).
    """
    import datetime
    repo_name = repo_name if repo_name is not None else os.environ.get("GITHUB_REPOSITORY", "")
    entries = [e for e in (get(platform, "fiscalizacion.excepciones_repo") or [])
               if isinstance(e, dict) and repo_name and str(e.get("repo", "")).lower() == repo_name.lower()]
    if not entries:
        return platform, None
    e = entries[0]
    key, vence = str(e.get("jira", "")), str(e.get("vence", ""))
    nota = {"jira": key, "vence": vence, "aplicada": False, "motivo": ""}
    today = today or datetime.date.today()
    try:
        expires = datetime.date.fromisoformat(vence)
    except ValueError:
        nota["motivo"] = "sin fecha de vencimiento válida (AAAA-MM-DD)"
        return platform, nota
    if expires < today:
        nota["motivo"] = f"vencida el {vence}"
        return platform, nota
    if jira_status is None:
        from . import jira
        jira_status = jira.issue_status(key) if key else None
    aprobados = get(platform, "coverage.exceptions.approved_statuses", []) or []
    if jira_status is None:
        if get(platform, "coverage.exceptions.require_jira", True):
            nota["motivo"] = f"no se pudo verificar {key or 'el ticket'} en Jira"
            return platform, nota
    elif jira_status not in aprobados:
        nota["motivo"] = f"{key} en estado «{jira_status}» (no aprobado)"
        return platform, nota
    override = {k: e[k] for k in EXCEPTION_KEYS if isinstance(e.get(k), dict)}
    nota.update(aplicada=True, motivo=f"{key} aprobado, vigente hasta {vence}", cambios=override)
    return deep_merge(platform, override), nota


def repo_exception_note(policy):
    return policy.get("_excepcion_repo")


# ---------- fiscalización: mínimos de la plataforma ----------

RISK_ORDER = {"bajo": 0, "medio": 1, "alto": 2}


def _mode_rank(mode):
    return MODES.get(mode, 0)


def _global_lower(repo_value, platform_value):
    """¿La exigencia global del repo es menor que la de la plataforma?"""
    if isinstance(platform_value, (int, float)):
        return not isinstance(repo_value, (int, float)) or repo_value < platform_value
    if platform_value == "no-decrease":
        return repo_value in (None, "report")
    return False


def _coverage_findings(platform, repo):
    found = []
    plat_cov, repo_cov = platform.get("coverage", {}) or {}, repo.get("coverage", {}) or {}
    if repo_cov.get("resolve") not in (None, plat_cov.get("resolve", "strictest")):
        found.append(f"coverage.resolve: el repo pide «{repo_cov['resolve']}»; se evalúa también con "
                     f"«{plat_cov.get('resolve', 'strictest')}» de la plataforma")
    plat_default = plat_cov.get("default") or {}
    sections = [("coverage.branches", plat_cov.get("branches") or {}, repo_cov.get("branches") or {})]
    for stack, override in (repo_cov.get("by_stack") or {}).items():
        plat_stack = deep_merge(plat_cov.get("branches") or {},
                                ((plat_cov.get("by_stack") or {}).get(stack) or {}).get("branches") or {})
        sections.append((f"coverage.by_stack.{stack}.branches", plat_stack, (override or {}).get("branches") or {}))
    for prefix, plat_rules, repo_rules in sections:
        for pattern, rule in repo_rules.items():
            rule = rule or {}
            ref = plat_rules.get(pattern) or plat_default
            where = f"{prefix}.{pattern}"
            if "new_code" in rule and (rule["new_code"] or 0) < (ref.get("new_code") or 0):
                found.append(f"{where}.new_code: el repo pide {rule['new_code']} %; mínimo {ref['new_code']} %")
            if "mode" in rule and _mode_rank(rule["mode"]) < _mode_rank(ref.get("mode", "report")):
                found.append(f"{where}.mode: el repo pide «{rule['mode']}»; mínimo «{ref['mode']}»")
            if "global" in rule and pattern in plat_rules and _global_lower(rule["global"], ref.get("global")):
                found.append(f"{where}.global: el repo pide {rule['global']}; mínimo {ref.get('global')}")
    for key in ("coverage", "mutation"):
        extra = [g for g in ((repo.get(key) or {}).get("exclude") or [])
                 if g not in ((platform.get(key) or {}).get("exclude") or [])]
        if extra:
            found.append(f"{key}.exclude: el repo excluye además {', '.join(extra)} (se respeta; queda registrado)")
    return found


def _mutation_floor(policy, platform, found):
    plat = platform.get("mutation", {}) or {}
    mut = policy.setdefault("mutation", {})
    targets = [("mutation", mut, plat)]
    for stack, cfg in list((mut.get("by_stack") or {}).items()):
        plat_stack = deep_merge(plat, ((plat.get("by_stack") or {}).get(stack) or {}))
        targets.append((f"mutation.by_stack.{stack}", cfg if isinstance(cfg, dict) else {}, plat_stack))
        if not isinstance(cfg, dict):
            mut["by_stack"][stack] = targets[-1][1]
    for where, cfg, ref in targets:
        if "min_score" in cfg and float(cfg["min_score"]) < float(ref.get("min_score", 0)):
            found.append(f"{where}.min_score: el repo pide {cfg['min_score']} %; mínimo {ref['min_score']} %")
            cfg["min_score"] = ref["min_score"]
        if ref.get("blocking") and cfg.get("blocking") is False:
            found.append(f"{where}.blocking: el repo la deja informativa; la plataforma la exige bloqueante")
            cfg["blocking"] = True


def _protected_suites(policy, platform, names, found):
    suites = policy.setdefault("suites", {})
    for name in names:
        plat = (platform.get("suites") or {}).get(name)
        if plat is None:
            continue
        cfg = suites.setdefault(name, {}) or {}
        suites[name] = cfg
        if cfg.get("enabled", True) is False:
            found.append(f"suites.{name}.enabled: el repo la desactiva; es una suite protegida")
            cfg["enabled"] = True
        plat_risk = plat.get("min_risk", "bajo")
        if RISK_ORDER.get(cfg.get("min_risk", plat_risk), 0) > RISK_ORDER.get(plat_risk, 0):
            found.append(f"suites.{name}.min_risk: el repo pide «{cfg['min_risk']}»; máximo «{plat_risk}»")
            cfg["min_risk"] = plat_risk
        if plat.get("always") and not cfg.get("always"):
            cfg["always"] = True
        # Las rutas del repo se suman a las de la plataforma: nunca la reducen.
        cfg["paths"] = list(dict.fromkeys(list(plat.get("paths") or []) + list(cfg.get("paths") or [])))


def _locked_keys(policy, platform, repo, keys, found):
    for dotted in keys:
        parts = dotted.split(".")
        if get(repo, dotted) is None or get(repo, dotted) == get(platform, dotted):
            continue
        found.append(f"{dotted}: la define solo la plataforma; se ignora el valor del repo")
        node = policy
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        value = get(platform, dotted)
        if value is None:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = copy.deepcopy(value)


def apply_floors(policy, platform, repo):
    """Impide que el .qa/policy.yml de un repo baje los mínimos de la plataforma.

    La configuración de fiscalización se lee solo de la plataforma. La cobertura se resuelve además
    con las reglas de la plataforma (ver resolve), así que una rama o un stack del repo nunca exige
    menos. Los ajustes quedan en «_fiscalizacion» para que el plan los muestre en la certificación.
    """
    cfg = platform.get("fiscalizacion") or {}
    if not cfg.get("pisos", False):
        return policy
    policy = copy.deepcopy(policy)
    policy["fiscalizacion"] = copy.deepcopy(cfg)
    found = _coverage_findings(platform, repo)
    _mutation_floor(policy, platform, found)
    _protected_suites(policy, platform, cfg.get("suites_protegidas") or [], found)
    _locked_keys(policy, platform, repo, cfg.get("claves_bloqueadas") or [], found)
    policy["_plataforma"] = copy.deepcopy(platform)
    policy["_fiscalizacion"] = found
    return policy


def floor_findings(policy):
    """Ajustes que la plataforma aplicó sobre la política del repo (vacío si la respeta)."""
    return list(policy.get("_fiscalizacion") or [])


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


def _rules(policy, head, base, stack):
    policy = for_stack(policy, stack)
    rules = [branch_rule(policy, head)]
    strategy = get(policy, "coverage.resolve", "strictest")
    if base and base != head and strategy == "strictest":
        rules.append(branch_rule(policy, base))
    elif base and strategy == "base":
        rules = [branch_rule(policy, base)]
    return rules


def resolve(policy, head, base=None, stack=None):
    """Regla efectiva para un stack. Con resolve=strictest combina la regla de la rama origen y la de destino.

    Con los mínimos de fiscalización activos se combinan también las reglas de la plataforma: el repo
    puede exigir más, nunca menos.
    """
    rules = _rules(policy, head, base, stack)
    platform = policy.get("_plataforma")
    if platform:
        rules += _rules(platform, head, base, stack)
    combined = combine(rules)
    combined["patterns"] = list(dict.fromkeys(combined["patterns"]))
    return combined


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
