"""Banco de certificación de agentes.

init:   arma el repositorio banco (proyecto base con defectos controlados + certificación + agentes).
agents: instala en el banco los agentes de una versión de qa-platform y los compila con gh-aw.
run:    por cada escenario abre un PR real en el banco, espera a que los agentes actúen, recolecta lo que
        produjeron (PRs, comentarios, evals), ejecuta las verificaciones locales (pruebas y mutación sobre
        el PR del agente), evalúa los criterios y certifica cada agente.
status: publica el veredicto como estado de commit en qa-platform (para exigirlo en la regla de rama).
"""
import datetime as dt
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

import yaml

from . import PLATFORM_DIR, agent_eval, gitdiff, mutation
from .factory import TEMPLATES, _render
from .plan import match
from .policy import get

BENCH_DIR = os.path.join(PLATFORM_DIR, "bench")
PENDING = {"queued", "in_progress", "waiting", "requested", "pending"}
STATUS_CONTEXT = "qa / certificación de agentes"


class GH:
    """Acceso a GitHub con el CLI gh (inyectable en pruebas)."""

    def __init__(self, repo):
        self.repo = repo

    def run(self, args, check=True, timeout=600):
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
        if check and proc.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args[:3])}…: {proc.stderr.strip()[:300]}")
        return proc.stdout if proc.returncode == 0 else None

    def api(self, path, method="GET", fields=None, paginate=False):
        args = ["api", "-X", method, path]
        if paginate:
            args += ["--paginate", "--slurp"]
        for k, v in (fields or {}).items():
            args += ["-f", f"{k}={v}"]
        out = self.run(args)
        if not out or not out.strip():
            return None
        data = json.loads(out)
        if paginate and isinstance(data, list) and all(isinstance(p, list) for p in data):
            return [x for page in data for x in page]
        return data

    def audit(self, run_id):
        out = self.run(["aw", "audit", str(run_id), "--json"], check=False, timeout=300)
        try:
            return json.loads(out) if out else None
        except ValueError:
            return None


def _git(args, cwd=".", check=True):
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {proc.stderr.strip()[:300]}")
    return proc.stdout


# ---------- init y agentes ----------

# En un repo de aplicación el agente actúa en toda rama que no sea del banco. En el banco, solo en
# las ramas de sus escenarios: un PR de mantenimiento del banco no debe gastar créditos de IA.
_FUERA_DEL_BANCO = re.compile(r"!startsWith\(([^,()]+), 'banco/'\) \|\| (startsWith\(\1, 'banco/[^']+/'\))")


def solo_ramas_del_banco(text):
    """Condición «if» del agente para el repositorio banco: solo sus ramas banco/<agente>/."""
    return _FUERA_DEL_BANCO.sub(r"\2", text)


def render_agents(dest, org, ref):
    """Copia las plantillas de agentes a dest/.github/workflows con ORG y REF, acotadas a las ramas del banco."""
    written = []
    for path in sorted(glob.glob(os.path.join(TEMPLATES, "agentes", "*.md"))):
        dst = os.path.join(dest, ".github", "workflows", os.path.basename(path))
        _render(path, dst, {"__ORG__": org, "__REF__": ref}, True)
        with open(dst, encoding="utf-8") as fh:
            text = fh.read()
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(solo_ramas_del_banco(text))
        written.append(os.path.relpath(dst, dest))
    return written


def init(dest, org, ref, force=False):
    """Crea el repositorio banco en dest (vacío o nuevo)."""
    if os.path.exists(os.path.join(dest, "pyproject.toml")) and not force:
        print(f"{dest} ya tiene un proyecto; use --force para reemplazarlo")
        return 1
    base = os.path.join(BENCH_DIR, "base")
    for root, _dirs, files in os.walk(base):
        for name in files:
            src = os.path.join(root, name)
            dst = os.path.join(dest, os.path.relpath(src, base))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
    mapping = {"__ORG__": org, "__REF__": ref, "__STACKS__": "#   - python en .\n#   - node en web"}
    _render(os.path.join(TEMPLATES, "qa.yml"), os.path.join(dest, ".github", "workflows", "qa.yml"), mapping, True)
    _render(os.path.join(TEMPLATES, "qa-banco.yml"), os.path.join(dest, ".github", "workflows", "qa-banco.yml"), mapping, True)
    _render(os.path.join(BENCH_DIR, "policy.yml"), os.path.join(dest, ".qa", "policy.yml"), mapping, True)
    agents = render_agents(dest, org, ref)
    print(json.dumps({"banco": dest, "agentes": agents}, ensure_ascii=False, indent=2))
    return 0


def agents_meta(workflows_dir):
    """Motor, modelo y skills declarados por cada agente instalado en el banco."""
    meta = {}
    for path in glob.glob(os.path.join(workflows_dir, "qa-*.md")):
        name = os.path.splitext(os.path.basename(path))[0]
        text = open(path, encoding="utf-8").read()
        parts = text.split("---")
        if len(parts) < 3:
            continue
        fm = yaml.safe_load(parts[1]) or {}
        engine = fm.get("engine")
        motor = engine.get("id") if isinstance(engine, dict) else engine
        modelo = engine.get("model") if isinstance(engine, dict) else None
        meta[name] = {"motor": motor or "copilot", "modelo": modelo or "por defecto",
                      "skills": [s.split("/skills/")[-1] for s in fm.get("skills") or []],
                      "evals_declaradas": len(fm.get("evals") or [])
                      if isinstance(fm.get("evals"), list) else len((fm.get("evals") or {}).get("questions", []))}
    return meta


# ---------- ejecución ----------

def branch_for(sc, stamp):
    return f"banco/{agent_eval.AGENTES[sc['agente']]['corto']}/{sc['id']}-{stamp}"


def materialize(gh, sc, stamp, cwd="."):
    """Crea la rama del escenario sobre main con sus cambios y abre el PR."""
    branch = branch_for(sc, stamp)
    _git(["checkout", "-q", "-B", branch, "origin/main"], cwd)
    overlay = os.path.join(sc["dir"], sc["pr"]["archivos"])
    for root, _dirs, files in os.walk(overlay):
        for name in files:
            src = os.path.join(root, name)
            dst = os.path.join(cwd, os.path.relpath(src, overlay))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
    for rel in sc["pr"].get("eliminar", []):
        if os.path.exists(os.path.join(cwd, rel)):
            _git(["rm", "-q", rel], cwd)
    _git(["add", "-A"], cwd)
    _git(["commit", "-q", "-m", sc["pr"].get("titulo", sc["id"])], cwd)
    _git(["push", "-q", "-f", "origin", branch], cwd)
    body = (sc["pr"].get("cuerpo") or "").rstrip() + f"\n\n<!-- qa-banco:{sc['id']} -->\n"
    pr = gh.api(f"repos/{gh.repo}/pulls", "POST",
                {"title": sc["pr"].get("titulo", sc["id"]), "head": branch, "base": "main", "body": body})
    number = pr["number"]
    for label in sc["pr"].get("etiquetas", []):
        gh.run(["label", "create", label, "-R", gh.repo, "--force"], check=False)
        gh.run(["pr", "edit", str(number), "-R", gh.repo, "--add-label", label])
    _git(["checkout", "-q", "--detach", "origin/main"], cwd)
    return {"branch": branch, "pr": number}


def _is_bench_run(run):
    """La propia ejecución del banco (y otras del banco en cola) no cuentan como pendientes."""
    own = os.environ.get("GITHUB_RUN_ID", "")
    return (own and str(run.get("id")) == own) or str(run.get("path", "")).endswith("/qa-banco.yml")


def wait_quiet(gh, since_iso, timeout_s, poll_s=60, min_wait_s=240, sleep=time.sleep, clock=time.time):
    """Espera a que no queden ejecuciones de Actions pendientes creadas desde since_iso."""
    start, quiet = clock(), 0
    while clock() - start < timeout_s:
        sleep(poll_s)
        # Sin el filtro «created» de la API: usa el índice de búsqueda, que puede omitir ejecuciones
        # en curso. Se filtra aquí por fecha.
        data = gh.api(f"repos/{gh.repo}/actions/runs?per_page=100") or {}
        pending = [r for r in data.get("workflow_runs", []) if r.get("status") in PENDING and not _is_bench_run(r)
                   and r.get("created_at", since_iso) >= since_iso]
        quiet = quiet + 1 if not pending else 0
        print(f"[banco] {len(pending)} ejecuciones pendientes", flush=True)
        # Tres sondeos seguidos sin pendientes: un workflow_run (explicador, reparador) puede tardar
        # 2–3 minutos en crearse después de que termina la certificación del escenario.
        if quiet >= 3 and clock() - start >= min_wait_s:
            return True
    return False


def _certification(comments):
    for c in comments:
        body = c.get("body") or ""
        if agent_eval.CERT_MARKER not in body:
            continue
        verdict = "certificado" if "✅ Certificado" in body else "rechazado" if "Rechazado" in body else None
        mut = {}
        m = re.search(r"\*\*Mutación:\*\*\s*([^\n·]+)", body)
        if m:
            for stack, num in re.findall(r"(\w+)\s+([\d.,]+)\s*%", m.group(1)):
                mut[stack] = float(num.replace(",", "."))
        return {"verdict": verdict, "mutation": mut}
    return None


def _comments(gh, number):
    data = gh.api(f"repos/{gh.repo}/issues/{number}/comments?per_page=100", paginate=True) or []
    return [{"user": (c.get("user") or {}).get("login", ""), "body": c.get("body") or ""} for c in data]


def collect(gh, rec):
    """Lo que hicieron los agentes en el PR del escenario."""
    prs = gh.api(f"repos/{gh.repo}/pulls?state=all&base={rec['branch']}&per_page=50") or []
    agent_prs = []
    for p in prs:
        files = gh.api(f"repos/{gh.repo}/pulls/{p['number']}/files?per_page=100", paginate=True) or []
        agent_prs.append({"number": p["number"], "title": p.get("title", ""), "head": (p.get("head") or {}).get("ref"),
                          "files": [{"filename": f["filename"], "status": f.get("status"), "patch": f.get("patch", "")}
                                    for f in files],
                          "certification": _certification(_comments(gh, p["number"])), "checks": {}})
    return {"agent_prs": agent_prs, "comments": _comments(gh, rec["pr"])}


def _run_cmd(cmd, cwd, timeout=1500):
    try:
        proc = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-6:]
        return proc.returncode == 0, " / ".join(tail)[-400:]
    except subprocess.TimeoutExpired:
        return False, f"superó {timeout} s"


def _fetch_pr(number, ref, cwd, attempts=3, pause=None):
    """Descarga el head de un PR en la rama local ref; reintenta ante fallas transitorias de GitHub."""
    for i in range(attempts):
        try:
            _git(["fetch", "-q", "origin", f"pull/{number}/head:{ref}"], cwd)
            return True
        except RuntimeError as exc:
            print(f"[banco] no se pudo descargar el PR #{number} (intento {i + 1}): {exc}", flush=True)
            if i + 1 < attempts:
                (pause or time.sleep)(10)
    return False


def local_checks(sc, outputs, policy, cwd="."):
    """Ejecuta comando_ok y mutacion_min sobre el código del PR del agente (worktree temporal)."""
    needed = [(agent_eval.criterion_id(c, i), c) for i, c in enumerate(sc["criterios"])
              if c["tipo"] in ("comando_ok", "mutacion_min")]
    if not needed:
        return
    cfg = get(policy, "mutation.by_stack.python", {}) or {}
    for pr in outputs["agent_prs"]:
        ref = f"banco-agente-{pr['number']}"
        if not _fetch_pr(pr["number"], ref, cwd):
            # Sin el código del PR no se puede verificar: el criterio falla con la causa, el banco sigue.
            for cid, _ in needed:
                pr["checks"][cid] = {"ok": False, "detalle": f"no se pudo descargar el código del PR #{pr['number']}"}
            continue
        wt = tempfile.mkdtemp(prefix=f"banco-{pr['number']}-")
        try:
            _git(["worktree", "add", "-q", "--force", wt, ref], cwd)
            for cid, c in needed:
                if c["tipo"] == "comando_ok":
                    ok, detail = _run_cmd(c["comando"], wt, int(c.get("timeout", 1500)))
                    pr["checks"][cid] = {"ok": ok, "detalle": ("pasa: " if ok else "falla: ") + detail}
                    continue
                diff = gitdiff.parse(_git(["diff", "-U0", "--no-color", "origin/main..." + ref], wt))
                changed = {p: info["added"] for p, info in diff.items()
                           if p.endswith(".py") and info["added"] and any(match(p, g) for g in c["archivos"])}
                if not changed:
                    pr["checks"][cid] = {"ok": False, "detalle": "no hay líneas a mutar en " + ", ".join(c["archivos"])}
                    continue
                res = mutation.run_python(changed, c.get("comando_pruebas", "python -m pytest -x -q -p no:cacheprovider"),
                                          int(cfg.get("max_mutants", 60)), int(c.get("presupuesto_min", 15)) * 60,
                                          int(cfg.get("per_mutant_seconds", 120)), cwd=wt)
                pct, killed, live = mutation.score(res)
                ok = pct is not None and pct >= float(c["minimo"])
                pr["checks"][cid] = {"ok": ok, "valor": pct,
                                     "detalle": f"mutación {pct if pct is not None else '–'} % ({killed} detectados, "
                                                f"{live} vivos; mínimo {c['minimo']} %)"}
        finally:
            _git(["worktree", "remove", "--force", wt], cwd, check=False)
            shutil.rmtree(wt, ignore_errors=True)


def collect_evals(gh, agents, since_iso):
    """Respuestas de las evals de gh-aw de cada agente durante la sesión del banco."""
    out = {}
    for name in agents:
        data = gh.api(f"repos/{gh.repo}/actions/workflows/{name}.lock.yml/runs?created=>={since_iso}&per_page=50") or {}
        runs = []
        for run in data.get("workflow_runs", []):
            if run.get("conclusion") in ("skipped", "cancelled"):
                continue
            ev = agent_eval.parse_evals(gh.audit(run["id"]) or {})
            if ev:
                runs.append(ev)
        if runs:
            out[name] = runs
    return out


def cleanup(gh, recs, cwd="."):
    for rec in recs:
        for p in rec.get("outputs", {}).get("agent_prs", []):
            gh.run(["pr", "close", str(p["number"]), "-R", gh.repo, "--delete-branch",
                    "--comment", "Cerrado por el banco de certificación de agentes."], check=False)
        gh.run(["pr", "close", str(rec["pr"]), "-R", gh.repo, "--delete-branch",
                "--comment", "Escenario evaluado; ver el resumen de la ejecución del banco."], check=False)


def run(policy, scenarios_dir, out_dir, only="", keep=False, gh=None, cwd=".", stamp=None,
        wait=wait_quiet, workflows_dir=".github/workflows", ref="", run_url="", pause=time.sleep):
    gh = gh or GH(os.environ.get("GITHUB_REPOSITORY", ""))
    scenarios = [s for s in agent_eval.load_scenarios(scenarios_dir, only)
                 if not agent_eval.AGENTES[s["agente"]].get("externo")]
    if not scenarios:
        print("No hay escenarios que ejecutar.")
        return 78
    for sc in scenarios:
        errs = agent_eval.validate_scenario(sc)
        if errs:
            raise ValueError(f"escenario {sc['id']}: " + "; ".join(errs))
    stamp = stamp or os.environ.get("GITHUB_RUN_ID") or dt.datetime.now().strftime("%Y%m%d%H%M")
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _git(["fetch", "-q", "origin", "main"], cwd)
    recs = []
    # Escalonar los escenarios: abrirlos todos a la vez dispara a los agentes en paralelo y Copilot
    # responde 429 (Too Many Requests).
    stagger = int(get(policy, "agents.bench.stagger_seconds", 45))
    for i, sc in enumerate(scenarios):
        if i and stagger:
            pause(stagger)
        rec = materialize(gh, sc, stamp, cwd)
        rec["sc"] = sc
        recs.append(rec)
        print(f"[banco] {sc['id']} → PR #{rec['pr']} ({rec['branch']})", flush=True)
    timeout = int(get(policy, "agents.bench.timeout_minutes", 60)) * 60
    if not wait(gh, since, timeout):
        print("[banco] Tiempo agotado esperando a los agentes; se evalúa lo disponible.")
    results = []
    for rec in recs:
        rec["outputs"] = collect(gh, rec)
        local_checks(rec["sc"], rec["outputs"], policy, cwd)
        results.append(agent_eval.score(rec["sc"], rec["outputs"]))
    agents = sorted({s["agente"] for s in scenarios})
    evals = collect_evals(gh, agents, since)
    cert = agent_eval.certify(results, policy, evals, agents_meta(os.path.join(cwd, workflows_dir)))
    cert.update({"ref": ref, "banco": gh.repo, "ejecucion": run_url})
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "certificacion-agentes.json"), "w", encoding="utf-8") as fh:
        json.dump(cert, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "salidas.json"), "w", encoding="utf-8") as fh:
        json.dump([{k: v for k, v in r.items() if k != "sc"} for r in recs], fh, ensure_ascii=False, indent=1)
    md = agent_eval.to_markdown(cert, ref, run_url)
    with open(os.path.join(out_dir, "resumen.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    if not keep:
        cleanup(gh, recs, cwd)
    return 0


def install_agents(org, ref, cwd=".", compile_cmd="gh aw compile", push=True):
    """Instala en el banco los agentes y la certificación de la versión ref de qa-platform."""
    render_agents(cwd, org, ref)
    mapping = {"__ORG__": org, "__REF__": ref, "__STACKS__": "#   - python en .\n#   - node en web"}
    _render(os.path.join(TEMPLATES, "qa.yml"), os.path.join(cwd, ".github", "workflows", "qa.yml"), mapping, True)
    if compile_cmd:
        proc = subprocess.run(["bash", "-c", compile_cmd], cwd=cwd, capture_output=True, text=True)
        print(proc.stdout[-2000:])
        if proc.returncode != 0:
            print(proc.stderr[-2000:])
            return 1
    _git(["add", ".github/workflows"], cwd)
    if not _git(["status", "--porcelain", ".github/workflows"], cwd).strip():
        print("Los agentes del banco ya están en esa versión.")
        return 0
    message = f"Agentes de qa-platform@{ref[:12]} para certificar"
    _git(["commit", "-q", "-m", message], cwd)
    if push:
        try:
            _git(["push", "-q", "origin", "HEAD:main"], cwd)
        except RuntimeError:
            # main avanzó (otra ejecución instaló sus agentes, o es un re-run sobre un commit viejo):
            # se rehace el commit sobre el main actual con los agentes de esta versión.
            _git(["fetch", "-q", "origin", "main"], cwd)
            _git(["reset", "-q", "--soft", "origin/main"], cwd)
            if not _git(["status", "--porcelain", ".github/workflows"], cwd).strip():
                print("Los agentes del banco ya están en esa versión.")
                return 0
            _git(["commit", "-q", "-m", message], cwd)
            _git(["push", "-q", "origin", "HEAD:main"], cwd)
    return 0


def verdict(path):
    if not os.path.exists(path):
        print(f"No existe {path}: el banco no terminó.")
        return 1
    with open(path, encoding="utf-8") as fh:
        cert = json.load(fh)
    return 0 if cert.get("veredicto") == "certificado" else 1


def status(gh, repo, sha, cert_path, url=""):
    """Publica el veredicto del banco como estado del commit de qa-platform evaluado."""
    if not os.path.exists(cert_path):
        fields = {"state": "error", "context": STATUS_CONTEXT, "description": "El banco no terminó"}
        if url:
            fields["target_url"] = url
        gh.api(f"repos/{repo}/statuses/{sha}", "POST", fields)
        return 1
    with open(cert_path, encoding="utf-8") as fh:
        cert = json.load(fh)
    ok = cert.get("veredicto") == "certificado"
    agentes = cert.get("agentes", {}).values()
    desc = (f"{sum(1 for a in agentes if a['veredicto'] == 'certificado')}/{len(cert.get('agentes', {}))} "
            "agentes certificados")
    fields = {"state": "success" if ok else "failure", "context": STATUS_CONTEXT, "description": desc}
    if url:
        fields["target_url"] = url
    gh.api(f"repos/{repo}/statuses/{sha}", "POST", fields)
    return 0
