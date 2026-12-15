"""Resumen en consola de la validación local (scripts/qa-local.sh): cobertura y mutación."""
import glob
import json
import os

from . import records

SUITES = ("cobertura", "mutacion")
TITLES = {"cobertura": "Cobertura", "mutacion": "Mutación"}
MARK = {"ok": "OK   ", "fail": "FALLA", "warn": "AVISO", "skip": "OMITE"}
# Reportes HTML que dejan las herramientas de cada stack, para abrir en el navegador.
HTML_REPORTS = (
    ("Cobertura Java (JaCoCo)", ["target/site/jacoco/index.html", "*/target/site/jacoco/index.html",
                                 "build/reports/jacoco/test/html/index.html"]),
    ("Cobertura JS/TS", ["coverage/lcov-report/index.html", "coverage/*/index.html", "*/coverage/*/index.html"]),
    ("Mutación Java (PIT)", ["target/pit-reports/index.html", "*/target/pit-reports/index.html",
                             "build/reports/pitest/index.html"]),
    ("Mutación JS/TS (Stryker)", ["reports/mutation/mutation.html", "*/reports/mutation/mutation.html"]),
)
COMMAND_CHECKS = ("Pruebas unitarias", "Mutantes")


def _detail(rec):
    """Lo que el desarrollador necesita leer de cada control: el valor contra la meta, o la causa."""
    text = rec.get("detail") or ""
    if rec["name"].startswith(COMMAND_CHECKS):
        if rec["status"] == "skip":
            return records.first_line(text.strip().splitlines()[-1] if text.strip() else "")
        return "" if rec["status"] == "ok" else "el comando falló: revise su salida más arriba"
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    head = lines[0]
    survivors = [line for line in lines[1:] if ":" in line and not line.startswith(("Sobrevivientes", "Detalle", "Reporte"))]
    if survivors:
        head += "\n" + "\n".join(f"        {line}" for line in survivors)
    return head


def html_reports(repo="."):
    found = []
    for label, patterns in HTML_REPORTS:
        for pattern in patterns:
            for path in sorted(glob.glob(os.path.join(repo, pattern))):
                found.append((label, os.path.relpath(path, repo)))
    return found


def report(repo="."):
    """Imprime el resultado y devuelve 1 si algún control bloqueante falló (igual que el veredicto del PR)."""
    failed = False
    print("\n=== Validación local de QA ===")
    for suite in SUITES:
        recs = records.load(suite)
        if not recs:
            continue
        print(f"\n{TITLES[suite]}")
        for rec in recs:
            blocking = " (bloqueante)" if rec.get("blocking") and rec["status"] == "fail" else ""
            detail = _detail(rec)
            print(f"  {MARK.get(rec['status'], rec['status'])} {rec['name']}{blocking}" + (f": {detail}" if detail else ""))
            failed = failed or (rec["status"] == "fail" and rec.get("blocking"))
    found = html_reports(repo)
    for label, name in (("Líneas nuevas sin cubrir", os.path.join("cobertura", "diff-cover.md")),
                        ("Mutación Python (cada mutante)", os.path.join("mutacion", "python-mutants.json"))):
        path = os.path.join(records.results_dir(), name)
        if os.path.exists(path):
            found.insert(0 if name.startswith("cobertura") else len(found), (label, os.path.relpath(path, repo)))
    if found:
        print("\nReportes para revisar el detalle")
        for label, path in found:
            print(f"  {label}: {path}")
    print("\nVeredicto local: " + ("NO pasaría el control del PR" if failed else "pasaría los controles medidos")
          + ". El pipeline del PR sigue siendo la fuente oficial.")
    summary = {s: json.load(open(os.path.join(records.results_dir(), s, "summary.json"), encoding="utf-8"))
               for s in SUITES if os.path.exists(os.path.join(records.results_dir(), s, "summary.json"))}
    with open(os.path.join(records.results_dir(), "local-summary.json"), "w", encoding="utf-8") as fh:
        json.dump({"passed": not failed, "suites": summary}, fh, ensure_ascii=False, indent=2)
    return 1 if failed else 0
