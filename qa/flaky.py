"""Pruebas inestables: fallan y luego pasan al reintentar.

Los comandos por stack ejecutan las pruebas con reintentos (Surefire/Failsafe, pytest-rerunfailures,
Playwright). Así una prueba inestable no bloquea el PR, pero queda registrada y con ticket en Jira para
que alguien la arregle en vez de acostumbrarse a relanzar.
"""
import glob
import json
import os
import xml.etree.ElementTree as ET

from . import records
from .policy import get


def from_junit(path):
    out = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return out
    for case in root.iter("testcase"):
        if case.find("flakyFailure") is not None or case.find("flakyError") is not None:
            out.append(f"{case.get('classname', '')}#{case.get('name', '')}")
    return out


def from_playwright(path):
    with open(path, encoding="utf-8") as fh:
        report = json.load(fh)
    out = []

    def walk(suite, trail):
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                if test.get("status") == "flaky":
                    out.append(f"{spec.get('file', '')} › {' › '.join(trail + [spec.get('title', '')])}")
        for child in suite.get("suites", []):
            walk(child, trail + ([child.get("title")] if child.get("title") else []))

    for s in report.get("suites", []):
        walk(s, [])
    return out


def collect(policy, suite, repo="."):
    found = {}
    for pattern in get(policy, "flaky.junit_globs", []) or []:
        for path in glob.glob(os.path.join(repo, pattern), recursive=True):
            if "node_modules" not in path.split(os.sep):
                for test in from_junit(path):
                    found[test] = "junit"
    results = records.results_dir()
    for path in glob.glob(os.path.join(results, "**", "pytest-flaky-*.json"), recursive=True):
        for test in json.load(open(path, encoding="utf-8")):
            found[test] = "pytest"
    for path in glob.glob(os.path.join(results, "**", "playwright.json"), recursive=True):
        for test in from_playwright(path):
            found[test] = "playwright"
    blocking = bool(get(policy, "flaky.blocking", False))
    if found:
        records.add(suite, "Pruebas inestables (pasaron al reintentar)", "fail" if blocking else "warn", blocking,
                    f"{len(found)} prueba(s):\n" + "\n".join(sorted(found)[:30]))
    out = [{"id": t, "source": s} for t, s in sorted(found.items())]
    with open(os.path.join(records.suite_dir(suite), "flaky.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(f"{len(out)} pruebas inestables")
    return 0


def gather(results_dir):
    """Todas las pruebas inestables reportadas por las suites de una ejecución (sin duplicados)."""
    seen = {}
    for path in glob.glob(os.path.join(results_dir, "**", "flaky.json"), recursive=True):
        try:
            for item in json.load(open(path, encoding="utf-8")):
                seen[item["id"]] = item
        except (ValueError, KeyError, TypeError):
            continue
    return list(seen.values())
