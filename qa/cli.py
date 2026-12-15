"""Punto de entrada: python -m qa <comando>."""
import argparse
import json
import os
import subprocess
import sys

from . import (agent_eval, agent_metrics, bench, certify, coverage, dashboard, extras, factory, flaky, jira,
               mutation, plan, records, risk, sqlite_db)
from .detect import resolve_stacks
from .policy import get, load


def repo_root():
    proc = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "."


def _stacks(policy):
    raw = os.environ.get("QA_STACKS", "")
    return json.loads(raw) if raw.strip() else resolve_stacks(".", policy)


def build_parser():
    p = argparse.ArgumentParser(prog="qa", description="Plataforma de certificación QA")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("plan", help="Detecta stacks, suites y clave Jira; escribe outputs del job")

    g = sub.add_parser("get", help="Imprime un valor de la política (clave con puntos)")
    g.add_argument("key")

    e = sub.add_parser("exec-stack", help="Ejecuta un comando de la política en cada stack")
    e.add_argument("--suite", required=True)
    e.add_argument("--kind", required=True)
    e.add_argument("--name", required=True)
    e.add_argument("--quiet-missing", action="store_true", help="No registrar nada si ningún stack define el comando")

    sub.add_parser("setup-custom", help="Ejecuta stacks.<stack>.setup para toolchains no integrados")

    r = sub.add_parser("run", help="Ejecuta un comando y registra el control")
    r.add_argument("--suite", required=True)
    r.add_argument("--name", required=True)
    r.add_argument("--non-blocking", action="store_true")
    r.add_argument("--propagate", action="store_true", help="Sale con 1 si el comando falló")
    r.add_argument("command", nargs=argparse.REMAINDER)

    s = sub.add_parser("skip", help="Registra un control omitido")
    s.add_argument("--suite", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--reason", default="")

    rec = sub.add_parser("record", help="Registra un control a partir del outcome de un step")
    rec.add_argument("--suite", required=True)
    rec.add_argument("--name", required=True)
    rec.add_argument("--status", required=True, help="success | failure | skipped | cancelled")
    rec.add_argument("--non-blocking", action="store_true")
    rec.add_argument("--detail", default="")

    res = sub.add_parser("result", help="Consolida la suite; sale con 1 si hay bloqueantes fallidos")
    res.add_argument("--suite", required=True)

    c = sub.add_parser("coverage", help="Validador de cobertura")
    csub = c.add_subparsers(dest="action", required=True)
    cc = csub.add_parser("collect")
    cc.add_argument("--out", required=True)
    cg = csub.add_parser("gate")
    cg.add_argument("--coverage", required=True)

    d = sub.add_parser("db-explain")
    d.add_argument("--container", default="qa-db")

    fc = sub.add_parser("flaky-collect", help="Registra pruebas que pasaron al reintentar")
    fc.add_argument("--suite", required=True)

    sub.add_parser("test-guard", help="Detecta aserciones eliminadas y pruebas desactivadas en el diff")
    sub.add_parser("mutation-python", help="Muta las líneas Python cambiadas y corre las pruebas por mutante")
    sub.add_parser("mutation-gate", help="Puntaje de mutación por stack sobre las líneas cambiadas")

    sb = sub.add_parser("sqlite-build", help="Construye una base SQLite desde schema.sql/data.sql")
    sb.add_argument("--schema", required=True)
    sb.add_argument("--data", default="")
    sb.add_argument("--out", required=True)
    sb.add_argument("--quiet", action="store_true", help="No registrar controles (base de referencia)")

    si = sub.add_parser("sqlite-inspect", help="Integridad, diff de esquema, reglas y planes de una base SQLite")
    si.add_argument("--db", required=True)
    si.add_argument("--out", required=True)
    si.add_argument("--baseline-db", default="")
    si.add_argument("--baseline-json", default="")

    sg = sub.add_parser("findings-gate", help="Falla si un JSON de Semgrep o un SARIF tiene hallazgos bloqueantes")
    sg.add_argument("--file", required=True)
    sg.add_argument("--levels", default="error")

    pf = sub.add_parser("perf-compare")
    pf.add_argument("--summary", required=True)
    pf.add_argument("--baseline", required=True)

    ce = sub.add_parser("certify")
    ce.add_argument("--results-dir", required=True)
    ce.add_argument("--suites", default="[]")
    ce.add_argument("--upstream-failed", default="false")
    ce.add_argument("--out-dir", required=True)
    ce.add_argument("--jira-key", default="")
    ce.add_argument("--perfil", default="completo", help="completo | unitarias (certification.perfiles)")

    j = sub.add_parser("jira-publish")
    j.add_argument("--key", required=True)
    j.add_argument("--verdict", required=True)
    j.add_argument("--body-file", required=True)

    dc = sub.add_parser("dashboard-collect", help="Reúne certificados de los repos de la organización (gh)")
    dc.add_argument("--org", required=True)
    dc.add_argument("--days", type=int, default=30)
    dc.add_argument("--max-runs", type=int, default=30)
    dc.add_argument("--out", required=True)
    dc.add_argument("--sample", action="store_true", help="Genera datos de ejemplo en vez de consultar GitHub")
    dc.add_argument("--banco", default="", help="Repo banco de agentes (por defecto agents.bench.repo)")
    dr = sub.add_parser("dashboard-render", help="Genera el HTML del tablero")
    dr.add_argument("--data", required=True)
    dr.add_argument("--out", required=True)

    bi = sub.add_parser("bench-init", help="Crea el repositorio banco de certificación de agentes")
    bi.add_argument("--dir", required=True)
    bi.add_argument("--org", required=True)
    bi.add_argument("--ref", default="main")
    bi.add_argument("--force", action="store_true")
    ba = sub.add_parser("bench-agents", help="Instala y compila en el banco los agentes de una versión")
    ba.add_argument("--org", required=True)
    ba.add_argument("--ref", required=True)
    ba.add_argument("--no-compile", action="store_true")
    ba.add_argument("--no-push", action="store_true")
    br = sub.add_parser("bench-run", help="Ejecuta los escenarios del banco y certifica a los agentes")
    br.add_argument("--escenarios", required=True)
    br.add_argument("--out", required=True)
    br.add_argument("--solo", default="", help="Agente (nombre o corto) o id de escenario")
    br.add_argument("--conservar", action="store_true", help="No cerrar los PR al terminar")
    br.add_argument("--ref", default="")
    br.add_argument("--run-url", default="")
    bv = sub.add_parser("bench-verdict", help="Sale con 1 si algún agente no quedó certificado")
    bv.add_argument("--cert", required=True)
    bs = sub.add_parser("bench-status", help="Publica el veredicto como estado de commit")
    bs.add_argument("--repo", required=True)
    bs.add_argument("--sha", required=True)
    bs.add_argument("--cert", required=True)
    bs.add_argument("--url", default="")
    bp = sub.add_parser("bench-publish", help="Publica en qa-platform, como GitHub Actions, el estado que avisó el banco")
    bp.add_argument("--repo", required=True, help="Repositorio de qa-platform (owner/repo)")
    bp.add_argument("--banco", default="", help="Repositorio del banco (vars.QA_BANCO_REPO)")
    bp.add_argument("--sha", required=True)
    bp.add_argument("--run-id", required=True)
    bp.add_argument("--fase", required=True, help="pendiente | final")
    bj = sub.add_parser("bench-tickets", help="Tickets Jira por agente rechazado en el banco")
    bj.add_argument("--cert", required=True)
    bj.add_argument("--url", default="")
    bl = sub.add_parser("bench-validate", help="Valida la forma de los escenarios del banco")
    bl.add_argument("--escenarios", required=True)
    eg = sub.add_parser("agent-eval-gherkin", help="Evalúa la salida Gherkin del agente Rovo QA Planner")
    eg.add_argument("--historia", required=True)
    eg.add_argument("--salida", required=True)
    eg.add_argument("--out", default="")
    am = sub.add_parser("agent-metrics", help="Métricas de uso de los agentes en los repos (gh)")
    am.add_argument("--org", required=True)
    am.add_argument("--repos", default="", help="Repos separados por coma para leer comentarios")
    am.add_argument("--days", type=int, default=0)
    am.add_argument("--out", required=True)

    f = sub.add_parser("factory", help="Instala el pipeline en un repo")
    f.add_argument("--repo-dir", default=".")
    f.add_argument("--org", required=True)
    f.add_argument("--ref", default="v2")
    f.add_argument("--agents", action="store_true")
    f.add_argument("--force", action="store_true")
    f.add_argument("--qa-owners", default="", help="Dueños de código de QA, ej. @org/qa (escribe .github/CODEOWNERS)")
    f.add_argument("--perfil", default="completo", choices=["completo", "unitarias"],
                   help="completo: todas las suites; unitarias: pruebas unitarias, cobertura y mutación")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "factory":
        return factory.init(args.repo_dir, args.org, args.ref, args.agents, args.force, args.qa_owners, args.perfil)
    if args.cmd == "bench-init":
        return bench.init(args.dir, args.org, args.ref, args.force)
    if args.cmd == "bench-agents":
        return bench.install_agents(args.org, args.ref, ".", "" if args.no_compile else "gh aw compile --approve", not args.no_push)
    if args.cmd == "bench-verdict":
        return bench.verdict(args.cert)
    if args.cmd == "bench-status":
        return bench.status(bench.GH(args.repo), args.repo, args.sha, args.cert, args.url)
    if args.cmd == "bench-publish":
        from . import banco_estado
        cliente = banco_estado.Cliente(os.environ.get("BANCO_TOKEN", ""), os.environ.get("GH_TOKEN", ""))
        return banco_estado.publicar(cliente, args.repo, args.banco, args.sha, args.run_id, args.fase)
    if args.cmd == "bench-validate":
        bad = 0
        for sc in agent_eval.load_scenarios(args.escenarios):
            errs = agent_eval.validate_scenario(sc)
            bad += bool(errs)
            print(f"{'✗' if errs else '✓'} {sc['id']} ({sc['agente']})" + (": " + "; ".join(errs) if errs else ""))
        return 1 if bad else 0
    if args.cmd == "agent-eval-gherkin":
        import yaml
        with open(args.historia, encoding="utf-8") as fh:
            historia = yaml.safe_load(fh)
        with open(args.salida, encoding="utf-8") as fh:
            res = agent_eval.score_gherkin(historia, fh.read())
        for c in res["criterios"]:
            print(f"{'✓' if c['ok'] else '✗'} {c['id']}: {c['detalle']}")
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(res, fh, ensure_ascii=False, indent=1)
        print("Agente Rovo QA Planner: " + ("aprobado" if res["ok"] else "rechazado"))
        return 0 if res["ok"] else 1
    if args.cmd == "dashboard-collect":
        banco = args.banco or get(load(), "agents.bench.repo", "")
        data = dashboard.sample(days=args.days) if args.sample else dashboard.collect(
            args.org, args.days, args.max_runs, args.out, banco, get(load(), "agents.metrics", {}))
        if args.sample:
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1)
        return 0
    if args.cmd == "dashboard-render":
        with open(args.data, encoding="utf-8") as fh:
            dashboard.render(json.load(fh), args.out)
        return 0
    policy = load(repo_root())

    if args.cmd == "bench-run":
        return bench.run(policy, args.escenarios, args.out, args.solo, args.conservar,
                         ref=args.ref, run_url=args.run_url)
    if args.cmd == "bench-tickets":
        if not os.path.exists(args.cert):
            print(f"No existe {args.cert}: sin tickets.")
            return 0
        with open(args.cert, encoding="utf-8") as fh:
            jira.sync_agent_tickets(policy, json.load(fh), args.url)
        return 0
    if args.cmd == "agent-metrics":
        days = args.days or int(get(policy, "agents.metrics.days", 30))
        repos = [r for r in args.repos.split(",") if r]
        data = agent_metrics.collect(args.org, repos, days, get(policy, "agents.metrics", {}))
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        for a in data.values():
            print(f"{a['nombre']}: {a['prs']} PR, {a['comentarios']} comentarios" +
                  (f" · alertas: {', '.join(a['alertas'])}" if a["alertas"] else ""))
        return 0
    if args.cmd == "plan":
        return plan.run(policy)
    if args.cmd == "get":
        value = get(policy, args.key)
        if value is None:
            print("")
        elif isinstance(value, bool):
            print("true" if value else "false")
        elif isinstance(value, (dict, list)):
            print(json.dumps(value, ensure_ascii=False))
        else:
            print(value)
        return 0
    if args.cmd == "exec-stack":
        return extras.exec_stack(policy, _stacks(policy), args.suite, args.kind, args.name, args.quiet_missing)
    if args.cmd == "setup-custom":
        return extras.setup_custom(policy, _stacks(policy))
    if args.cmd == "run":
        cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not cmd:
            print("Falta el comando después de --", file=sys.stderr)
            return 2
        rec = records.run_cmd(args.suite, args.name, cmd, blocking=not args.non_blocking)
        return 1 if args.propagate and rec["status"] in ("fail", "warn") else 0
    if args.cmd == "skip":
        records.add(args.suite, args.name, "skip", False, args.reason)
        return 0
    if args.cmd == "record":
        blocking = not args.non_blocking
        records.add(args.suite, args.name, records.from_outcome(args.status, blocking), blocking, args.detail)
        return 0
    if args.cmd == "result":
        return records.finalize(args.suite)
    if args.cmd == "coverage":
        if args.action == "collect":
            return coverage.collect(policy, _stacks(policy), args.out)
        return coverage.gate(policy, args.coverage)
    if args.cmd == "db-explain":
        return extras.db_explain(policy, args.container)
    if args.cmd == "flaky-collect":
        return flaky.collect(policy, args.suite, repo_root())
    if args.cmd == "test-guard":
        return risk.guard(policy)
    if args.cmd == "mutation-python":
        return mutation.python_command(policy, os.environ.get("QA_STACK_DIR", "."))
    if args.cmd == "mutation-gate":
        return mutation.gate(policy, _stacks(policy), repo_root())
    if args.cmd == "sqlite-build":
        ok = sqlite_db.build(policy, args.schema, args.data, args.out, record=not args.quiet)
        return 0 if ok or not args.quiet else 1
    if args.cmd == "sqlite-inspect":
        return sqlite_db.inspect(policy, args.db, args.out, args.baseline_db, args.baseline_json)
    if args.cmd == "findings-gate":
        return extras.findings_gate(args.file, args.levels.split(","))
    if args.cmd == "perf-compare":
        return extras.perf_compare(args.summary, args.baseline, float(get(policy, "perf.max_p95_regression_pct", 10)))
    if args.cmd == "certify":
        return certify.run(policy, args.results_dir, args.suites, args.upstream_failed.lower() == "true",
                           args.out_dir, args.jira_key, args.perfil)
    if args.cmd == "jira-publish":
        return jira.publish(policy, args.key, args.verdict, args.body_file, os.environ.get("GITHUB_EVENT_NAME", ""))
    return 2
