"""Plugin de pytest de la plataforma QA: registra las pruebas que pasaron después de un reintento
(pytest-rerunfailures) en $QA_RESULTS_DIR/flaky/pytest-flaky-<pid>.json. Se activa con -p qa_flaky_pytest."""
import json
import os

_RERUN = set()
_PASSED = set()


def pytest_runtest_logreport(report):
    if report.outcome == "rerun":
        _RERUN.add(report.nodeid)
    elif report.when == "call" and report.passed:
        _PASSED.add(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    flaky = sorted(_RERUN & _PASSED)
    out_dir = os.environ.get("QA_RESULTS_DIR")
    if not flaky or not out_dir:
        return
    target = os.path.join(out_dir, "flaky")
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(target, f"pytest-flaky-{os.getpid()}.json"), "w", encoding="utf-8") as fh:
        json.dump(flaky, fh)
