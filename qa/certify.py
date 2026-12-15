"""Veredicto de certificación: consolida resultados de todas las suites y arma el paquete de evidencia."""
import json
import os

from . import flaky, jira
from .policy import get
from .records import ICON, LABEL, first_line, run_url

STATUS_TXT = {"success": "OK", "failure": "Falla", "skipped": "Omitida", "missing": "Sin resultado"}
STATUS_ICON = {"success": "✅", "failure": "❌", "skipped": "⏭️", "missing": "❓"}


def load_results(results_dir):
    results = {}
    for root, _dirs, files in os.walk(results_dir):
        for name in files:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    data = json.load(fh)
            except (ValueError, OSError):
                continue
            if isinstance(data, dict) and {"suite", "status", "checks"} <= data.keys():
                results[data["suite"]] = data
    return results


def required_suites(policy, perfil="completo"):
    """Suites obligatorias del perfil. Los perfiles se leen solo de la plataforma: un repo no puede vaciarlos."""
    if not perfil or perfil == "completo":
        return list(get(policy, "certification.required_suites", []) or [])
    perfiles = get(policy.get("_plataforma") or policy, "certification.perfiles", {}) or {}
    if perfil not in perfiles:
        raise ValueError(f"Perfil de certificación desconocido: «{perfil}» (disponibles: completo, {', '.join(perfiles)})")
    return list(perfiles[perfil] or [])


def decide(policy, results, planned, upstream_failed=False, perfil="completo"):
    required = list(dict.fromkeys(required_suites(policy, perfil) + list(planned)))
    rows, reasons = [], []
    for suite in list(dict.fromkeys(required + sorted(results))):
        res = results.get(suite)
        if res is None:
            rows.append({"suite": suite, "status": "missing", "failed": [], "checks": []})
            reasons.append(f"Falta el resultado de la suite «{suite}».")
            continue
        failed = [c for c in res["checks"] if c["status"] == "fail" and c.get("blocking")]
        rows.append({"suite": suite, "status": res["status"], "failed": failed, "checks": res["checks"]})
        if res["status"] == "failure":
            reasons.extend(f"{suite}: {c['name']}" for c in failed or [{"name": "falló"}])
    if upstream_failed and not reasons:
        reasons.append("Un job previo falló o fue cancelado sin dejar resultado.")
    return ("rechazado" if reasons else "certificado"), rows, reasons


def _find_json(results_dir, suite, name):
    for root, _dirs, files in os.walk(results_dir):
        if name in files and os.path.basename(root) == suite:
            try:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    return json.load(fh)
            except (ValueError, OSError):
                return None
    return None


def metrics(results_dir):
    """Indicadores de la ejecución para la evidencia y el tablero de calidad."""
    risk = _find_json(results_dir, "plan", "risk.json") or {}
    cov = _find_json(results_dir, "cobertura", "summary.json") or {}
    mut = _find_json(results_dir, "mutacion", "summary.json") or {}
    return {
        "risk": {"level": risk.get("level"), "score": risk.get("score")},
        "coverage": {k: {"global": v.get("global"), "new_code": v.get("new_code")}
                     for k, v in (cov.get("stacks") or {}).items()},
        "coverage_global": cov.get("global"),
        "coverage_new_code": cov.get("new_code"),
        "mutation": {k: v.get("score") for k, v in mut.items()},
        "flaky": [f["id"] for f in flaky.gather(results_dir)],
    }


def _fmt_pct(value):
    return "s/d" if value is None else f"{value:.1f} %"


def to_markdown(verdict, rows, reasons, key, m=None):
    sha = os.environ.get("GITHUB_SHA", "")[:7]
    head = "✅ Certificado" if verdict == "certificado" else "❌ Rechazado"
    lines = ["<!-- qa-certificacion -->", f"### {head}", ""]
    meta = []
    if key:
        meta.append(f"**Historia:** {key}")
    if sha:
        meta.append(f"**Commit:** `{sha}`")
    if run_url():
        meta.append(f"[Ver ejecución]({run_url()})")
    lines += [" · ".join(meta), ""]
    if m:
        facts = []
        if m["risk"].get("level"):
            facts.append(f"**Riesgo:** {m['risk']['level']} ({m['risk']['score']}/100)")
        if m.get("coverage_new_code") is not None or m.get("coverage_global") is not None:
            facts.append(f"**Cobertura:** global {_fmt_pct(m.get('coverage_global'))}, "
                         f"código nuevo {_fmt_pct(m.get('coverage_new_code'))}")
        if m["mutation"]:
            facts.append("**Mutación:** " + ", ".join(f"{k} {_fmt_pct(v)}" for k, v in m["mutation"].items()))
        if m["flaky"]:
            facts.append(f"**Pruebas inestables:** {len(m['flaky'])}")
        if facts:
            lines += [" · ".join(facts), ""]
    lines += ["| Suite | Estado | Controles | Bloqueantes fallidos |", "|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['suite']} | {STATUS_ICON[r['status']]} {STATUS_TXT[r['status']]} "
                     f"| {len(r['checks'])} | {len(r['failed'])} |")
    if reasons:
        lines += ["", "**Motivos del rechazo**", ""] + [f"- {x}" for x in reasons]
    lines += ["", "<details><summary>Detalle por control</summary>", ""]
    for r in rows:
        if not r["checks"]:
            continue
        lines += [f"**{r['suite']}**", "", "| Control | Estado | Detalle |", "|---|---|---|"]
        for c in r["checks"]:
            detail = first_line(c.get("detail")).replace("|", "\\|")
            lines.append(f"| {c['name']} | {ICON.get(c['status'], '')} {LABEL.get(c['status'], '')} | {detail} |")
        lines.append("")
    lines.append("</details>")
    return "\n".join(lines) + "\n"


def to_jira(verdict, rows, reasons):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    ref = os.environ.get("QA_HEAD_REF", "")
    sha = os.environ.get("GITHUB_SHA", "")[:7]
    out = [f"*Certificación QA: {verdict.upper()}*",
           f"Repositorio: {repo} · Rama: {ref} · Commit: {sha}",
           f"Ejecución: [{run_url()}]" if run_url() else "", "",
           "||Suite||Estado||Bloqueantes fallidos||"]
    out += [f"|{r['suite']}|{STATUS_TXT[r['status']]}|{len(r['failed'])}|" for r in rows]
    if reasons:
        out += ["", "*Motivos*"] + [f"* {x}" for x in reasons]
    return "\n".join(out) + "\n"


def run(policy, results_dir, planned_json, upstream_failed, out_dir, key="", perfil="completo"):
    planned = json.loads(planned_json or "[]")
    results = load_results(results_dir)
    verdict, rows, reasons = decide(policy, results, planned, upstream_failed, perfil)
    m = metrics(results_dir)
    os.makedirs(out_dir, exist_ok=True)
    tickets = {}
    project = get(policy, "flaky.jira_project", "") or (key.split("-")[0] if key else "")
    context = {"repo": os.environ.get("GITHUB_REPOSITORY", ""), "ref": os.environ.get("QA_HEAD_REF", ""),
               "run_url": run_url()}
    for test in m["flaky"][: int(get(policy, "flaky.max_tickets_per_run", 10))]:
        issue = jira.ensure_flaky_ticket(policy, test, project, context)
        if issue:
            tickets[test] = issue
    m["flaky_tickets"] = tickets
    md = to_markdown(verdict, rows, reasons, key, m)
    with open(os.path.join(out_dir, "evidencia.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    with open(os.path.join(out_dir, "jira.txt"), "w", encoding="utf-8") as fh:
        fh.write(to_jira(verdict, rows, reasons))
    with open(os.path.join(out_dir, "certificado.json"), "w", encoding="utf-8") as fh:
        json.dump({"verdict": verdict, "reasons": reasons, "jira_key": key, "sha": os.environ.get("GITHUB_SHA", ""),
                   "repo": os.environ.get("GITHUB_REPOSITORY", ""), "ref": os.environ.get("QA_HEAD_REF", ""),
                   "event": os.environ.get("GITHUB_EVENT_NAME", ""), "run_url": run_url(), "metrics": m,
                   "perfil": perfil or "completo",
                   "suites": [{"suite": r["suite"], "status": r["status"],
                               "failed": [c["name"] for c in r["failed"]]} for r in rows]},
                  fh, ensure_ascii=False, indent=2)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"verdict={verdict}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    return 0
