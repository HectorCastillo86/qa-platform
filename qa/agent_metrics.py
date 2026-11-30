"""Métricas de uso de los agentes en los repositorios reales (capa 2 de la certificación de agentes).

- PR de agentes (etiqueta qa-agente): fusionados, fusionados sin ajustes humanos, cerrados sin fusionar,
  abiertos y bloqueados por el guardián de pruebas.
- Comentarios de agentes (identificados por su encabezado): reacciones 👍 y 👎 de las personas.
"""
import datetime as dt
import json
import subprocess

from .agent_eval import AGENTES, CERT_MARKER

PREFIJOS_PR = {  # title-prefix de los safe outputs de cada agente
    "QA E2E: ": "qa-e2e-generador",
    "QA reparación E2E: ": "qa-e2e-healer",
    "QA: ": "qa-brechas-de-pruebas",
}
BOTS = ("[bot]", "github-actions", "copilot")


def _gh_json(args):
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    data = json.loads(proc.stdout)
    if isinstance(data, list) and data and all(isinstance(p, list) for p in data):
        return [x for page in data for x in page]
    return data


def agent_for_pr(title):
    for prefix, name in sorted(PREFIJOS_PR.items(), key=lambda kv: -len(kv[0])):
        if (title or "").startswith(prefix):
            return name
    return None


def agent_for_comment(body):
    for name, info in AGENTES.items():
        if info.get("encabezado") and (body or "").lstrip().startswith(info["encabezado"]):
            return name
    return None


def _is_bot(login):
    return any(b in (login or "").lower() for b in BOTS)


def summarize(prs, comments, policy_metrics=None):
    """prs: [{agent, state, merged, human_commits, guard_blocked}]; comments: [{agent, up, down}]."""
    pm = policy_metrics or {}
    out = {}
    for name, info in AGENTES.items():
        if info.get("externo"):
            continue
        ps = [p for p in prs if p["agent"] == name]
        cs = [c for c in comments if c["agent"] == name]
        merged = [p for p in ps if p["merged"]]
        closed = [p for p in ps if p["state"] == "closed"]
        up, down = sum(c["up"] for c in cs), sum(c["down"] for c in cs)
        acceptance = round(len(merged) / len(closed), 3) if closed else None
        useful = round(up / (up + down), 3) if up + down else None
        alerts = []
        if acceptance is not None and acceptance < pm.get("acceptance_min", 0.6):
            alerts.append(f"aceptación {acceptance:.0%}")
        if useful is not None and useful < pm.get("useful_min", 0.6):
            alerts.append(f"utilidad {useful:.0%}")
        if any(p["guard_blocked"] for p in ps):
            alerts.append(f"{sum(1 for p in ps if p['guard_blocked'])} bloqueos del guardián")
        out[name] = {
            "nombre": info["nombre"], "prs": len(ps), "fusionados": len(merged),
            "fusionados_sin_ajustes": sum(1 for p in merged if not p["human_commits"]),
            "cerrados_sin_fusionar": len(closed) - len(merged), "abiertos": sum(1 for p in ps if p["state"] == "open"),
            "bloqueos_guardian": sum(1 for p in ps if p["guard_blocked"]),
            "comentarios": len(cs), "reacciones_positivas": up, "reacciones_negativas": down,
            "aceptacion": acceptance, "utilidad": useful, "alertas": alerts,
        }
    return out


def _guard_blocked(comments):
    for c in comments:
        body = c.get("body") or ""
        if CERT_MARKER in body and "Guardián de pruebas" in body and "Rechazado" in body:
            return True
    return False


def collect(org, repos, days=30, policy_metrics=None):
    """Consulta GitHub (gh) y devuelve el resumen por agente."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    prs, comments = [], []
    found = None
    for owner in ("org", "user"):  # org: para organizaciones, user: para cuentas personales
        found = _gh_json(["api", "-X", "GET", "search/issues", "-f",
                          f"q={owner}:{org} is:pr label:qa-agente created:>={since}", "-f", "per_page=100"])
        if found is not None:
            break
    found = found or {}
    for item in found.get("items", []):
        agent = agent_for_pr(item.get("title"))
        if not agent:
            continue
        repo = item["repository_url"].split("/repos/")[-1]
        number = item["number"]
        pr = _gh_json(["api", f"repos/{repo}/pulls/{number}"]) or {}
        commits = _gh_json(["api", "--paginate", "--slurp", f"repos/{repo}/pulls/{number}/commits?per_page=100"]) or []
        human = [c for c in commits if not _is_bot(((c.get("author") or {}).get("login")) or
                                                   (c.get("commit", {}).get("author") or {}).get("name"))]
        pr_comments = _gh_json(["api", "--paginate", "--slurp", f"repos/{repo}/issues/{number}/comments?per_page=100"]) or []
        prs.append({"agent": agent, "repo": repo, "number": number, "state": item.get("state"),
                    "merged": bool(pr.get("merged_at")), "human_commits": len(human),
                    "guard_blocked": _guard_blocked(pr_comments)})
    for repo in repos:
        data = _gh_json(["api", "--paginate", "--slurp",
                         f"repos/{repo}/issues/comments?since={since}T00:00:00Z&per_page=100"]) or []
        for c in data:
            agent = agent_for_comment(c.get("body"))
            if agent and _is_bot((c.get("user") or {}).get("login")):
                r = c.get("reactions") or {}
                comments.append({"agent": agent, "repo": repo, "up": r.get("+1", 0), "down": r.get("-1", 0)})
    return summarize(prs, comments, policy_metrics)


def latest_bench(bench_repo):
    """Última certificación del banco (artefacto certificacion-agentes)."""
    import glob
    import os
    import tempfile
    if not bench_repo:
        return None
    runs = _gh_json(["api", f"repos/{bench_repo}/actions/workflows/qa-banco.yml/runs?status=completed&per_page=5"]) or {}
    for run in runs.get("workflow_runs", []):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(["gh", "run", "download", str(run["id"]), "-R", bench_repo,
                                   "-n", "certificacion-agentes", "-D", tmp], capture_output=True)
            if proc.returncode != 0:
                continue
            for path in glob.glob(os.path.join(tmp, "**", "certificacion-agentes.json"), recursive=True):
                with open(path, encoding="utf-8") as fh:
                    cert = json.load(fh)
                cert["ejecucion"] = cert.get("ejecucion") or run.get("html_url")
                return cert
    return None
