"""Tablero de calidad entre repos.

collect: recorre los repos de la organización con el workflow de certificación, descarga el
certificado.json de cada ejecución reciente (artefacto qa-evidencia) y arma data.json.
render: genera una página HTML autocontenida (sin dependencias externas) para GitHub Pages.
"""
import datetime as dt
import glob
import html
import json
import os
import random
import statistics
import subprocess
import tempfile

from . import agent_metrics

WORKFLOW_FILE = "qa.yml"


def _gh(args):
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else None


def _parse_time(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def list_repos(owner):
    """Repos no archivados del dueño: organización o, si no lo es, cuenta personal."""
    jq = ".[] | select(.archived | not) | .full_name"
    for path in (f"/orgs/{owner}/repos?per_page=100", f"/users/{owner}/repos?per_page=100&type=owner"):
        listing = _gh(["api", "--paginate", path, "--jq", jq])
        if listing:
            return [r for r in listing.splitlines() if r]
    return []


def collect(org, days=30, max_runs=30, out="data.json", bench_repo="", policy_metrics=None):
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    listing = list_repos(org)
    runs = []
    for repo in listing:
        raw = _gh(["api", f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?per_page={max_runs}&created=>={since}",
                   "--jq", ".workflow_runs[] | select(.status == \"completed\") | "
                           "{id, event, head_branch, conclusion, run_started_at, updated_at, html_url}"])
        if not raw:
            continue
        for line in raw.splitlines():
            run = json.loads(line)
            cert = None
            with tempfile.TemporaryDirectory() as tmp:
                if _gh(["run", "download", str(run["id"]), "-R", repo, "-n", "qa-evidencia", "-D", tmp]) is not None:
                    for path in glob.glob(os.path.join(tmp, "**", "certificado.json"), recursive=True):
                        cert = json.load(open(path, encoding="utf-8"))
                        break
            start, end = _parse_time(run.get("run_started_at")), _parse_time(run.get("updated_at"))
            runs.append({"repo": repo, "id": run["id"], "event": run["event"], "branch": run["head_branch"],
                         "conclusion": run["conclusion"], "started": run.get("run_started_at"),
                         "minutes": round((end - start).total_seconds() / 60, 1) if start and end else None,
                         "url": run["html_url"], "cert": cert})
        print(f"{repo}: {sum(1 for r in runs if r['repo'] == repo)} ejecuciones")
    data = {"org": org, "days": days, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "sample": False, "runs": runs}
    repos = sorted({r["repo"] for r in runs})
    data["agents"] = agent_metrics.collect(org, repos, days, policy_metrics)
    data["agent_cert"] = agent_metrics.latest_bench(bench_repo)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    return data


def sample(seed_value=7, days=30):
    """Datos de ejemplo para previsualizar el tablero (marcados como tales)."""
    rnd = random.Random(seed_value)
    repos = {"acme/pagos-api": ["java"], "acme/portal-web": ["angular"], "acme/motor-riesgo": ["python"],
             "acme/clientes-api": ["java"], "acme/backoffice": ["angular", "python"]}
    flaky_pool = ["cl.acme.pagos.PagoServiceTest#reintentoTimeout", "e2e/checkout.spec.ts › pago con tarjeta",
                  "tests/test_scoring.py::test_cache_expira", "cl.acme.clientes.ClienteIT#buscarPorRut"]
    controls = ["cobertura: Cobertura de código nuevo", "seguridad: Análisis estático de seguridad (Semgrep)",
                "bd: Cambios de esquema destructivos", "practicas: Lint y convenciones",
                "front: E2E y accesibilidad", "api: Cambios incompatibles del contrato (oasdiff)"]
    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    runs, rid = [], 1000
    for repo, stacks in repos.items():
        quality = rnd.uniform(0.55, 0.9)
        for k in range(rnd.randint(18, 40)):
            rid += 1
            when = now - dt.timedelta(hours=rnd.randint(1, days * 24))
            progress = 1 - (now - when).days / days
            ok = rnd.random() < quality + 0.08 * progress
            level = rnd.choices(["bajo", "medio", "alto"], [5, 4, 2])[0]
            cov = {s: {"global": round(rnd.uniform(62, 88) + 4 * progress, 1),
                       "new_code": round(rnd.uniform(70, 96) if ok else rnd.uniform(45, 79), 1)} for s in stacks}
            failed = [] if ok else rnd.sample(controls, rnd.randint(1, 2))
            runs.append({
                "repo": repo, "id": rid, "event": "pull_request" if k % 5 else "push",
                "branch": f"feature/PAY-{100 + k}", "conclusion": "success" if ok else "failure",
                "started": when.isoformat(), "minutes": round(rnd.uniform(7, 24) + (6 if level == "alto" else 0), 1),
                "url": "#", "cert": {
                    "verdict": "certificado" if ok else "rechazado",
                    "metrics": {"risk": {"level": level, "score": {"bajo": 18, "medio": 44, "alto": 71}[level]},
                                "coverage": cov,
                                "mutation": {s: round(rnd.uniform(48, 85), 1) for s in stacks} if level != "bajo" else {},
                                "flaky": rnd.sample(flaky_pool, 1) if rnd.random() < 0.12 else []},
                    "suites": [{"suite": c.split(":")[0], "status": "failure", "failed": [c.split(": ")[1]]}
                               for c in failed]}})
    prs, comments = [], []
    perfil = {"qa-brechas-de-pruebas": (26, 0.78, 0.8), "qa-revisor-practicas": (0, 0, 0.71),
              "qa-explicador-fallas": (0, 0, 0.86), "qa-e2e-generador": (7, 0.71, 0.75), "qa-e2e-healer": (9, 0.44, 0.5)}
    for name, (n_prs, ok_rate, useful) in perfil.items():
        for _ in range(n_prs):
            closed = rnd.random() < 0.85
            merged = closed and rnd.random() < ok_rate
            prs.append({"agent": name, "state": "closed" if closed else "open", "merged": merged,
                        "human_commits": int(rnd.random() < 0.3), "guard_blocked": name == "qa-e2e-healer" and rnd.random() < 0.15})
        for _ in range(rnd.randint(10, 30)):
            up = int(rnd.random() < useful)
            comments.append({"agent": name, "up": up, "down": int(not up and rnd.random() < 0.8)})
    agents = agent_metrics.summarize(prs, comments)
    cert = {"generado": now.isoformat(timespec="minutes"), "ref": "main@ejemplo", "ejecucion": "#",
            "veredicto": "rechazado", "agentes": {}}
    for name, (aprob, total, ev) in {"qa-brechas-de-pruebas": (2, 2, 0.92), "qa-revisor-practicas": (2, 2, 0.88),
                                     "qa-explicador-fallas": (2, 2, 0.94), "qa-e2e-generador": (2, 2, 0.83),
                                     "qa-e2e-healer": (1, 2, 0.75)}.items():
        cert["agentes"][name] = {"nombre": agent_metrics.AGENTES[name]["nombre"], "aprobados": aprob, "total": total,
                                 "veredicto": "certificado" if aprob == total and ev >= 0.8 else "rechazado",
                                 "evals": {"tasa": ev}, "motor": "copilot"}
    return {"org": "acme", "days": days, "generated_at": now.isoformat(timespec="minutes"), "sample": True, "runs": runs,
            "agents": agents, "agent_cert": cert}


# ---------- cálculo ----------

def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def summarize(data):
    runs = sorted((r for r in data["runs"] if r.get("cert")), key=lambda r: r["started"] or "")
    prs = [r for r in runs if r["event"] == "pull_request"]
    certified = [r for r in prs if r["cert"].get("verdict") == "certificado"]
    latest = {}
    for r in runs:
        latest[r["repo"]] = r
    flaky = sorted({t for r in runs for t in (r["cert"].get("metrics") or {}).get("flaky", [])})
    failures = {}
    for r in prs:
        for s in r["cert"].get("suites", []):
            for name in s.get("failed", []):
                key = f"{s['suite']} · {name}"
                failures[key] = failures.get(key, 0) + 1
    weeks = {}
    for r in prs:
        when = _parse_time(r["started"])
        if not when:
            continue
        monday = (when - dt.timedelta(days=when.weekday())).date().isoformat()
        w = weeks.setdefault(monday, {"ok": 0, "ko": 0})
        w["ok" if r["cert"].get("verdict") == "certificado" else "ko"] += 1
    per_repo = []
    for repo in sorted({r["repo"] for r in runs}):
        rr = [r for r in prs if r["repo"] == repo]
        last = latest[repo]["cert"].get("metrics") or {}
        per_repo.append({
            "repo": repo,
            "verdict": latest[repo]["cert"].get("verdict"),
            "rate": round(100 * sum(1 for r in rr if r["cert"].get("verdict") == "certificado") / len(rr)) if rr else None,
            "minutes": round(statistics.median([r["minutes"] for r in rr if r["minutes"]]), 1) if rr else None,
            "coverage": last.get("coverage", {}),
            "mutation": last.get("mutation", {}),
            "flaky": len({t for r in runs if r["repo"] == repo for t in (r["cert"].get("metrics") or {}).get("flaky", [])}),
            "trend": [r["cert"]["metrics"]["coverage"] for r in rr[-12:] if (r["cert"].get("metrics") or {}).get("coverage")],
        })
    levels = [((r["cert"].get("metrics") or {}).get("risk") or {}).get("level") for r in prs]
    return {
        "prs": len(prs),
        "rate": round(100 * len(certified) / len(prs)) if prs else None,
        "minutes": round(statistics.median([r["minutes"] for r in prs if r["minutes"]]), 1) if prs else None,
        "new_code": _avg([v.get("new_code") for r in latest.values()
                          for v in ((r["cert"].get("metrics") or {}).get("coverage") or {}).values()]),
        "mutation": _avg([v for r in latest.values() for v in ((r["cert"].get("metrics") or {}).get("mutation") or {}).values()]),
        "flaky": flaky,
        "high_risk": round(100 * levels.count("alto") / len(levels)) if levels else None,
        "failures": sorted(failures.items(), key=lambda kv: -kv[1])[:8],
        "weeks": sorted(weeks.items()),
        "repos": per_repo,
    }


# ---------- HTML ----------

def _pct(v, suffix=" %"):
    return "–" if v is None else f"{v:g}{suffix}"


def _spark(series):
    values = [_avg([s.get("new_code") for s in point.values()]) for point in series]
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return ""
    lo, hi = min(values + [50]), max(values + [100])
    w, h = 120, 28
    pts = " ".join(f"{i * w / (len(values) - 1):.1f},{h - (v - lo) / (hi - lo or 1) * h:.1f}" for i, v in enumerate(values))
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{pts}" /></svg>')


def _by_stack(values, key=None):
    items = [f"{html.escape(k)} {_pct(v.get(key) if key else v)}" for k, v in values.items()]
    return "<br>".join(items) or "–"


def _agents_section(data, e):
    agents, cert = data.get("agents") or {}, data.get("agent_cert") or {}
    if not agents and not cert:
        return ""
    names = list(dict.fromkeys(list((cert.get("agentes") or {}).keys()) + list(agents.keys())))
    rows = []
    for n in names:
        a, c = agents.get(n, {}), (cert.get("agentes") or {}).get(n, {})
        name = c.get("nombre") or a.get("nombre") or n
        ver = c.get("veredicto")
        pill = (f'<span class="pill {"ok" if ver == "certificado" else "ko"}">{e(ver)}</span>' if ver else "–")
        esc = f'{c["aprobados"]}/{c["total"]}' if c.get("total") else "–"
        ev = (c.get("evals") or {}).get("tasa")
        prs = f'{a["fusionados"]}/{a["prs"]}' if a.get("prs") else "–"
        alerts = ", ".join(a.get("alertas", [])) or "–"
        rows.append(
            f'<tr><td data-l="Agente"><b>{e(name)}</b></td><td data-l="Banco">{pill}</td>'
            f'<td data-l="Escenarios" class="num">{esc}</td>'
            f'<td data-l="Evals" class="num">{_pct(round(ev * 100) if ev is not None else None)}</td>'
            f'<td data-l="PR fusionados" class="num">{prs}</td>'
            f'<td data-l="Aceptación" class="num">{_pct(round(a["aceptacion"] * 100) if a.get("aceptacion") is not None else None)}</td>'
            f'<td data-l="Útil 👍" class="num">{_pct(round(a["utilidad"] * 100) if a.get("utilidad") is not None else None)}</td>'
            f'<td data-l="Alertas">{e(alerts)}</td></tr>')
    when = (cert.get("generado") or "")[:16].replace("T", " ")
    meta = (f'Última certificación del banco: {e(when)} UTC · versión {e(cert.get("ref") or "–")}'
            + (f' · <a href="{e(cert["ejecucion"])}">ejecución</a>' if cert.get("ejecucion") else "")) if cert else \
        "El banco de certificación no está configurado (agents.bench.repo)."
    return (f'<section class="band" style="padding-top:0"><div class="wrap"><h2>Agentes</h2>'
            f'<p class="muted" style="margin-top:0">{meta}. Aceptación: PR del agente fusionados sobre cerrados. '
            f'Útil: 👍 sobre 👍 + 👎 en sus comentarios.</p>'
            f'<div class="scroll"><table><thead><tr><th>Agente</th><th>Banco</th><th class="num">Escenarios</th>'
            f'<th class="num">Evals SÍ</th><th class="num">PR fusionados</th><th class="num">Aceptación</th>'
            f'<th class="num">Útil</th><th>Alertas</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'</div></section>')


def render(data, out):
    s = summarize(data)
    e = html.escape
    max_week = max([w["ok"] + w["ko"] for _, w in s["weeks"]] or [1])
    week_rows = "".join(
        f'<div class="wk"><span class="wl">{e(day[5:])}</span><div class="wb">'
        f'<i class="ok" style="width:{100 * w["ok"] / max_week:.1f}%"></i>'
        f'<i class="ko" style="width:{100 * w["ko"] / max_week:.1f}%"></i></div>'
        f'<span class="wn">{w["ok"]}/{w["ok"] + w["ko"]}</span></div>'
        for day, w in s["weeks"])
    max_fail = max([n for _, n in s["failures"]] or [1])
    fail_rows = "".join(
        f'<div class="fr"><span>{e(name)}</span><div class="fb"><i style="width:{100 * n / max_fail:.1f}%"></i></div>'
        f'<b>{n}</b></div>' for name, n in s["failures"]) or '<p class="muted">Sin rechazos en el período.</p>'
    repo_rows = "".join(
        f'<tr><td data-l="Repositorio"><b>{e(r["repo"])}</b></td>'
        f'<td data-l="Último"><span class="pill {"ok" if r["verdict"] == "certificado" else "ko"}">{e(r["verdict"] or "–")}</span></td>'
        f'<td data-l="Certificación" class="num">{_pct(r["rate"])}</td>'
        f'<td data-l="Mediana" class="num">{_pct(r["minutes"], " min")}</td>'
        f'<td data-l="Cobertura nueva">{_by_stack(r["coverage"], "new_code")}</td>'
        f'<td data-l="Mutación">{_by_stack(r["mutation"])}</td>'
        f'<td data-l="Inestables" class="num">{r["flaky"]}</td>'
        f'<td data-l="Tendencia">{_spark(r["trend"])}</td></tr>' for r in s["repos"])
    agents_html = _agents_section(data, e)
    flaky_list = "".join(f"<li><code>{e(t)}</code></li>" for t in s["flaky"][:12]) or "<li>Ninguna en el período.</li>"
    note = ('<p class="sample">Datos de ejemplo generados para mostrar el tablero; '
            'el workflow diario lo reemplaza con los datos reales de la organización.</p>') if data.get("sample") else ""
    kpis = [("Certificación de PR", _pct(s["rate"]), f"{s['prs']} PR en {data['days']} días"),
            ("Tiempo a certificación", _pct(s["minutes"], " min"), "mediana por ejecución"),
            ("Cobertura de código nuevo", _pct(s["new_code"]), "promedio, última ejecución por repo"),
            ("Puntaje de mutación", _pct(s["mutation"]), "promedio, última ejecución por repo"),
            ("Pruebas inestables", str(len(s["flaky"])), "distintas en el período"),
            ("PR de riesgo alto", _pct(s["high_risk"]), "del total de PR")]
    kpi_html = "".join(f'<div class="kpi"><span>{e(a)}</span><strong>{e(b)}</strong><small>{e(c)}</small></div>'
                       for a, b, c in kpis)
    page = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tablero de calidad QA</title>
<style>
:root{{color-scheme:light dark;--bg:light-dark(#ffffff,#16110f);--ink:light-dark(#1a1817,#f4ebe6);--mut:light-dark(#5b4f4a,#c9b8b0);--line:light-dark(#1a18171f,#f4ebe626);--band:light-dark(#ffe3dc,#2a1c18);--teal:light-dark(#0d7680,#5fc0c7);--cla:light-dark(#990f3d,#ff8fa8)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Libre Franklin",system-ui,sans-serif;overflow-x:clip}}
.band{{padding:clamp(24px,4vw,48px) max(5vw,16px)}}.wrap{{max-width:1240px;margin:0 auto}}
header.band{{background:var(--band)}}
h1{{font-size:clamp(30px,4vw,44px);line-height:1.05;letter-spacing:-.02em;margin:0 0 6px;text-wrap:balance}}
h2{{font-size:20px;margin:0 0 12px}}.muted,small{{color:var(--mut)}}
.sample{{font-size:14px;color:var(--cla);margin:8px 0 0}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(10.5em,1fr));gap:12px;margin-top:20px}}
.kpi{{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:14px}}
.kpi span{{display:block;font-size:14px;color:var(--mut)}}.kpi strong{{display:block;font-size:clamp(28px,3vw,36px);line-height:1.1;font-variant-numeric:tabular-nums}}
.kpi small{{font-size:13px}}
.grid{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(16px,3vw,40px)}}
.wk,.fr{{display:grid;grid-template-columns:4.5em minmax(0,1fr) 3.5em;gap:10px;align-items:center;margin:6px 0;font-size:14px}}
.fr{{grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) 2em}}
.wb,.fb{{display:flex;height:16px;background:color-mix(in srgb,var(--ink) 6%,transparent);border-radius:3px;overflow:hidden}}
.wb i,.fb i{{display:block;height:100%}}.ok{{background:var(--teal)}}.ko,.fb i{{background:var(--cla)}}
.wn,.fr b{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.lg{{display:flex;gap:14px;font-size:13px;color:var(--mut);margin-bottom:6px}}.lg i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}}
.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:15px}}
th,td{{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}th{{font-size:13px;color:var(--mut);font-weight:600}}
.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.pill{{font-size:13px;font-weight:600;padding:2px 8px;border-radius:10px;white-space:nowrap}}
.pill.ok{{background:color-mix(in srgb,var(--teal) 16%,transparent);color:var(--teal)}}.pill.ko{{background:color-mix(in srgb,var(--cla) 14%,transparent);color:var(--cla)}}
.spark{{width:120px;height:28px}}.spark polyline{{fill:none;stroke:var(--teal);stroke-width:2;vector-effect:non-scaling-stroke}}
ul{{padding-left:1.1em;margin:0}}li{{margin:4px 0}}code{{font-size:13px;overflow-wrap:anywhere}}
@media(max-width:760px){{.grid{{grid-template-columns:minmax(0,1fr)}}}}
@media(max-width:600px){{thead{{display:none}}tr{{display:grid;padding:10px 0;border-bottom:1px solid var(--line)}}td{{display:flex;justify-content:space-between;gap:12px;border:0;padding:3px 0;text-align:right}}td::before{{content:attr(data-l);color:var(--mut);text-align:left}}}}
</style></head><body>
<header class="band"><div class="wrap">
<h1>Calidad de {e(data['org'])}: {_pct(s['rate'])} de los PR se certifican</h1>
<p class="muted">Últimos {data['days']} días · actualizado {e(data['generated_at'][:16].replace('T', ' '))} UTC</p>{note}
<div class="kpis">{kpi_html}</div></div></header>
<section class="band"><div class="wrap grid">
<div><h2>Certificaciones por semana</h2><div class="lg"><span><i class="ok"></i>Certificados</span><span><i class="ko"></i>Rechazados</span></div>{week_rows}</div>
<div><h2>Controles que más rechazan</h2>{fail_rows}</div>
</div></section>
<section class="band" style="padding-top:0"><div class="wrap">
<h2>Por repositorio</h2><div class="scroll"><table>
<thead><tr><th>Repositorio</th><th>Último</th><th class="num">Certificación</th><th class="num">Mediana</th><th>Cobertura nueva</th><th>Mutación</th><th class="num">Inestables</th><th>Tendencia</th></tr></thead>
<tbody>{repo_rows}</tbody></table></div>
<h2 style="margin-top:28px">Pruebas inestables</h2><ul>{flaky_list}</ul>
</div></section>{agents_html}</body></html>"""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    return s
