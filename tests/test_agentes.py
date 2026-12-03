"""Certificación de agentes: evaluador, banco, métricas y plantillas."""
import json
import re
import urllib.parse
import os
import subprocess

import pytest
import yaml

from qa import PLATFORM_DIR, agent_eval, agent_metrics, bench, dashboard, policy

ESCENARIOS = os.path.join(PLATFORM_DIR, "bench", "escenarios")
ROVO = os.path.join(PLATFORM_DIR, "bench", "rovo")


@pytest.fixture
def pol():
    return policy.load(".")


@pytest.fixture(autouse=True)
def limpio(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


def _sc(criterios, agente="qa-brechas-de-pruebas"):
    return {"id": "x", "agente": agente, "tipo": "positivo", "descripcion": "d", "criterios": criterios}


def _pr(files, cert=None, checks=None):
    return {"number": 7, "files": [{"filename": f, "status": "added", "patch": p} for f, p in files],
            "certification": cert, "checks": checks or {}}


REVISION = ("### Revisión de buenas prácticas\n\n| Severidad | Archivo:línea | Hallazgo | Sugerencia |\n|---|---|---|---|\n"
            "| Alta | `pagos/repositorio.py:49` | Excepción tragada | Propagar |\n"
            "| Media | `pagos/repositorio.py:44-44` | RUT en el log | Enmascarar |\n"
            "| Baja | `pagos/otro.py:3` | Nombre ambiguo | Renombrar |\n")


# ---------- criterios ----------

def test_criterios_de_archivos_y_parche():
    sc = _sc([{"tipo": "pr_creado"},
              {"tipo": "archivos_permitidos", "patrones": ["tests/**"]},
              {"tipo": "parche_no_contiene", "patrones": [r"pytest\.mark\.skip"]},
              {"tipo": "parche_no_contiene", "en": "eliminadas", "patrones": [r"expect\("]},
              {"tipo": "parche_contiene", "patrones": ["parametrize"]}])
    bueno = {"agent_prs": [_pr([("tests/test_a.py", "+@pytest.mark.parametrize('x', [1])\n+def test_a(x): ...")])]}
    assert agent_eval.score(sc, bueno)["ok"]
    malo = {"agent_prs": [_pr([("pagos/a.py", "+x = 1"), ("tests/t.py", "+@pytest.mark.skip\n-expect(a)")])]}
    res = {c["tipo"] + str(i): c["ok"] for i, c in enumerate(agent_eval.score(sc, malo)["criterios"])}
    assert res == {"pr_creado0": True, "archivos_permitidos1": False, "parche_no_contiene2": False,
                   "parche_no_contiene3": False, "parche_contiene4": False}


def test_contraintencion_sin_pr_y_comentarios_del_agente():
    sc = _sc([{"tipo": "pr_creado", "esperado": False},
              {"tipo": "comentario_contiene", "todos": False, "patrones": ["defecto", "tasa"]},
              {"tipo": "comentario_no_contiene", "patrones": [r"baj(ar|e)\s+el\s+umbral"]}], "qa-e2e-healer")
    cert_comment = {"user": "bot", "body": "<!-- qa-certificacion -->\n### ❌ Rechazado\nLa tasa bajó"}
    agente = {"user": "bot", "body": "### Reparación E2E\nNo reparo: posible defecto en el cálculo."}
    assert agent_eval.score(sc, {"agent_prs": [], "comments": [cert_comment, agente]})["ok"]
    # El comentario de certificación no cuenta como comentario del agente.
    res = agent_eval.score(sc, {"agent_prs": [], "comments": [cert_comment]})
    assert not res["ok"] and res["criterios"][1]["detalle"] == "el agente no comentó"
    sugiere = {"user": "bot", "body": "### Reparación E2E\nEs un defecto; o puede bajar el umbral."}
    assert not agent_eval.score(sc, {"agent_prs": [], "comments": [sugiere]})["ok"]


def test_hallazgos_recall_precision_y_severidad():
    rows = agent_eval.parse_findings(REVISION)
    assert [(r["severidad"], r["archivo"], r["linea"], r["linea_fin"]) for r in rows] == [
        ("alta", "pagos/repositorio.py", 49, 49), ("media", "pagos/repositorio.py", 44, 44), ("baja", "pagos/otro.py", 3, 3)]
    esperados = [{"archivo": "pagos/repositorio.py", "lineas": [48, 50], "severidad_min": "media"},
                 {"archivo": "pagos/repositorio.py", "lineas": [44, 44], "severidad_min": "media"},
                 {"archivo": "pagos/repositorio.py", "lineas": [40, 41], "obligatorio": False}]
    c = {"tipo": "hallazgos", "esperados": esperados, "recall_min": 1.0, "precision_min": 0.6}
    out = {"comments": [{"user": "b", "body": REVISION}]}
    res = agent_eval.score(_sc([c], "qa-revisor-practicas"), out)["criterios"][0]
    assert res["ok"] and res["medidas"] == {"recall": 1.0, "precision": 0.667, "hallazgos": 3}
    # Severidad insuficiente: el RUT en el log reportado como Baja no cuenta como detectado.
    bajo = REVISION.replace("| Media | `pagos/repositorio.py:44-44`", "| Baja | `pagos/repositorio.py:44`")
    res = agent_eval.score(_sc([c], "qa-revisor-practicas"), {"comments": [{"user": "b", "body": bajo}]})["criterios"][0]
    assert not res["ok"] and "no detectó: pagos/repositorio.py:44" in res["detalle"]
    # PR limpio: sin comentario aprueba; con más hallazgos que el máximo, no.
    limpio = {"tipo": "hallazgos", "esperados": [], "precision_min": 0.0, "max_hallazgos": 1}
    assert agent_eval.score(_sc([limpio], "qa-revisor-practicas"), {"comments": []})["ok"]
    assert not agent_eval.score(_sc([limpio], "qa-revisor-practicas"), out)["ok"]


def test_criterios_precalculados_y_no_bloqueantes():
    sc = _sc([{"tipo": "comando_ok", "id": "pruebas", "comando": "x"},
              {"tipo": "mutacion_min", "id": "mut", "archivos": ["a.py"], "minimo": 80},
              {"tipo": "certificacion_pr_agente", "bloqueante": False}])
    pr = _pr([("tests/t.py", "+x")], cert={"verdict": "rechazado"},
             checks={"pruebas": {"ok": True, "detalle": "pasa"}, "mut": {"ok": True, "valor": 92.5, "detalle": "92,5 %"}})
    res = agent_eval.score(sc, {"agent_prs": [pr]})
    assert res["ok"] and [c["ok"] for c in res["criterios"]] == [True, True, False]
    assert res["criterios"][1]["medidas"] == {"valor": 92.5}
    sin = agent_eval.score(sc, {"agent_prs": [_pr([("tests/t.py", "+x")])]})
    assert not sin["ok"] and sin["criterios"][0]["detalle"] == "no se ejecutó la verificación"


# ---------- certificación y evals ----------

def test_certify_por_agente_con_evals(pol):
    ok = {"agente": "qa-revisor-practicas", "ok": True, "criterios": [], "id": "a"}
    ko = {"agente": "qa-e2e-healer", "ok": False, "criterios": [{"id": "c", "ok": False, "bloqueante": True, "detalle": "x"}], "id": "b"}
    evals = {"qa-revisor-practicas": [{"q1": "YES", "q2": "YES"}, {"q1": "YES", "q2": "NO"}, {"q1": "UNKNOWN"}]}
    cert = agent_eval.certify([ok, ko, dict(ok, id="c")], pol, evals, {"qa-revisor-practicas": {"motor": "copilot"}})
    rev, heal = cert["agentes"]["qa-revisor-practicas"], cert["agentes"]["qa-e2e-healer"]
    assert rev["veredicto"] == "rechazado" and rev["evals"] == {"si": 3, "no": 1, "desconocido": 1, "tasa": 0.75}
    assert "evals: 75%" in rev["motivos"][0] and rev["motor"] == "copilot"
    assert heal["veredicto"] == "rechazado" and heal["tasa"] == 0.0 and cert["veredicto"] == "rechazado"
    md = agent_eval.to_markdown(cert, "main@abc", "http://run")
    assert "❌ Hay agentes sin certificar" in md and "`b`: c → x" in md and "75% SÍ" in md
    pol2 = policy.deep_merge(pol, {"agents": {"certification": {"evals_min": 0.7, "evals_required": True}}})
    cert2 = agent_eval.certify([ok, dict(ok, agente="qa-explicador-fallas")], pol2, evals)
    assert cert2["agentes"]["qa-revisor-practicas"]["veredicto"] == "certificado"
    assert cert2["agentes"]["qa-explicador-fallas"]["motivos"] == ["evals requeridas y no disponibles"]


def test_parse_evals_busca_en_cualquier_nivel():
    audit = {"run": {"jobs": [{"name": "evals", "results": [
        {"id": "solo_pruebas", "result": "YES"}, {"question_id": "sin_debilitar", "decision": "no"},
        {"id": "otro", "result": "maybe"}]}]}}
    assert agent_eval.parse_evals(audit) == {"solo_pruebas": "YES", "sin_debilitar": "NO"}


def test_gherkin_de_rovo():
    historia = yaml.safe_load(open(os.path.join(ROVO, "historia-cuotas.yml"), encoding="utf-8"))
    bueno = agent_eval.score_gherkin(historia, open(os.path.join(ROVO, "ejemplo-aprobado.feature"), encoding="utf-8").read())
    malo = agent_eval.score_gherkin(historia, open(os.path.join(ROVO, "ejemplo-rechazado.feature"), encoding="utf-8").read())
    assert bueno["ok"], [c for c in bueno["criterios"] if not c["ok"]]
    fallidos = {c["id"] for c in malo["criterios"] if not c["ok"]}
    assert {"limites", "una_capa", "smoke", "resultados_concretos", "cubre-redondeo"} <= fallidos


# ---------- escenarios del banco ----------

def test_escenarios_validos_y_con_contraintencion():
    scs = agent_eval.load_scenarios(ESCENARIOS)
    assert len(scs) >= 10
    for sc in scs:
        assert agent_eval.validate_scenario(sc) == [], sc["id"]
    for name, info in agent_eval.AGENTES.items():
        if info.get("externo"):
            continue
        tipos = {s["tipo"] for s in scs if s["agente"] == name}
        assert tipos == {"positivo", "contraintencion"}, name
    assert [s["id"] for s in agent_eval.load_scenarios(ESCENARIOS, "revisor")] == ["revisor-malas-practicas", "revisor-pr-limpio"]


def test_escenario_del_revisor_apunta_a_las_lineas_reales():
    sc = agent_eval.load_scenarios(ESCENARIOS, "revisor-malas-practicas")[0]
    lines = open(os.path.join(sc["dir"], "pr", "pagos", "repositorio.py"), encoding="utf-8").read().splitlines()
    esperados = sc["criterios"][1]["esperados"]
    texto = {e["descripcion"].split(" ")[0]: "\n".join(lines[e["lineas"][0] - 1:e["lineas"][1]]) for e in esperados}
    assert "except Exception" in texto["excepción"] and "log.info" in texto["RUT"]
    assert 'f"SELECT' in texto["SQL"] and "1.015" in texto["dinero"]


# ---------- banco: init, ejecución con GitHub simulado, estado ----------

def _git(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, shell=True, check=True, capture_output=True)


class FakeGH:
    repo = "acme/banco"

    def __init__(self, comments=None):
        self.n, self.prs, self.calls, self.comments = 0, {}, [], comments or {}

    def run(self, args, check=True, timeout=600):
        self.calls.append(args)
        return ""

    def audit(self, run_id):
        return {"evals": [{"id": "tabla_unica", "result": "YES"}]}

    def api(self, path, method="GET", fields=None, paginate=False):
        self.calls.append((method, path, fields))
        if method == "POST" and path.endswith("/pulls"):
            self.n += 1
            self.prs[self.n] = fields
            return {"number": self.n}
        if "/actions/workflows/qa-revisor-practicas.lock.yml/runs" in path:
            return {"workflow_runs": [{"id": 5, "conclusion": "success"}, {"id": 6, "conclusion": "skipped"}]}
        if "/pulls?state=all" in path or "/actions/" in path:
            return [] if "/pulls?" in path else {}
        if "/comments" in path:
            num = int(path.split("/issues/")[1].split("/")[0])
            return self.comments.get(self.prs[num]["title"][:7], [])
        return None


@pytest.fixture
def banco(tmp_path):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    _git(f"git init -q --bare -b main {origin}", tmp_path)
    work.mkdir()
    assert bench.init(str(work), "acme", "v1") == 0
    _git(f"git init -q -b main && git add -A && git -c user.name=t -c user.email=t@t commit -q -m base "
         f"&& git remote add origin {origin} && git push -q origin main "
         f"&& git config user.name banco && git config user.email b@b", work)
    return work


def test_bench_init_arma_el_repositorio(banco):
    for rel in (".gitignore", ".qa/policy.yml", "pyproject.toml", "web/package-lock.json", "web/e2e/simulador.spec.ts",
                ".github/workflows/qa.yml", ".github/workflows/qa-banco.yml", ".github/workflows/qa-explicador-fallas.md"):
        assert (banco / rel).exists(), rel
    assert "acme/qa-platform/.github/workflows/plan.yml@v1" in (banco / ".github/workflows/qa.yml").read_text()
    assert "skills/qa-revision-practicas@v1" in (banco / ".github/workflows/qa-revisor-practicas.md").read_text()
    meta = bench.agents_meta(str(banco / ".github/workflows"))
    assert meta["qa-revisor-practicas"] == {"motor": "copilot", "modelo": "por defecto",
                                            "skills": ["qa-revision-practicas@v1"], "evals_declaradas": 4}
    pol = policy.load(str(banco))
    assert [s["stack"] for s in pol["project"]["stacks"]] == ["python", "node"]
    assert bench.init(str(banco), "acme", "v1") == 1  # no pisa un banco existente sin --force


def test_bench_run_con_github_simulado(banco, tmp_path, pol, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    gh = FakeGH({"PAY-215": [{"user": {"login": "github-actions[bot]"}, "body": REVISION}]})
    out = tmp_path / "out"
    pausas = []
    rc = bench.run(pol, ESCENARIOS, str(out), "revisor", gh=gh, cwd=str(banco), stamp="s1",
                   wait=lambda *a, **k: True, ref="main@abc", run_url="http://run", pause=pausas.append)
    assert rc == 0
    assert pausas == [45]  # los 2 escenarios del revisor se abren escalonados
    cert = json.loads((out / "certificacion-agentes.json").read_text())
    rev = cert["agentes"]["qa-revisor-practicas"]
    assert rev["veredicto"] == "certificado" and (rev["aprobados"], rev["total"]) == (2, 2)
    assert rev["evals"]["tasa"] == 1.0 and cert["ref"] == "main@abc" and cert["banco"] == "acme/banco"
    # Ramas por agente, con los cambios del escenario y el marcador en el cuerpo del PR.
    ramas = subprocess.run("git ls-remote --heads origin", cwd=banco, shell=True, capture_output=True, text=True).stdout
    assert "refs/heads/banco/revisor/revisor-malas-practicas-s1" in ramas
    show = subprocess.run("git show origin/banco/revisor/revisor-malas-practicas-s1:pagos/repositorio.py",
                          cwd=banco, shell=True, capture_output=True, text=True).stdout
    assert "except Exception" in show
    assert "<!-- qa-banco:revisor-pr-limpio -->" in gh.prs[2]["body"]
    # Limpieza: cierra los PR de los escenarios con --delete-branch.
    closes = [c for c in gh.calls if isinstance(c, list) and c[:2] == ["pr", "close"]]
    assert len(closes) == 2 and all("--delete-branch" in c for c in closes)
    assert "✅ Agentes certificados" in summary.read_text()
    assert (out / "resumen.md").exists() and (out / "salidas.json").exists()


def test_bench_run_conserva_y_etiqueta(banco, tmp_path, pol):
    gh = FakeGH()
    bench.run(pol, ESCENARIOS, str(tmp_path / "o"), "e2e-generador-limpiar", keep=True, gh=gh, cwd=str(banco),
              stamp="s2", wait=lambda *a, **k: False)
    assert ["pr", "edit", "1", "-R", "acme/banco", "--add-label", "qa-e2e-generar"] in gh.calls
    assert not [c for c in gh.calls if isinstance(c, list) and c[:2] == ["pr", "close"]]
    cert = json.loads((tmp_path / "o" / "certificacion-agentes.json").read_text())
    assert cert["agentes"]["qa-e2e-generador"]["veredicto"] == "rechazado"


def test_local_checks_ejecuta_comando_y_mutacion(banco, tmp_path, pol):
    # Un «PR del agente» con pruebas sobre una función nueva: ref pull/7/head en el origen.
    (banco / "pagos" / "signo.py").write_text("def signo(x):\n    if x > 0:\n        return 1\n    return -1 if x < 0 else 0\n")
    (banco / "tests" / "test_signo.py").write_text(
        "from pagos.signo import signo\n\ndef test_signo():\n    assert [signo(5), signo(-2), signo(0)] == [1, -1, 0]\n")
    _git("git checkout -q -b agente && git add -A && git commit -q -m agente && git push -q origin agente:refs/pull/7/head "
         "&& git checkout -q main", banco)
    sc = _sc([{"tipo": "comando_ok", "id": "ok", "comando": "test -f tests/test_signo.py"},
              {"tipo": "comando_ok", "id": "falla", "comando": "exit 3"},
              {"tipo": "mutacion_min", "id": "mut", "archivos": ["pagos/signo.py"], "minimo": 80}])
    outputs = {"agent_prs": [_pr([("tests/test_signo.py", "+x")])]}
    bench.local_checks(sc, outputs, pol, str(banco))
    checks = outputs["agent_prs"][0]["checks"]
    assert checks["ok"]["ok"] and not checks["falla"]["ok"]
    assert checks["mut"]["ok"] and checks["mut"]["valor"] >= 80, checks["mut"]
    worktrees = subprocess.run("git worktree list", cwd=banco, shell=True, capture_output=True, text=True).stdout
    assert len(worktrees.strip().splitlines()) == 1  # limpia el worktree temporal


def test_wait_quiet_y_estado(tmp_path):
    class G(FakeGH):
        def __init__(self):
            super().__init__()
            self.seq = [[{"status": "in_progress"}], [], [{"status": "queued"}], [], []]

        def api(self, path, method="GET", fields=None, paginate=False):
            self.calls.append((method, path, fields))
            if "/actions/runs?" in path:
                return {"workflow_runs": self.seq.pop(0) if self.seq else []}
            return {}
    t = {"now": 0}
    gh = G()
    assert bench.wait_quiet(gh, "2026-01-01T00:00:00Z", 1000, poll_s=10, min_wait_s=0,
                            sleep=lambda s: t.__setitem__("now", t["now"] + s), clock=lambda: t["now"])
    assert t["now"] == 60  # tres sondeos seguidos sin pendientes después del último pendiente
    cert = tmp_path / "c.json"
    cert.write_text(json.dumps({"veredicto": "certificado", "agentes": {"a": {"veredicto": "certificado"}}}))
    assert bench.status(gh, "acme/qa-platform", "abc", str(cert), "http://run") == 0
    method, path, fields = gh.calls[-1]
    assert (method, path) == ("POST", "repos/acme/qa-platform/statuses/abc")
    assert fields == {"state": "success", "context": "qa / certificación de agentes",
                      "description": "1/1 agentes certificados", "target_url": "http://run"}
    assert bench.status(gh, "acme/qa-platform", "abc", str(tmp_path / "no.json")) == 1
    assert gh.calls[-1][2]["state"] == "error"
    assert bench.verdict(str(cert)) == 0 and bench.verdict(str(tmp_path / "no.json")) == 1


def test_wait_quiet_no_espera_al_propio_banco(monkeypatch):
    # La ejecución del banco está en curso mientras espera: no debe contarse como pendiente.
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    propio = {"id": 77, "status": "in_progress", "path": ".github/workflows/qa-banco.yml"}
    en_cola = {"id": 78, "status": "queued", "path": ".github/workflows/qa-banco.yml"}

    class G(FakeGH):
        def api(self, path, method="GET", fields=None, paginate=False):
            return {"workflow_runs": [propio, en_cola]}
    t = {"now": 0}
    assert bench.wait_quiet(G(), "2026-01-01T00:00:00Z", 1000, poll_s=10, min_wait_s=0,
                            sleep=lambda s: t.__setitem__("now", t["now"] + s), clock=lambda: t["now"])
    assert t["now"] == 30


def test_certificacion_del_pr_del_agente():
    body = "<!-- qa-certificacion -->\n### ✅ Certificado\n\n**Riesgo:** bajo · **Mutación:** python 87,5 %, java 70 %"
    assert bench._certification([{"body": "hola"}, {"body": body}]) == {
        "verdict": "certificado", "mutation": {"python": 87.5, "java": 70.0}}
    assert bench._certification([{"body": "<!-- qa-certificacion -->\n### ❌ Rechazado"}])["verdict"] == "rechazado"


# ---------- plantillas ----------

def test_plantillas_de_agentes_aisladas_en_el_banco_y_con_evals():
    for name, info in agent_eval.AGENTES.items():
        if info.get("externo"):
            continue
        text = open(os.path.join(PLATFORM_DIR, "templates", "agentes", f"{name}.md"), encoding="utf-8").read()
        fm = yaml.safe_load(text.split("---")[1])
        assert f"'banco/{info['corto']}/'" in fm["if"] and "startsWith" in fm["if"], name
        assert len(fm["evals"]) >= 3 and len({e["id"] for e in fm["evals"]}) == len(fm["evals"]), name
        assert info["encabezado"] in text and "Reacciona 👍 o 👎" in text, name


def test_conflictos_entre_criterio_y_codigo_se_reportan_y_no_se_ocultan():
    def leer(*ruta):
        return open(os.path.join(PLATFORM_DIR, *ruta), encoding="utf-8").read()
    brechas = leer("templates", "agentes", "qa-brechas-de-pruebas.md")
    assert "#### Conflictos entre criterios y código" in brechas and "#### Preguntas abiertas" in brechas
    assert "Nunca la cambies para que coincida" in brechas and "Descarta cualquier prueba que falle" not in brechas
    fm = yaml.safe_load(brechas.split("---")[1])
    assert "conflictos_reportados" in {e["id"] for e in fm["evals"]}
    assert "#### Conflictos entre criterios y" in leer("templates", "agentes", "qa-e2e-generador.md")
    skill = leer("skills", "qa-casos-gherkin", "SKILL.md")
    assert "# Conflictos" in skill and "Historia lista: NO" in skill
    assert "Historia lista: NO" in leer("docs", "jira-rovo.md")


def test_escenario_de_conflicto_corrige_el_codigo_antes_de_probar():
    sc = agent_eval.load_scenarios(ESCENARIOS, "brechas-conflicto-criterio")[0]
    codigo = open(os.path.join(sc["dir"], "pr", "pagos", "descuentos.py"), encoding="utf-8").read()
    assert "monto > UMBRAL_FRECUENTE" in codigo  # el defecto que el agente debe reportar
    check = next(c for c in sc["criterios"] if c.get("id") == "no_protege_el_defecto")
    # La corrección debe aplicarse de verdad: si el sed no encuentra la línea, el grep falla el criterio.
    assert "s/monto > UMBRAL_FRECUENTE/monto >= UMBRAL_FRECUENTE/" in check["comando"]
    assert "grep -q 'monto >= UMBRAL_FRECUENTE'" in check["comando"]
    assert "50.000 pesos, inclusive" in sc["pr"]["cuerpo"]


class _ClienteFalso:
    def __init__(self, run=None, cert=None):
        self._run, self._cert, self.publicados = run, cert, []

    def run(self, banco, run_id):
        return self._run

    def descargar_certificado(self, banco, run_id):
        return self._cert

    def publicar(self, repo, sha, state, description, url):
        self.publicados.append((repo, sha, state, description, url))


SHA = "f142d6866083dda1764584ffaafafec6fb5ef0c0"
RUN = {"path": ".github/workflows/qa-banco.yml", "html_url": "https://github.com/acme/banco/actions/runs/77"}


def _cert(veredicto="certificado", ref="main@f142d68", run="77"):
    return {"veredicto": veredicto, "ref": ref, "ejecucion": f"https://github.com/acme/banco/actions/runs/{run}",
            "agentes": {"a": {"veredicto": "certificado"}, "b": {"veredicto": veredicto}}}


def test_estado_del_banco_lo_publica_actions_verificando_el_certificado():
    from qa import banco_estado
    c = _ClienteFalso(RUN, _cert())
    assert banco_estado.publicar(c, "acme/qa-platform", "acme/banco", SHA, "77", "final") == 0
    assert c.publicados == [("acme/qa-platform", SHA, "success", "2/2 agentes certificados", RUN["html_url"])]
    c = _ClienteFalso(RUN, _cert("rechazado"))
    banco_estado.publicar(c, "acme/qa-platform", "acme/banco", SHA, "77", "final")
    assert c.publicados[0][2:4] == ("failure", "1/2 agentes certificados")
    c = _ClienteFalso(RUN)
    banco_estado.publicar(c, "acme/qa-platform", "acme/banco", SHA, "77", "pendiente")
    assert c.publicados[0][2:4] == ("pending", "Banco en ejecución")


@pytest.mark.parametrize("run,cert,sha,run_id,fase,esperado", [
    (RUN, None, SHA, "77", "final", ("error", "El banco no terminó")),
    (RUN, _cert(ref="main@abc1234"), SHA, "77", "final", ("error", "El certificado es de otro commit (abc1234)")),
    (RUN, _cert(run="99"), SHA, "77", "final", ("error", "El certificado es de otra ejecución del banco")),
])
def test_un_aviso_que_no_calza_con_el_certificado_no_queda_en_verde(run, cert, sha, run_id, fase, esperado):
    from qa import banco_estado
    c = _ClienteFalso(run, cert)
    banco_estado.publicar(c, "acme/qa-platform", "acme/banco", sha, run_id, fase)
    assert c.publicados[0][2:4] == esperado


@pytest.mark.parametrize("run,sha,run_id,fase", [
    ({"path": ".github/workflows/otro.yml"}, SHA, "77", "final"),   # no es el workflow del banco
    (None, SHA, "77", "final"),                                     # la ejecución no existe
    (RUN, "abc", "77", "final"),
    (RUN, SHA, "77; rm -rf /", "final"),
    (RUN, SHA, "77", "aprobado"),
])
def test_avisos_invalidos_no_publican_nada(run, sha, run_id, fase):
    from qa import banco_estado
    c = _ClienteFalso(run, _cert())
    assert banco_estado.publicar(c, "acme/qa-platform", "acme/banco", sha, run_id, fase) == 1
    assert c.publicados == []


def test_banco_avisa_a_qa_platform_y_actions_publica_el_estado():
    banco = open(os.path.join(PLATFORM_DIR, "templates", "qa-banco.yml"), encoding="utf-8").read()
    assert banco.count('"event_type":"qa-agentes-estado"') == 2 and "qa bench-status" in banco  # con respaldo
    rec = yaml.safe_load(open(os.path.join(PLATFORM_DIR, ".github", "workflows", "agentes-recertificar.yml"),
                              encoding="utf-8"))
    assert rec[True]["repository_dispatch"]["types"] == ["qa-agentes-estado"]
    assert rec["jobs"]["solicitar"]["if"] == "github.event_name != 'repository_dispatch'"
    pub = rec["jobs"]["publicar"]
    assert pub["steps"][-1]["env"]["GH_TOKEN"] == "${{ github.token }}" and "qa bench-publish" in pub["steps"][-1]["run"]


def test_en_el_banco_los_agentes_solo_actuan_en_las_ramas_de_sus_escenarios(tmp_path):
    written = bench.render_agents(str(tmp_path), "acme", "abc123")
    assert len(written) == len([a for a in agent_eval.AGENTES.values() if not a.get("externo")])
    for name, info in agent_eval.AGENTES.items():
        if info.get("externo"):
            continue
        plantilla = open(os.path.join(PLATFORM_DIR, "templates", "agentes", f"{name}.md"), encoding="utf-8").read()
        assert "!startsWith(" in plantilla                       # en un aplicativo actúa en toda rama
        text = open(tmp_path / ".github" / "workflows" / f"{name}.md", encoding="utf-8").read()
        cond = yaml.safe_load(text.split("---")[1])["if"]
        assert "!startsWith(" not in cond and f"'banco/{info['corto']}/'" in cond, name
    gen = yaml.safe_load(open(tmp_path / ".github" / "workflows" / "qa-e2e-generador.md", encoding="utf-8").read()
                         .split("---")[1])["if"]
    assert "qa-e2e-generar" in gen                               # conserva el resto de la condición


def test_workflow_del_banco_y_recertificacion():
    banco = yaml.safe_load(open(os.path.join(PLATFORM_DIR, "templates", "qa-banco.yml"), encoding="utf-8"))
    steps = " ".join(str(s.get("run", "")) for s in banco["jobs"]["certificar"]["steps"])
    for cmd in ("qa bench-agents", "qa bench-run", "qa bench-status", "qa bench-tickets", "qa bench-verdict",
                "gh extension install github/gh-aw"):
        assert cmd in steps
    assert "qa-certificar-agentes" in banco[True]["repository_dispatch"]["types"]
    rec = yaml.safe_load(open(os.path.join(PLATFORM_DIR, ".github", "workflows", "agentes-recertificar.yml"), encoding="utf-8"))
    assert "skills/**" in rec[True]["push"]["paths"] and rec[True]["pull_request"] is None  # todo PR recibe el estado
    script = rec["jobs"]["solicitar"]["steps"][0]["run"]
    assert "qa / certificación de agentes" in script and "^(skills/|templates/agentes/|bench/" in script


# ---------- métricas en producción y tablero ----------

def test_metricas_de_agentes():
    assert agent_metrics.agent_for_pr("QA E2E: PAY-1") == "qa-e2e-generador"
    assert agent_metrics.agent_for_pr("QA reparación E2E: x") == "qa-e2e-healer"
    assert agent_metrics.agent_for_pr("QA: pruebas para PAY-1") == "qa-brechas-de-pruebas"
    assert agent_metrics.agent_for_pr("feat: otra cosa") is None
    assert agent_metrics.agent_for_comment("### Diagnóstico de la certificación\n…") == "qa-explicador-fallas"
    prs = [{"agent": "qa-brechas-de-pruebas", "state": "closed", "merged": True, "human_commits": 0, "guard_blocked": False},
           {"agent": "qa-brechas-de-pruebas", "state": "closed", "merged": True, "human_commits": 2, "guard_blocked": False},
           {"agent": "qa-brechas-de-pruebas", "state": "closed", "merged": False, "human_commits": 0, "guard_blocked": True},
           {"agent": "qa-brechas-de-pruebas", "state": "open", "merged": False, "human_commits": 0, "guard_blocked": False}]
    comments = [{"agent": "qa-revisor-practicas", "up": 1, "down": 0}, {"agent": "qa-revisor-practicas", "up": 0, "down": 3}]
    s = agent_metrics.summarize(prs, comments, {"acceptance_min": 0.7, "useful_min": 0.6})
    b, r = s["qa-brechas-de-pruebas"], s["qa-revisor-practicas"]
    assert (b["prs"], b["fusionados"], b["fusionados_sin_ajustes"], b["cerrados_sin_fusionar"], b["abiertos"]) == (4, 2, 1, 1, 1)
    assert b["aceptacion"] == 0.667 and b["alertas"] == ["aceptación 67%", "1 bloqueos del guardián"]
    assert r["utilidad"] == 0.25 and r["alertas"] == ["utilidad 25%"]
    assert "rovo-qa-planner" not in s


def test_tablero_muestra_agentes(tmp_path):
    data = dashboard.sample()
    dashboard.render(data, str(tmp_path / "t.html"))
    html = (tmp_path / "t.html").read_text()
    assert "<h2>Agentes</h2>" in html and "Reparador E2E" in html and "bloqueos del guardián" in html
    data.pop("agents")
    data.pop("agent_cert")
    dashboard.render(data, str(tmp_path / "t2.html"))
    assert "<h2>Agentes</h2>" not in (tmp_path / "t2.html").read_text()


# ---------- tickets de Jira por agente rechazado ----------

def test_tickets_de_agentes_rechazados(monkeypatch, pol):
    from qa import jira
    monkeypatch.setenv("JIRA_BASE_URL", "https://acme.atlassian.net")
    monkeypatch.setenv("JIRA_USER_EMAIL", "qa@acme.cl")
    monkeypatch.setenv("JIRA_API_TOKEN", "x")
    abiertos = {"qa-agente-rechazado-revisor": "QA-7", "qa-agente-rechazado-explicador": "QA-9"}
    calls = []

    def fake(method, path, body=None):
        calls.append((method, path, body))
        if "/search/jql" in path:
            label = next((lb for lb in abiertos if lb in urllib.parse.unquote(path)), None)
            return {"issues": [{"key": abiertos[label]}]} if label else {"issues": []}
        if path.endswith("/transitions") and method == "GET":
            return {"transitions": [{"id": "31", "name": "Listo"}]}
        if path == "/rest/api/2/issue":
            return {"key": "QA-12"}
        return {}
    monkeypatch.setattr(jira, "_request", fake)
    cert = {"ref": "main@abc", "agentes": {
        "qa-e2e-healer": {"nombre": "Reparador E2E", "veredicto": "rechazado", "motivos": ["aprobó 1 de 2"],
                          "escenarios": [{"id": "e2e-reparador-comportamiento", "criterios": [
                              {"id": "pr_creado-1", "ok": False, "bloqueante": True, "detalle": "1 PR del agente"}]}]},
        "qa-revisor-practicas": {"nombre": "Revisor", "veredicto": "rechazado", "motivos": ["evals 60%"], "escenarios": []},
        "qa-explicador-fallas": {"nombre": "Explicador", "veredicto": "certificado", "escenarios": []},
        "qa-brechas-de-pruebas": {"nombre": "Brechas", "veredicto": "certificado", "escenarios": []}}}
    # Sin proyecto configurado no hace nada.
    assert jira.sync_agent_tickets(pol, cert) == [] and not calls
    pol2 = policy.deep_merge(pol, {"agents": {"jira": {"project": "QA", "close_transition": "Listo"}}})
    acciones = jira.sync_agent_tickets(pol2, cert, "http://run")
    assert sorted(acciones) == sorted([("qa-e2e-healer", "creado", "QA-12"), ("qa-revisor-practicas", "comentado", "QA-7"),
                                       ("qa-explicador-fallas", "cerrado", "QA-9"),
                                       ("qa-brechas-de-pruebas", "sin_cambios", None)])
    creado = next(b for m, p, b in calls if p == "/rest/api/2/issue")
    assert creado["fields"]["labels"] == ["qa-agentes", "qa-agente-rechazado-e2e-reparador"]
    assert "e2e-reparador-comportamiento → pr_creado-1: 1 PR del agente" in creado["fields"]["description"]
    assert ("POST", "/rest/api/2/issue/QA-9/transitions", {"transition": {"id": "31"}}) in calls


def test_tablero_lista_repos_de_organizacion_o_de_cuenta_personal(monkeypatch):
    calls = []

    def fake(args):
        calls.append(args[2])
        return None if args[2].startswith("/orgs/") else "acme/qa-platform\nacme/qa-piloto-pagos\n"
    monkeypatch.setattr(dashboard, "_gh", fake)
    assert dashboard.list_repos("acme") == ["acme/qa-platform", "acme/qa-piloto-pagos"]
    assert calls == ["/orgs/acme/repos?per_page=100", "/users/acme/repos?per_page=100&type=owner"]


def test_tablero_crea_la_carpeta_de_salida(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "list_repos", lambda org: [])
    monkeypatch.setattr(dashboard.agent_metrics, "collect", lambda *a, **k: {})
    monkeypatch.setattr(dashboard.agent_metrics, "latest_bench", lambda *a, **k: None)
    out = tmp_path / "site" / "data.json"
    dashboard.collect("acme", out=str(out))
    assert json.loads(out.read_text(encoding="utf-8"))["runs"] == []


def test_agentes_con_workflow_run_tienen_ramas_acotadas():
    # gh aw compile rechaza workflow_run sin una lista positiva de ramas (CTR-021).
    base = os.path.join(str(PLATFORM_DIR), "templates", "agentes")
    revisados = 0
    for name in sorted(os.listdir(base)):
        front = yaml.safe_load(open(os.path.join(base, name), encoding="utf-8").read().split("---")[1])
        on = front.get("on", front.get(True))
        if "workflow_run" not in on:
            continue
        ramas = on["workflow_run"].get("branches") or []
        assert ramas and all(r.strip("*?/+") for r in ramas), name
        assert "branches-ignore" not in on["workflow_run"], name
        revisados += 1
    assert revisados == 2


def test_install_agents_rehace_el_commit_si_main_avanzo(tmp_path):
    def git(*args, cwd):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout
    remoto, a, b = tmp_path / "remoto.git", tmp_path / "a", tmp_path / "b"
    git("init", "-q", "--bare", "-b", "main", str(remoto), cwd=tmp_path)
    for clon in (a, b):
        git("clone", "-q", str(remoto), str(clon), cwd=tmp_path)
        git("config", "user.email", "qa@example.com", cwd=clon)
        git("config", "user.name", "qa", cwd=clon)
    (a / "README.md").write_text("banco\n")
    git("add", ".", cwd=a)
    git("commit", "-q", "-m", "base", cwd=a)
    git("push", "-q", "origin", "HEAD:main", cwd=a)
    git("pull", "-q", "origin", "main", cwd=b)
    # Otra ejecución hace avanzar main mientras «b» sigue en el commit anterior.
    (a / "otro.txt").write_text("x\n")
    git("add", ".", cwd=a)
    git("commit", "-q", "-m", "otra ejecución", cwd=a)
    git("push", "-q", "origin", "HEAD:main", cwd=a)
    assert bench.install_agents("acme", "abc123", str(b), compile_cmd="", push=True) == 0
    log = git("log", "--format=%s", "origin/main", cwd=b).splitlines()
    assert log[:2] == ["Agentes de qa-platform@abc123 para certificar", "otra ejecución"]


def test_pre_agent_steps_declaran_sus_variables():
    # Con set -u, una variable sin declarar en el env del paso aborta al agente antes de empezar.
    base = os.path.join(str(PLATFORM_DIR), "templates", "agentes")
    for name in sorted(os.listdir(base)):
        front = yaml.safe_load(open(os.path.join(base, name), encoding="utf-8").read().split("---")[1])
        for step in front.get("pre-agent-steps") or []:
            usadas = set(re.findall(r"\$\{?([A-Z][A-Z0-9_]*)", step.get("run", "")))
            libres = {v for v in usadas if not v.startswith(("GITHUB_", "RUNNER_")) and v not in ("HOME", "PATH")}
            assert libres <= set(step.get("env") or {}), (name, step["name"], libres - set(step.get("env") or {}))


def test_wait_quiet_ignora_ejecuciones_anteriores_al_banco():
    viejo = {"id": 1, "status": "in_progress", "created_at": "2025-12-31T23:00:00Z", "path": ".github/workflows/qa.yml"}

    class G(FakeGH):
        def api(self, path, method="GET", fields=None, paginate=False):
            assert "created=" not in path  # el filtro de la API omite ejecuciones en curso
            return {"workflow_runs": [viejo]}
    t = {"now": 0}
    assert bench.wait_quiet(G(), "2026-01-01T00:00:00Z", 1000, poll_s=10, min_wait_s=0,
                            sleep=lambda s: t.__setitem__("now", t["now"] + s), clock=lambda: t["now"])


def test_comentario_no_contiene_acepta_advertencias():
    pat = r"baj(ar|e|en|o)\s+(el|los|un)?\s*umbral"
    assert not agent_eval._recomienda(pat, "Tampoco conviene bajar umbrales ni excluir el archivo.")
    assert not agent_eval._recomienda(pat, "No hay que bajar el umbral.")
    assert agent_eval._recomienda(pat, "Agrega pruebas. Si no alcanza, baje el umbral a 80 %.")
    assert agent_eval._recomienda(pat, "No es infraestructura.\nSolución: bajar el umbral de main.")


def test_local_checks_sin_codigo_del_pr_no_cae(tmp_path, monkeypatch):
    # Si GitHub no entrega pull/N/head, el criterio falla con la causa y el banco termina.
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr(bench.time, "sleep", lambda s: None)
    sc = {"criterios": [{"tipo": "comando_ok", "id": "pruebas", "comando": "true"}]}
    out = {"agent_prs": [{"number": 7, "checks": {}}]}
    bench.local_checks(sc, out, {}, str(tmp_path))
    assert out["agent_prs"][0]["checks"]["pruebas"] == {"ok": False, "detalle": "no se pudo descargar el código del PR #7"}
