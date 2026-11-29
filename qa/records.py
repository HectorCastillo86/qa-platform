"""Registro de controles por suite y ejecución de comandos con captura de resultado."""
import collections
import json
import os
import subprocess
import sys
import time

SKIP_CODE = 78
ICON = {"ok": "✅", "fail": "❌", "warn": "⚠️", "skip": "⏭️"}
LABEL = {"ok": "OK", "fail": "Falla", "warn": "Advertencia", "skip": "Omitido"}


def results_dir():
    path = os.environ.get("QA_RESULTS_DIR") or "qa-results"
    os.makedirs(path, exist_ok=True)
    return path


def suite_dir(suite):
    path = os.path.join(results_dir(), suite)
    os.makedirs(path, exist_ok=True)
    return path


def add(suite, name, status, blocking=True, detail="", duration=None):
    rec = {
        "suite": suite,
        "name": name,
        "status": status,
        "blocking": bool(blocking),
        "detail": (detail or "")[-4000:],
        "duration": duration,
    }
    with open(os.path.join(results_dir(), f"{suite}.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load(suite):
    path = os.path.join(results_dir(), f"{suite}.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def from_outcome(outcome, blocking=True):
    """Traduce el outcome de un step de GitHub (success/failure/skipped/cancelled)."""
    if outcome == "success":
        return "ok"
    if outcome == "skipped":
        return "skip"
    return "fail" if blocking else "warn"


def run_cmd(suite, name, cmd, cwd=None, blocking=True):
    """Ejecuta un comando mostrando su salida y registra el resultado. Nunca corta el job."""
    print(f"::group::{name}", flush=True)
    start = time.time()
    tail = collections.deque(maxlen=60)
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", bufsize=1,
        )
        for line in proc.stdout:
            sys.stdout.write(line)
            tail.append(line)
        code = proc.wait()
    except (FileNotFoundError, NotADirectoryError) as exc:
        code = 127
        tail.append(str(exc))
    print("::endgroup::", flush=True)
    duration = round(time.time() - start, 1)
    if code == 0:
        status = "ok"
    elif code == SKIP_CODE:
        # Convención: un comando que sale con 78 declara que no aplica a este repo.
        return add(suite, name, "skip", False, "".join(tail), duration)
    else:
        status = "fail" if blocking else "warn"
        level = "error" if blocking else "warning"
        print(f"::{level} title={name}::Terminó con código {code}", flush=True)
    return add(suite, name, status, blocking, "".join(tail) if code else "", duration)


def run_url():
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""


def first_line(text, limit=160):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def markdown_table(recs):
    rows = ["| Control | Estado | Bloqueante | Detalle |", "|---|---|---|---|"]
    for r in recs:
        detail = first_line(r.get("detail")).replace("|", "\\|")
        rows.append(
            f"| {r['name']} | {ICON.get(r['status'], '')} {LABEL.get(r['status'], r['status'])} "
            f"| {'Sí' if r.get('blocking') else 'No'} | {detail} |"
        )
    return "\n".join(rows)


def finalize(suite):
    """Consolida la suite en <suite>.json, escribe el resumen del job y devuelve 1 si hay bloqueantes fallidos."""
    recs = load(suite)
    failed = [r for r in recs if r["status"] == "fail" and r["blocking"]]
    if failed:
        status = "failure"
    elif not recs or all(r["status"] == "skip" for r in recs):
        status = "skipped"
    else:
        status = "success"
    out = {
        "suite": suite,
        "status": status,
        "checks": recs,
        "run_url": run_url(),
        "sha": os.environ.get("GITHUB_SHA", ""),
    }
    with open(os.path.join(results_dir(), f"{suite}.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Suite {suite}: {status}\n\n{markdown_table(recs)}\n\n")
    return 1 if failed else 0
