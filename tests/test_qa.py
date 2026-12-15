import json
import sys
import os
import subprocess
import xml.etree.ElementTree as ET

import pytest

from qa import certify, coverage, detect, plan, policy, records


@pytest.fixture
def pol():
    return policy.load(".")


@pytest.fixture(autouse=True)
def results(tmp_path, monkeypatch):
    monkeypatch.setenv("QA_RESULTS_DIR", str(tmp_path / "res"))
    for var in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "GITHUB_EVENT_PATH", "QA_BASE_REF", "QA_HEAD_REF"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path / "res"


# ---------- política ----------

def test_regla_por_rama(pol):
    assert policy.branch_rule(pol, "main")["global"] == 85
    assert policy.branch_rule(pol, "release/2.4")["pattern"] == "release/*"
    assert policy.branch_rule(pol, "bugfix/x")["pattern"] == "(por defecto)"


def test_regla_mas_estricta_entre_origen_y_destino(pol):
    rule = policy.resolve(pol, "feature/PAY-1-x", "develop")
    assert rule["global_min"] == 75 and rule["new_code_min"] == 80 and rule["mode"] == "block"


def _repo_policy(tmp_path, text):
    (tmp_path / ".qa").mkdir(exist_ok=True)
    (tmp_path / ".qa" / "policy.yml").write_text(text)
    return policy.load(str(tmp_path))


def test_un_repo_no_puede_bajar_los_minimos(tmp_path):
    pol = _repo_policy(tmp_path, """
coverage:
  resolve: head
  branches:
    main: { global: 60, new_code: 50, mode: report }
    "feature/*": { new_code: 40, mode: report }
  by_stack: { java: { branches: { main: { new_code: 30 } } } }
  exceptions: { label: cualquiera }
mutation:
  min_score: 20
  blocking: false
  by_stack: { java: { min_score: 10 } }
suites:
  servicios: { enabled: false, paths: ["x/**"] }
  mutacion: { min_risk: alto }
guard: { skip_pattern: nada }
fiscalizacion: { pisos: false }
""")
    rule = policy.resolve(pol, "feature/PAY-1", "main", "java")
    assert (rule["global_min"], rule["new_code_min"], rule["mode"]) == (85, 90, "block")
    rule = policy.resolve(pol, "feature/PAY-1")
    assert (rule["new_code_min"], rule["mode"]) == (80, "block-new-code")
    assert pol["mutation"]["min_score"] == 60 and pol["mutation"]["by_stack"]["java"]["min_score"] == 60
    assert pol["suites"]["servicios"]["enabled"] and "src/**" in pol["suites"]["servicios"]["paths"]
    assert "x/**" in pol["suites"]["servicios"]["paths"] and pol["suites"]["mutacion"]["min_risk"] == "medio"
    assert pol["coverage"]["exceptions"]["label"] == "qa-excepcion-cobertura"
    assert pol["guard"]["skip_pattern"].startswith("@Disabled")
    assert pol["fiscalizacion"]["pisos"] is True                       # el repo no puede apagar los mínimos
    found = "\n".join(policy.floor_findings(pol))
    for part in ("coverage.resolve", "coverage.branches.main.new_code", "coverage.branches.main.mode",
                 "coverage.branches.main.global", "coverage.branches.feature/*.new_code",
                 "coverage.by_stack.java.branches.main.new_code", "mutation.min_score",
                 "mutation.by_stack.java.min_score", "suites.servicios.enabled", "suites.mutacion.min_risk",
                 "coverage.exceptions", "guard"):
        assert part in found, part


def test_un_repo_puede_exigir_mas_y_la_mutacion_bloqueante_no_se_apaga(tmp_path):
    pol = _repo_policy(tmp_path, """
coverage:
  branches: { main: { global: 90, new_code: 95 } }
  exclude: ["**/config/**"]
mutation: { min_score: 75 }
""")
    rule = policy.resolve(pol, "main")
    assert (rule["global_min"], rule["new_code_min"]) == (90, 95)
    assert pol["mutation"]["min_score"] == 75
    assert policy.floor_findings(pol) == ["coverage.exclude: el repo excluye además **/config/** "
                                          "(se respeta; queda registrado)"]
    platform = policy.load(str(tmp_path / "vacio"))
    platform["mutation"]["blocking"] = True
    ajustada = policy.apply_floors(policy.deep_merge(platform, {"mutation": {"blocking": False}}),
                                   platform, {"mutation": {"blocking": False}})
    assert ajustada["mutation"]["blocking"] is True


def test_plan_muestra_los_minimos_aplicados(tmp_path, monkeypatch):
    pol = _repo_policy(tmp_path, "mutation: { min_score: 10 }\n")
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    plan.run(pol, str(tmp_path))
    recs = {r["name"]: r for r in records.load("plan")}
    assert recs["Mínimos de la plataforma"]["status"] == "warn" and "mutation.min_score" in recs["Mínimos de la plataforma"]["detail"]
    assert recs["Clave Jira"]["status"] == "skip"                       # auditoría programada: sin PR


def _con_excepcion(tmp_path, entrada):
    import yaml as _y
    base = _y.safe_load(open(policy.DEFAULTS, encoding="utf-8"))
    base["fiscalizacion"]["excepciones_repo"] = [entrada]
    path = tmp_path / "defaults.yml"
    path.write_text(_y.safe_dump(base, allow_unicode=True))
    return str(path)


EXC = {"repo": "acme/legado", "jira": "QA-45", "vence": "2027-03-31",
       "coverage": {"branches": {"main": {"global": 60, "new_code": 70}}}, "mutation": {"min_score": 40}}


def test_excepcion_de_repositorio_aprobada_en_jira_baja_los_minimos(tmp_path):
    import datetime
    defaults = _con_excepcion(tmp_path, EXC)
    hoy = datetime.date(2027, 1, 10)
    pol = policy.load(str(tmp_path), defaults, "acme/legado", hoy, "Aprobada")
    rule = policy.resolve(pol, "main")
    assert (rule["global_min"], rule["new_code_min"]) == (60, 70) and pol["mutation"]["min_score"] == 40
    nota = policy.repo_exception_note(pol)
    assert nota["aplicada"] and "QA-45 aprobado" in nota["motivo"]
    # El repo no puede bajar más allá de lo que aprobó la excepción.
    (tmp_path / ".qa").mkdir()
    (tmp_path / ".qa" / "policy.yml").write_text("coverage: { branches: { main: { global: 30 } } }\n")
    pol = policy.load(str(tmp_path), defaults, "acme/legado", hoy, "Aprobada")
    assert policy.resolve(pol, "main")["global_min"] == 60
    # Otro repositorio no la recibe.
    otro = policy.load(str(tmp_path / "x"), defaults, "acme/otro", hoy, "Aprobada")
    assert policy.resolve(otro, "main")["global_min"] == 85 and policy.repo_exception_note(otro) is None


@pytest.mark.parametrize("hoy,estado,motivo", [
    ((2027, 4, 1), "Aprobada", "vencida el 2027-03-31"),
    ((2027, 1, 10), "En revisión", "no aprobado"),
    ((2027, 1, 10), None, "no se pudo verificar QA-45"),
])
def test_excepcion_vencida_sin_aprobar_o_sin_jira_no_se_aplica(tmp_path, hoy, estado, motivo):
    import datetime
    defaults = _con_excepcion(tmp_path, EXC)
    pol = policy.load(str(tmp_path / "x"), defaults, "acme/legado", datetime.date(*hoy), estado)
    assert policy.resolve(pol, "main")["global_min"] == 85 and pol["mutation"]["min_score"] == 60
    nota = policy.repo_exception_note(pol)
    assert not nota["aplicada"] and motivo in nota["motivo"]


def test_excepcion_por_pr_sin_jira_no_se_aplica(monkeypatch, pol):
    from qa import jira
    monkeypatch.setattr(jira, "issue_status", lambda key: None)
    event = {"pull_request": {"labels": [{"name": "qa-excepcion-cobertura"}], "body": "Excepción-QA: QA-7"}}
    ok, nota = coverage.check_exception(pol, event)
    assert not ok and "no se pudo verificar" in nota
    monkeypatch.setattr(jira, "issue_status", lambda key: "Aprobada")
    assert coverage.check_exception(pol, event)[0]


def test_hotfix_no_puede_bajar(pol):
    rule = policy.resolve(pol, "hotfix/PAY-9", "main")
    assert rule["no_decrease"] and rule["global_min"] == 85
    res = policy.evaluate(policy.resolve(pol, "hotfix/PAY-9"), 70.0, 95.0, baseline_pct=72.0)
    assert not res["passed"]
    res = policy.evaluate(policy.resolve(pol, "hotfix/PAY-9"), 72.05, 95.0, baseline_pct=72.1, tolerance=0.1)
    assert res["passed"]


def test_feature_bloquea_solo_codigo_nuevo(pol):
    rule = policy.resolve(pol, "feature/PAY-1")
    assert policy.evaluate(rule, 40.0, 85.0)["passed"]
    assert not policy.evaluate(rule, 99.0, 60.0)["passed"]


def test_excepcion_aprueba_con_advertencia(pol):
    res = policy.evaluate(policy.resolve(pol, "main"), 70.0, 70.0, exception=True)
    assert res["passed"] and res["exception_applied"]


def test_override_local(tmp_path):
    (tmp_path / ".qa").mkdir()
    (tmp_path / ".qa" / "policy.yml").write_text("coverage:\n  branches:\n    main: {global: 60, new_code: 70, mode: block}\n")
    merged = policy.load(str(tmp_path))
    assert merged["coverage"]["branches"]["main"]["global"] == 60
    assert merged["coverage"]["branches"]["develop"]["global"] == 75


# ---------- detección y plan ----------

def test_detecta_monorepo(tmp_path, pol):
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "pom.xml").write_text("<project/>")
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text("{}")
    (tmp_path / "web" / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "web" / "node_modules" / "x" / "package.json").write_text("{}")
    found = detect.detect_stacks(str(tmp_path), pol)
    assert found == [{"stack": "java", "dir": "."}, {"stack": "node", "dir": "web"}]


def test_suites_por_archivos(pol):
    pol = policy.deep_merge(pol, {"database": {"engine": "postgres"}})
    assert plan.select_suites(pol, ["db/migrations/V2__x.sql"]) == ["bd", "seguridad", "practicas"]
    assert "front" in plan.select_suites(pol, ["web/src/App.tsx"])
    assert "api" not in plan.select_suites(pol, ["src/main/App.java"])  # requiere app.openapi


def test_clave_jira(pol):
    assert plan.find_jira_key(pol, ["feature/PAY-142-pago-cuotas"]) == "PAY-142"
    assert plan.find_jira_key(pol, ["sin-clave", "Arregla login (WEB-7)"]) == "WEB-7"
    assert plan.find_jira_key(pol, ["feature/pay-142"]) == ""


# ---------- formatos de cobertura ----------

def test_lcov_y_cobertura_consolidada(tmp_path):
    repo = tmp_path
    (repo / "web" / "src").mkdir(parents=True)
    (repo / "web" / "src" / "a.ts").write_text("x")
    lcov = repo / "web" / "lcov.info"
    lcov.write_text("TN:\nSF:src/a.ts\nDA:1,1\nDA:2,0\nDA:3,4\nend_of_record\n")
    fmt, data = coverage.parse(str(lcov), str(repo), str(repo / "web"))
    assert fmt == "lcov" and data == {"web/src/a.ts": {1: 1, 2: 0, 3: 4}}
    out = repo / "c.xml"
    covered, total = coverage.write_cobertura(data, str(out), str(repo))
    assert (covered, total) == (2, 3)
    fmt2, again = coverage.parse(str(out), str(repo), str(repo))
    assert fmt2 == "cobertura" and again == data


def test_go_cover(tmp_path):
    (tmp_path / "go.mod").write_text("module github.com/acme/pagos\n\ngo 1.22\n")
    prof = tmp_path / "coverage.out"
    prof.write_text("mode: count\ngithub.com/acme/pagos/svc/pago.go:10.2,12.3 2 1\n"
                    "github.com/acme/pagos/svc/pago.go:14.2,15.10 1 0\n")
    fmt, data = coverage.parse(str(prof), str(tmp_path), str(tmp_path))
    assert fmt == "gocover"
    assert data["svc/pago.go"] == {10: 1, 11: 1, 12: 1, 14: 0, 15: 0}


def test_jacoco(tmp_path):
    src = tmp_path / "src" / "main" / "java" / "cl" / "acme"
    src.mkdir(parents=True)
    (src / "Pago.java").write_text("class Pago{}")
    rep = tmp_path / "target" / "site" / "jacoco"
    rep.mkdir(parents=True)
    (rep / "jacoco.xml").write_text(
        '<?xml version="1.0"?><!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">'
        '<report name="x"><package name="cl/acme"><sourcefile name="Pago.java">'
        '<line nr="3" mi="0" ci="4" mb="0" cb="0"/><line nr="4" mi="2" ci="0" mb="0" cb="0"/>'
        '</sourcefile></package></report>')
    fmt, data = coverage.parse(str(rep / "jacoco.xml"), str(tmp_path), str(tmp_path), ["src/main/java"])
    assert fmt == "jacoco" and data == {"src/main/java/cl/acme/Pago.java": {3: 1, 4: 0}}


def test_clover_no_soportado(tmp_path):
    f = tmp_path / "clover.xml"
    f.write_text('<?xml version="1.0"?><coverage generated="1" clover="4"><project/></coverage>')
    with pytest.raises(ValueError):
        coverage.parse(str(f), str(tmp_path), str(tmp_path))


def test_gate_extremo_a_extremo_con_diff_cover(tmp_path, monkeypatch, pol):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q", "-b", "develop")
    run("config", "user.email", "qa@example.com")
    run("config", "user.name", "qa")
    (repo / "pago.py").write_text("a = 1\nb = 2\n")
    run("add", ".")
    run("commit", "-qm", "base")
    run("checkout", "-qb", "feature/PAY-1")
    (repo / "pago.py").write_text("a = 1\nb = 2\nc = 3\nd = 4\n")
    run("commit", "-qam", "PAY-1 cambio")
    run("update-ref", "refs/remotes/origin/develop", "develop")
    data = {"pago.py": {1: 1, 2: 1, 3: 1, 4: 0}}
    monkeypatch.chdir(repo)
    coverage.write_cobertura(data, "cov.xml", ".")
    monkeypatch.setenv("QA_BASE_REF", "develop")
    monkeypatch.setenv("QA_HEAD_REF", "feature/PAY-1")
    coverage.gate(pol, "cov.xml")
    recs = {r["name"]: r for r in records.load("cobertura")}
    assert recs["Cobertura de código nuevo"]["status"] == "fail"       # 50 % < 80 %
    assert recs["Cobertura global"]["status"] == "ok"                  # 75 % >= 75 % (develop)
    assert records.finalize("cobertura") == 1


# ---------- certificación ----------

def _write(dirpath, suite, status, checks=()):
    os.makedirs(dirpath / f"qa-result-{suite}", exist_ok=True)
    with open(dirpath / f"qa-result-{suite}" / f"{suite}.json", "w") as fh:
        json.dump({"suite": suite, "status": status, "checks": list(checks)}, fh)


def test_certifica_y_rechaza(tmp_path, pol):
    for s in ("plan", "cobertura", "seguridad", "practicas", "api"):
        _write(tmp_path, s, "success")
    verdict, _rows, reasons = certify.decide(pol, certify.load_results(str(tmp_path)), ["seguridad", "practicas", "api"])
    assert verdict == "certificado" and not reasons
    _write(tmp_path, "api", "failure", [{"name": "oasdiff", "status": "fail", "blocking": True}])
    verdict, _rows, reasons = certify.decide(pol, certify.load_results(str(tmp_path)), ["api"])
    assert verdict == "rechazado" and reasons == ["api: oasdiff"]


def test_falta_resultado_rechaza(tmp_path, pol):
    _write(tmp_path, "plan", "success")
    verdict, _rows, reasons = certify.decide(pol, certify.load_results(str(tmp_path)), [])
    assert verdict == "rechazado" and any("cobertura" in r for r in reasons)


def test_markdown_tiene_marcador(tmp_path, pol):
    for s in ("plan", "cobertura", "seguridad", "practicas"):
        _write(tmp_path, s, "success")
    out = tmp_path / "out"
    certify.run(pol, str(tmp_path), "[]", False, str(out), "PAY-1")
    md = (out / "evidencia.md").read_text()
    assert md.startswith("<!-- qa-certificacion -->") and "Certificado" in md
    assert "||Suite||Estado" in (out / "jira.txt").read_text()


# ---------- tecnologías: Java, Python, Angular y extensibilidad ----------

def test_angular_reemplaza_a_node(tmp_path, pol):
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "portal").mkdir()
    (tmp_path / "portal" / "angular.json").write_text("{}")
    (tmp_path / "portal" / "package.json").write_text("{}")
    (tmp_path / "ia").mkdir()
    (tmp_path / "ia" / "pyproject.toml").write_text("[project]\nname='ia'\n")
    found = detect.detect_stacks(str(tmp_path), pol)
    assert found == [{"stack": "java", "dir": "."}, {"stack": "python", "dir": "ia"},
                     {"stack": "angular", "dir": "portal"}]


def test_umbral_por_tecnologia(pol):
    assert policy.resolve(pol, "main", stack="java")["global_min"] == 85
    angular = policy.resolve(pol, "main", stack="angular")
    assert angular["global_min"] == 80 and angular["new_code_min"] == 85 and angular["mode"] == "block"
    assert policy.resolve(pol, "feature/X-1", "develop", stack="angular")["global_min"] == 70


def test_api_con_contrato_generado(pol):
    assert "api" not in plan.select_suites(pol, ["src/main/App.java"])
    pol2 = policy.deep_merge(pol, {"app": {"openapi_url": "http://localhost:8080/v3/api-docs"}})
    assert "api" in plan.select_suites(pol2, ["src/main/App.java"])


def test_codigo_78_es_omitido():
    rec = records.run_cmd("practicas", "mypy", ["bash", "-c", "echo no configurado; exit 78"])
    assert rec["status"] == "skip" and rec["blocking"] is False
    assert records.finalize("practicas") == 0


def test_stack_personalizado_desde_politica_local(tmp_path, monkeypatch):
    (tmp_path / ".qa").mkdir()
    (tmp_path / ".qa" / "policy.yml").write_text(
        "stacks:\n  rust:\n    markers: [Cargo.toml]\n    reports: [lcov.info]\n"
        "    commands:\n      coverage: {run: 'printf \"SF:src/lib.rs\\nDA:1,1\\nDA:2,0\\nend_of_record\\n\" > lcov.info'}\n")
    (tmp_path / "Cargo.toml").write_text("[package]\nname='x'\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "lib.rs").write_text("fn a(){}\n")
    monkeypatch.chdir(tmp_path)
    pol = policy.load(".")
    stacks = detect.resolve_stacks(".", pol)
    assert stacks == [{"stack": "rust", "dir": "."}]
    from qa import extras
    extras.exec_stack(pol, stacks, "cobertura", "coverage", "Unitarias")
    coverage.collect(pol, stacks, "out/coverage.xml")
    assert json.load(open("out/stack-map.json")) == {"src/lib.rs": "rust"}


def test_gate_monorepo_evalua_cada_tecnologia(tmp_path, monkeypatch, pol):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("config", "user.email", "qa@example.com")
    run("config", "user.name", "qa")
    (repo / "api").mkdir()
    (repo / "web").mkdir()
    (repo / "api" / "Pago.java").write_text("a\n")
    (repo / "web" / "pago.ts").write_text("a\n")
    run("add", ".")
    run("commit", "-qm", "base")
    run("checkout", "-qb", "feature/PAY-2")
    (repo / "api" / "Pago.java").write_text("a\nb\nc\nd\ne\n")
    (repo / "web" / "pago.ts").write_text("a\nb\nc\nd\ne\n")
    run("commit", "-qam", "PAY-2")
    run("update-ref", "refs/remotes/origin/main", "main")
    monkeypatch.chdir(repo)
    # Java: 4/5 nuevas cubiertas (80 %) · Angular: 5/5 (100 %). Global 80 % en ambos.
    data = {"api/Pago.java": {1: 1, 2: 1, 3: 1, 4: 1, 5: 0}, "web/pago.ts": {1: 1, 2: 1, 3: 1, 4: 1, 5: 1}}
    os.makedirs("out")
    coverage.write_cobertura(data, "out/coverage.xml", ".")
    json.dump({"api/Pago.java": "java", "web/pago.ts": "angular"}, open("out/stack-map.json", "w"))
    monkeypatch.setenv("QA_BASE_REF", "main")
    monkeypatch.setenv("QA_HEAD_REF", "feature/PAY-2")
    coverage.gate(pol, "out/coverage.xml")
    recs = {r["name"]: r["status"] for r in records.load("cobertura")}
    # main exige 85 % global a Java (falla) y 80 % a Angular (pasa); código nuevo: Java 80 % < 90 %.
    assert recs["Cobertura global · java"] == "fail"
    assert recs["Cobertura de código nuevo · java"] == "fail"
    assert recs["Cobertura global · angular"] == "ok"
    assert recs["Cobertura de código nuevo · angular"] == "ok"


def test_fabrica_instala_auditoria_y_dueños_de_la_politica(tmp_path, capsys):
    from qa import factory
    factory.init(str(tmp_path), "acme", "v1")
    assert not (tmp_path / ".github" / "CODEOWNERS").exists() and "Sin --qa-owners" in capsys.readouterr().out
    audit = (tmp_path / ".github" / "workflows" / "qa-auditoria.yml").read_text()
    assert "mutacion-completa: true" in audit and "acme/qa-platform/.github/workflows/suite.yml@v1" in audit

    other = tmp_path / "otro"
    (other / ".github").mkdir(parents=True)
    (other / ".github" / "CODEOWNERS").write_text("* @acme/dev\n/.qa/ @acme/arquitectura\n")
    factory.init(str(other), "acme", "v1", qa_owners="@acme/qa")
    owners = (other / ".github" / "CODEOWNERS").read_text()
    assert "/.qa/ @acme/arquitectura" in owners and "/.qa/ @acme/qa" not in owners   # respeta la línea existente
    assert "/.github/workflows/qa.yml         @acme/qa" in owners and "* @acme/dev" in owners

    nuevo = tmp_path / "nuevo"
    nuevo.mkdir()
    factory.init(str(nuevo), "acme", "v1", qa_owners="@acme/qa")
    assert "/.qa/                             @acme/qa" in (nuevo / ".github" / "CODEOWNERS").read_text()


def test_fabrica_agrega_guia_por_tecnologia(tmp_path):
    (tmp_path / "pom.xml").write_text("<project/>")
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "angular.json").write_text("{}")
    from qa import factory
    factory.init(str(tmp_path), "acme", "v1")
    text = (tmp_path / ".qa" / "policy.yml").read_text()
    assert "#   - java en ." in text and "#   - angular en web" in text
    assert "Java (Maven / Gradle)" in text and "─── Angular" in text and "─── Python" not in text
    assert "acme/qa-platform/.github/workflows/plan.yml@v1" in (tmp_path / ".github/workflows/qa.yml").read_text()


# ---------- SQLite sin herramienta de migraciones ----------

from qa import sqlite_db

SCHEMA_OK = """
CREATE TABLE IF NOT EXISTS cliente (id INTEGER PRIMARY KEY, rut TEXT NOT NULL UNIQUE, nombre TEXT);
CREATE TABLE IF NOT EXISTS pago (id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES cliente(id),
  monto NUMERIC NOT NULL, creado TEXT);
CREATE INDEX IF NOT EXISTS idx_pago_cliente ON pago(cliente_id);
"""


def _sqlite_pol(pol, **extra):
    return policy.deep_merge(pol, {"database": {"engine": "sqlite", **extra}})


def _recs(suite="bd"):
    return {r["name"]: r for r in records.load(suite)}


def test_sqlite_scripts_idempotentes(tmp_path, pol):
    (tmp_path / "schema.sql").write_text(SCHEMA_OK)
    (tmp_path / "data.sql").write_text("INSERT OR IGNORE INTO cliente (id, rut, nombre) VALUES (1, '1-9', 'Ana');")
    assert sqlite_db.build(_sqlite_pol(pol), str(tmp_path / "schema.sql"), str(tmp_path / "data.sql"), str(tmp_path / "a.db"))
    recs = _recs()
    assert recs["schema.sql soporta reinicios (idempotente)"]["status"] == "ok"
    assert recs["data.sql soporta reinicios (idempotente)"]["status"] == "ok"


def test_sqlite_scripts_no_idempotentes_bloquean(tmp_path, pol):
    (tmp_path / "schema.sql").write_text("CREATE TABLE cliente (id INTEGER PRIMARY KEY);")
    (tmp_path / "data.sql").write_text("INSERT INTO cliente (id) VALUES (1);")
    sqlite_db.build(_sqlite_pol(pol), str(tmp_path / "schema.sql"), str(tmp_path / "data.sql"), str(tmp_path / "a.db"))
    recs = _recs()
    assert recs["Esquema aplica sobre base vacía"]["status"] == "ok"
    assert recs["schema.sql soporta reinicios (idempotente)"]["status"] == "fail"
    assert "already exists" in recs["schema.sql soporta reinicios (idempotente)"]["detail"]
    assert records.finalize("bd") == 1


def test_sqlite_diff_clasifica_cambios(tmp_path):
    import sqlite3
    base, head = tmp_path / "b.db", tmp_path / "h.db"
    sqlite3.connect(base).executescript(SCHEMA_OK + "CREATE TABLE auditoria (id INTEGER PRIMARY KEY);")
    sqlite3.connect(head).executescript(
        SCHEMA_OK.replace("nombre TEXT", "nombre TEXT, email TEXT, segmento TEXT NOT NULL")
                 .replace("monto NUMERIC", "monto TEXT")
        + "CREATE TABLE cuota (id INTEGER PRIMARY KEY);")
    changes = sqlite_db.diff(sqlite_db.snapshot(str(base)), sqlite_db.snapshot(str(head)))
    kinds = {c["text"].split(":")[0]: c["kind"] for c in changes}
    assert kinds["Tabla eliminada"] == "destructivo"
    assert kinds["cliente.segmento"] == "destructivo"        # NOT NULL sin DEFAULT
    assert kinds["cliente.email"] == "manual"
    assert kinds["pago.monto"] == "destructivo"              # cambio de tipo
    assert kinds["Tabla nueva"] == "manual"


def test_sqlite_inspeccion_completa(tmp_path, monkeypatch, pol):
    import sqlite3
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "app.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA_OK + "CREATE TABLE IF NOT EXISTS movimiento (id INTEGER PRIMARY KEY, glosa TEXT);")
    con.executescript("INSERT INTO cliente VALUES (1,'1-9','Ana'); INSERT INTO pago VALUES (1, 99, -5, NULL);")
    con.commit()
    con.close()
    (tmp_path / "reglas.sql").write_text("-- montos positivos\nSELECT id FROM pago WHERE monto <= 0;")
    (tmp_path / "consultas.sql").write_text(
        "SELECT * FROM pago WHERE cliente_id = 1;\nSELECT * FROM movimiento WHERE glosa = 'x';")
    (tmp_path / "src/main/resources").mkdir(parents=True)
    (tmp_path / "src/main/resources/application.properties").write_text(
        "spring.datasource.url=jdbc:sqlite:/data/app.db\nspring.jpa.hibernate.ddl-auto=update\n")
    p = _sqlite_pol(pol, checks_file="reglas.sql", explain_file="consultas.sql")
    sqlite_db.inspect(p, str(db), str(tmp_path / "out/schema.json"))
    recs = _recs()
    assert recs["Integridad del archivo (integrity_check)"]["status"] == "ok"
    assert recs["Claves foráneas consistentes (foreign_key_check)"]["status"] == "fail"   # pago.cliente_id=99
    assert recs["Reglas de datos"]["status"] == "fail"
    plans = recs["Planes de consulta críticos"]
    assert plans["status"] == "fail" and "movimiento" in plans["detail"] and "pago" not in plans["detail"]
    assert recs["SQLite aplica claves foráneas"]["status"] == "warn"
    assert "update" in recs["Hibernate ddl-auto"]["detail"]
    assert recs["Transacciones que leen y luego escriben"]["status"] == "warn"
    assert recs["Esquema frente a la rama destino"]["status"] == "skip"
    assert set(json.load(open(tmp_path / "out/schema.json"))) == {"cliente", "pago", "movimiento"}


# ---------- v2: mutación, riesgo, guardián, inestables, datos sintéticos, tablero ----------

from qa import dashboard, flaky, gitdiff, mutation, risk, seed


def _git_repo(tmp_path, files_base, files_head, branch="feature/PAY-9", base="main", msg="PAY-9 cambio"):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q", "-b", base)
    run("config", "user.email", "qa@example.com")
    run("config", "user.name", "qa")
    for path, text in files_base.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    run("add", ".")
    run("commit", "-qm", "base")
    run("checkout", "-qb", branch)
    for path, text in files_head.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    run("add", ".")
    run("commit", "-qm", msg)
    run("update-ref", f"refs/remotes/origin/{base}", base)
    return repo


def test_gitdiff_lineas_agregadas():
    diff = gitdiff.parse("diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -2,0 +3,2 @@\n+a = 1\n+b = 2\n"
                         "@@ -10 +12 @@\n-assert x\n+print(x)\n")
    assert diff["x.py"]["added"] == {3, 4, 12} and diff["x.py"]["removed"] == ["assert x"]


def test_riesgo_alto_en_ruta_critica_sin_pruebas(tmp_path, monkeypatch, pol):
    repo = _git_repo(tmp_path, {"src/pagos/cobro.py": "a = 1\n"},
                     {"src/pagos/cobro.py": "".join(f"x{i} = {i}\n" for i in range(300)),
                      "src/pagos/schema.sql": "CREATE TABLE t (id INT);\n"})
    monkeypatch.chdir(repo)
    p = policy.deep_merge(pol, {"risk": {"critical_paths": ["src/pagos/**"]}})
    result = risk.assess(p, gitdiff.changes("origin/main"))
    assert result["level"] == "alto" and any("Rutas críticas" in f for f in result["factors"])
    assert "mutacion" not in plan.select_suites(p, ["src/a.py"], "bajo")
    assert "mutacion" in plan.select_suites(p, ["src/a.py"], "alto")


def test_riesgo_bajo_con_pruebas(tmp_path, monkeypatch, pol):
    repo = _git_repo(tmp_path, {"src/util.py": "a = 1\n", "tests/test_util.py": "def test_a(): pass\n"},
                     {"src/util.py": "a = 2\n", "tests/test_util.py": "def test_a(): assert True\n"})
    monkeypatch.chdir(repo)
    assert risk.assess(pol, gitdiff.changes("origin/main"))["level"] == "bajo"


def test_guardian_bloquea_pr_de_agente(tmp_path, monkeypatch, pol):
    test_base = "def test_pago():\n    assert cobro(10) == 10\n    assert cobro(0) == 0\n"
    test_head = "import pytest\n\n@pytest.mark.skip\ndef test_pago():\n    cobro(10)\n"
    repo = _git_repo(tmp_path, {"tests/test_pago.py": test_base}, {"tests/test_pago.py": test_head},
                     branch="qa/repara-e2e")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("QA_BASE_REF", "main")
    monkeypatch.setenv("QA_HEAD_REF", "qa/repara-e2e")
    risk.guard(pol)
    recs = _recs("practicas")
    assert recs["Aserciones eliminadas en pruebas"]["status"] == "fail"
    assert recs["Pruebas desactivadas"]["status"] == "fail"
    assert records.finalize("practicas") == 1


def test_guardian_solo_advierte_en_pr_humano(tmp_path, monkeypatch, pol):
    repo = _git_repo(tmp_path, {"tests/test_a.py": "def test_a():\n    assert 1\n"},
                     {"tests/test_a.py": "def test_a():\n    pass\n"})
    monkeypatch.chdir(repo)
    monkeypatch.setenv("QA_BASE_REF", "main")
    monkeypatch.setenv("QA_HEAD_REF", "feature/PAY-9")
    risk.guard(pol)
    assert _recs("practicas")["Aserciones eliminadas en pruebas"]["status"] == "warn"
    assert records.finalize("practicas") == 0


CALC = "def precio_final(monto, cuotas):\n    if cuotas > 1:\n        return monto * 1.05\n    return monto\n"


def test_mutacion_python_detecta_pruebas_debiles(tmp_path, monkeypatch, pol):
    repo = _git_repo(tmp_path, {"calc.py": "def precio_final(monto, cuotas):\n    return monto\n",
                                "test_calc.py": "from calc import precio_final\n"},
                     {"calc.py": CALC,
                      "test_calc.py": "from calc import precio_final\n\ndef test_algo():\n    precio_final(100, 3)\n"})
    monkeypatch.chdir(repo)
    monkeypatch.setenv("QA_BASE_REF", "main")
    monkeypatch.setenv("QA_MUTATION_TEST_CMD", f"{sys.executable} -m pytest -x -q -p no:cacheprovider")
    monkeypatch.setenv("QA_MUTATION_COMPILE_CMD", f"{sys.executable} -m py_compile")
    assert mutation.python_command(pol, ".") == 0
    assert (repo / "calc.py").read_text() == CALC                      # el archivo queda intacto
    mutation.gate(pol, [{"stack": "python", "dir": "."}], str(repo))
    weak = _recs("mutacion")["Puntaje de mutación · python"]
    assert weak["status"] == "warn" and weak["detail"].startswith("0.0 %")
    assert "python-mutants.json" in weak["detail"]                     # dónde ver cada mutante

    (repo / "test_calc.py").write_text("from calc import precio_final\n\ndef test_cuotas():\n"
                                       "    assert precio_final(100, 3) == 105\n    assert precio_final(100, 1) == 100\n"
                                       "    assert precio_final(100, 2) == 105\n")
    subprocess.run(["git", "commit", "-qam", "PAY-9 pruebas"], cwd=repo, check=True, capture_output=True)
    os.remove(os.path.join(records.results_dir(), "mutacion.jsonl"))
    mutation.python_command(pol, ".")
    mutation.gate(pol, [{"stack": "python", "dir": "."}], str(repo))
    strong = _recs("mutacion")["Puntaje de mutación · python"]
    assert strong["status"] == "ok"


def test_auditoria_de_mutacion_muta_todo_el_codigo_y_solo_informa(tmp_path, monkeypatch, pol):
    # Código heredado que ningún PR toca: la auditoría lo muta igual.
    repo = _git_repo(tmp_path, {"calc.py": CALC, "test_calc.py": "from calc import precio_final\n\n"
                                "def test_algo():\n    precio_final(100, 3)\n"}, {"README.md": "x\n"})
    monkeypatch.chdir(repo)
    monkeypatch.setenv("QA_MUTACION_COMPLETA", "1")
    monkeypatch.setenv("QA_MUTATION_TEST_CMD", f"{sys.executable} -m pytest -x -q -p no:cacheprovider")
    monkeypatch.setenv("QA_MUTATION_COMPILE_CMD", f"{sys.executable} -m py_compile")
    pol = policy.deep_merge(pol, {"mutation": {"blocking": True}})
    assert mutation.python_command(pol, ".") == 0
    mutants = json.load(open(os.path.join(records.suite_dir("mutacion"), "python-mutants.json")))
    assert mutants and {m["file"] for m in mutants} == {"calc.py"}      # las pruebas no se mutan
    mutation.gate(pol, [{"stack": "python", "dir": "."}], str(repo))
    rec = _recs("mutacion")["Auditoría de mutación · python"]
    assert rec["status"] == "warn" and not rec["blocking"] and "en todo el código" in rec["detail"]
    assert records.finalize("mutacion") == 0


def test_reportes_pit_y_stryker(tmp_path):
    (tmp_path / "src/main/java/cl/acme").mkdir(parents=True)
    (tmp_path / "src/main/java/cl/acme/Pago.java").write_text("class Pago{}")
    (tmp_path / "target/pit-reports").mkdir(parents=True)
    (tmp_path / "target/pit-reports/mutations.xml").write_text(
        "<mutations><mutation detected='true' status='KILLED'><sourceFile>Pago.java</sourceFile>"
        "<mutatedClass>cl.acme.Pago</mutatedClass><lineNumber>7</lineNumber><mutator>x.MathMutator</mutator></mutation>"
        "<mutation detected='false' status='SURVIVED'><sourceFile>Pago.java</sourceFile>"
        "<mutatedClass>cl.acme.Pago$Inner</mutatedClass><lineNumber>9</lineNumber><mutator>y</mutator></mutation>"
        "</mutations>")
    muts = mutation.parse_pit(str(tmp_path / "target/pit-reports/mutations.xml"), str(tmp_path), ["src/main/java"])
    assert [(m["file"], m["line"], m["status"]) for m in muts] == [
        ("src/main/java/cl/acme/Pago.java", 7, "KILLED"), ("src/main/java/cl/acme/Pago.java", 9, "SURVIVED")]
    assert mutation.score(muts) == (50.0, 1, 1)
    rep = tmp_path / "web/reports/mutation"
    rep.mkdir(parents=True)
    (rep / "mutation.json").write_text(json.dumps({"files": {"src/app/pago.ts": {"mutants": [
        {"status": "Killed", "location": {"start": {"line": 3}}, "mutatorName": "ConditionalExpression"},
        {"status": "NoCoverage", "location": {"start": {"line": 4}}, "mutatorName": "StringLiteral"}]}}}))
    muts = mutation.parse_stryker(str(rep / "mutation.json"), str(tmp_path), str(tmp_path / "web"))
    assert muts[0]["file"] == "web/src/app/pago.ts" and mutation.score(muts)[0] == 50.0


def test_puntaje_java_indica_el_reporte_html(tmp_path, monkeypatch, pol):
    # Con sobrevivientes, el control dice dónde ver el reporte HTML de PIT línea por línea.
    (tmp_path / "src/main/java/cl/acme").mkdir(parents=True)
    (tmp_path / "src/main/java/cl/acme/Pago.java").write_text("class Pago{}")
    (tmp_path / "target/pit-reports").mkdir(parents=True)
    (tmp_path / "target/pit-reports/mutations.xml").write_text(
        "<mutations><mutation detected='true' status='KILLED'><sourceFile>Pago.java</sourceFile>"
        "<mutatedClass>cl.acme.Pago</mutatedClass><lineNumber>7</lineNumber><mutator>x.MathMutator</mutator></mutation>"
        "<mutation detected='false' status='SURVIVED'><sourceFile>Pago.java</sourceFile>"
        "<mutatedClass>cl.acme.Pago</mutatedClass><lineNumber>9</lineNumber><mutator>y</mutator></mutation>"
        "</mutations>")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("QA_MUTACION_COMPLETA", "1")
    mutation.gate(pol, [{"stack": "java", "dir": "."}], str(tmp_path))
    rec = _recs("mutacion")["Auditoría de mutación · java"]
    assert rec["detail"].startswith("50.0 %")
    assert "src/main/java/cl/acme/Pago.java:9" in rec["detail"]
    assert mutation.REPORT_ARTIFACT in rec["detail"]


def test_inestables_junit_playwright_y_pytest(tmp_path, monkeypatch, pol):
    monkeypatch.chdir(tmp_path)
    rep = tmp_path / "target/surefire-reports"
    rep.mkdir(parents=True)
    (rep / "TEST-x.xml").write_text("<testsuite><testcase classname='cl.acme.PagoTest' name='timeout'>"
                                    "<flakyFailure message='x'/></testcase><testcase classname='A' name='b'/></testsuite>")
    res = records.results_dir()
    os.makedirs(os.path.join(res, "front"), exist_ok=True)
    json.dump({"suites": [{"title": "checkout", "specs": [], "suites": [{"title": "pago", "specs": [
        {"title": "con tarjeta", "file": "e2e/checkout.spec.ts", "tests": [{"status": "flaky"}]}]}]}]},
        open(os.path.join(res, "front", "playwright.json"), "w"))
    # plugin de pytest: una prueba falla una vez y pasa al reintentar
    proj = tmp_path / "py"
    proj.mkdir()
    (proj / "test_x.py").write_text("import os\n\ndef test_intermitente(tmp_path_factory):\n"
                                    "    marca = os.path.join(os.environ['MARCA'])\n"
                                    "    if not os.path.exists(marca):\n        open(marca, 'w').close()\n"
                                    "        assert False\n")
    env = dict(os.environ, PYTHONPATH=os.path.join(os.path.dirname(os.path.dirname(__file__)), "plugins"),
               MARCA=str(tmp_path / "marca"))
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "--reruns", "1", "-p", "qa_flaky_pytest", "-p",
                           "no:cacheprovider", "test_x.py"], cwd=proj, env=env, capture_output=True, text=True)
    if "unrecognized arguments: --reruns" in proc.stderr:
        pytest.skip("pytest-rerunfailures no instalado")
    flaky.collect(pol, "cobertura", str(tmp_path))
    found = {f["id"] for f in json.load(open(os.path.join(res, "cobertura", "flaky.json")))}
    assert found == {"cl.acme.PagoTest#timeout", "e2e/checkout.spec.ts › pago › con tarjeta",
                     "test_x.py::test_intermitente"}
    assert _recs("cobertura")["Pruebas inestables (pasaron al reintentar)"]["status"] == "warn"


def test_datos_sinteticos_revelan_indice_faltante(tmp_path, pol):
    import sqlite3
    db = tmp_path / "app.db"
    sqlite3.connect(db).executescript(SCHEMA_OK + "CREATE TABLE IF NOT EXISTS movimiento "
                                      "(id INTEGER PRIMARY KEY, pago_id INTEGER REFERENCES pago(id), glosa TEXT);")
    counts = seed.seed(str(db), str(tmp_path / "s.db"), 300)
    assert counts == {"cliente": 300, "pago": 300, "movimiento": 300}
    con = sqlite3.connect(tmp_path / "s.db")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    r = con.execute("SELECT rut FROM cliente LIMIT 1").fetchone()[0]
    body, dv = r.split("-")
    assert dv == seed.rut(0).split("-")[1] or len(body) >= 7


def test_tablero_con_datos_de_ejemplo(tmp_path):
    data = dashboard.sample()
    s = dashboard.render(data, str(tmp_path / "index.html"))
    page = (tmp_path / "index.html").read_text()
    assert "Datos de ejemplo" in page and "acme/pagos-api" in page
    assert 0 < s["rate"] <= 100 and s["repos"] and s["failures"]


def test_certificado_incluye_metricas(tmp_path, pol):
    for suite in ("plan", "cobertura", "seguridad", "practicas"):
        _write(tmp_path, suite, "success")
    os.makedirs(tmp_path / "qa-result-plan" / "plan")
    json.dump({"level": "alto", "score": 72, "factors": []}, open(tmp_path / "qa-result-plan/plan/risk.json", "w"))
    os.makedirs(tmp_path / "qa-result-cobertura" / "cobertura")
    json.dump([{"id": "A#b", "source": "junit"}], open(tmp_path / "qa-result-cobertura/cobertura/flaky.json", "w"))
    out = tmp_path / "out"
    certify.run(pol, str(tmp_path), "[]", False, str(out), "PAY-1")
    cert = json.load(open(out / "certificado.json"))
    assert cert["metrics"]["risk"]["level"] == "alto" and cert["metrics"]["flaky"] == ["A#b"]
    assert "**Riesgo:** alto (72/100)" in (out / "evidencia.md").read_text()


# ---------- Ajustes de la primera ejecución del piloto ----------

from qa import extras

def test_sqlite_transaction_mode_immediate_no_advierte(tmp_path, monkeypatch, pol):
    import sqlite3
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "app.db"
    sqlite3.connect(db).executescript(SCHEMA_OK)
    (tmp_path / "src/main/resources").mkdir(parents=True)
    (tmp_path / "src/main/resources/application.properties").write_text(
        "spring.datasource.url=jdbc:sqlite:/data/app.db?foreign_keys=on&busy_timeout=5000"
        "&journal_mode=WAL&transaction_mode=IMMEDIATE\n")
    sqlite_db.inspect(_sqlite_pol(pol), str(db), str(tmp_path / "out/schema.json"))
    recs = _recs()
    assert "Transacciones que leen y luego escriben" not in recs
    assert "Concurrencia de escrituras" not in recs
    assert "SQLite aplica claves foráneas" not in recs


def _sarif(tmp_path, levels):
    rules = [{"id": "r.info", "defaultConfiguration": {"level": "note"}},
             {"id": "r.warn", "defaultConfiguration": {"level": "warning"}},
             {"id": "r.err", "defaultConfiguration": {"level": "error"}}]
    results = [{"ruleId": f"r.{lv}", "locations": [{"physicalLocation": {
        "artifactLocation": {"uri": "Dockerfile"}, "region": {"startLine": 2}}}]} for lv in levels]
    path = tmp_path / "s.sarif"
    path.write_text(json.dumps({"runs": [{"tool": {"driver": {"rules": rules}}, "results": results}]}))
    return str(path)


def _semgrep_json(tmp_path, severities):
    path = tmp_path / "semgrep.json"
    path.write_text(json.dumps({"results": [
        {"check_id": f"dockerfile.regla-{i}", "path": "Dockerfile", "start": {"line": i},
         "extra": {"severity": sev}} for i, sev in enumerate(severities, 1)]}))
    return str(path)


def test_findings_gate_solo_bloquea_niveles_configurados(tmp_path, capsys):
    assert extras.findings_gate(_sarif(tmp_path, ["info", "info"]), ["error", "warning"]) == 0
    assert extras.findings_gate(_sarif(tmp_path, ["info", "warn"]), ["error", "warning"]) == 1
    out = capsys.readouterr().out
    assert "[warning] warn en Dockerfile:2" in out and "[info]" not in out
    assert extras.findings_gate(_sarif(tmp_path, ["warn"]), ["error"]) == 0
    assert extras.findings_gate(_semgrep_json(tmp_path, ["INFO", "INFO"]), ["ERROR", "WARNING"]) == 0
    assert extras.findings_gate(_semgrep_json(tmp_path, ["INFO", "ERROR"]), ["ERROR", "WARNING"]) == 1
    assert extras.findings_gate(_semgrep_json(tmp_path, []), ["ERROR"]) == 0
    assert extras.findings_gate(str(tmp_path / "no-existe.json"), ["ERROR"]) == 1


def test_run_propagate_devuelve_error_si_falla(capsys):
    from qa import cli
    assert cli.main(["run", "--suite", "api", "--name", "ok", "--", "true"]) == 0
    assert cli.main(["run", "--suite", "api", "--name", "falla", "--", "false"]) == 0
    assert cli.main(["run", "--propagate", "--suite", "api", "--name", "falla2", "--", "false"]) == 1
    assert cli.main(["run", "--propagate", "--suite", "api", "--name", "ok2", "--", "true"]) == 0


def test_cambio_de_dependencias_certifica_api_y_rendimiento(pol):
    p = policy.deep_merge(pol, {"app": {"openapi_url": "http://localhost:8080/v3/api-docs"},
                                "perf": {"script": "perf/smoke.js"}})
    for archivo in ["pom.xml", "Dockerfile", "docker-compose.yml", "web/package.json"]:
        elegidas = plan.select_suites(p, [archivo])
        assert "api" in elegidas and "rendimiento" in elegidas, archivo
    assert "api" not in plan.select_suites(p, [".github/dependabot.yml"])


# ---------- Skills de los agentes ----------

import glob
import re

import yaml

def _frontmatter(path):
    texto = open(path, encoding="utf-8").read()
    assert texto.startswith("---\n"), path
    return yaml.safe_load(texto.split("---\n")[1]), texto


def test_skills_tienen_frontmatter_valido():
    raiz = os.path.join(os.path.dirname(__file__), "..", "skills")
    nombres = sorted(os.listdir(raiz))
    assert len(nombres) >= 8
    for nombre in nombres:
        meta, texto = _frontmatter(os.path.join(raiz, nombre, "SKILL.md"))
        assert meta["name"] == nombre
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", nombre) and len(nombre) <= 64
        assert 40 <= len(meta["description"]) <= 1024
        assert len(texto.splitlines()) < 500


def test_agentes_referencian_skills_existentes():
    base = os.path.join(os.path.dirname(__file__), "..")
    usadas = set()
    for path in glob.glob(os.path.join(base, "templates", "agentes", "*.md")):
        meta, _ = _frontmatter(path)
        assert meta.get("skills"), path
        for ref in meta["skills"]:
            m = re.fullmatch(r"__ORG__/qa-platform/skills/([a-z0-9-]+)@__REF__", ref)
            assert m, ref
            assert os.path.exists(os.path.join(base, "skills", m.group(1), "SKILL.md")), ref
            usadas.add(m.group(1))
    # qa-casos-gherkin también la usa Rovo; todas las skills tienen al menos un agente
    assert usadas == set(os.listdir(os.path.join(base, "skills")))


# ---------- validación local (scripts/qa-local.sh + qa local-report) ----------
from qa import local


def test_local_report_falla_si_un_control_bloqueante_falla(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("QA_RESULTS_DIR", str(tmp_path / "res"))
    records.add("cobertura", "Pruebas unitarias · python", "ok", True, "")
    records.add("cobertura", "Cobertura de código nuevo · python", "fail", True,
                "10.00 % (meta >= 90 %; reglas: main)")
    records.add("mutacion", "Puntaje de mutación · python", "warn", False,
                "0.0 % (mínimo 60 %). 0 detectados, 2 sobrevivientes en líneas cambiadas\n"
                "Sobrevivientes (agregue o fortalezca pruebas):\npagos/rut.py:37 Gt→GtE (SURVIVED)\n"
                "pagos/rut.py:41 return→None (SURVIVED)\nDetalle de cada mutante: python-mutants.json")
    assert local.report(str(tmp_path)) == 1
    out = capsys.readouterr().out
    assert "FALLA Cobertura de código nuevo · python (bloqueante): 10.00 % (meta >= 90 %" in out
    assert "pagos/rut.py:37 Gt→GtE (SURVIVED)" in out and "Detalle de cada mutante" not in out
    assert "NO pasaría" in out
    resumen = json.load(open(tmp_path / "res" / "local-summary.json", encoding="utf-8"))
    assert resumen["passed"] is False


def test_local_report_pasa_con_avisos_y_lista_reportes_html(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("QA_RESULTS_DIR", str(tmp_path / "res"))
    records.add("cobertura", "Pruebas unitarias · java", "ok", True, "salida larga del build")
    records.add("mutacion", "Mutantes · node (web)", "skip", False,
                "npm ci\nStryker no está configurado. Ejecute «npx stryker init»")
    records.add("mutacion", "Puntaje de mutación · java", "warn", False, "50.0 % (mínimo 60 %)")
    (tmp_path / "target" / "pit-reports").mkdir(parents=True)
    (tmp_path / "target" / "pit-reports" / "index.html").write_text("<html></html>")
    assert local.report(str(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "OK    Pruebas unitarias · java\n" in out
    assert "OMITE Mutantes · node (web): Stryker no está configurado" in out
    assert "Mutación Java (PIT): target/pit-reports/index.html" in out
    assert "pasaría los controles medidos" in out


def test_qa_local_sh_rechaza_opciones_invalidas():
    script = os.path.join(os.path.dirname(__file__), "..", "scripts", "qa-local.sh")
    proc = subprocess.run(["bash", script, "--solo", "seguridad"], capture_output=True, text=True)
    assert proc.returncode == 2 and "cobertura o mutacion" in proc.stderr
