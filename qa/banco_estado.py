"""Publica el estado «qa / certificación de agentes» desde GitHub Actions de qa-platform.

El banco corre en otro repositorio. Si publicara el estado él mismo, lo haría con un token personal,
y la regla de la rama no podría exigir que el check venga de GitHub Actions. En cambio, el banco
avisa con un repository_dispatch (sha, run_id, fase) y el workflow agentes-recertificar de
qa-platform publica el estado con su GITHUB_TOKEN.

Para que ese aviso no sirva para falsificar el check, este módulo no confía en lo que diga: verifica
que la ejecución exista en el repositorio del banco y sea su workflow, y en la fase final descarga
el certificado de esa ejecución y calcula el veredicto a partir de él.
"""
import json
import os
import re
import subprocess
import tempfile

STATUS_CONTEXT = "qa / certificación de agentes"
FASES = ("pendiente", "final")
WORKFLOW_BANCO = "qa-banco.yml"
ARTEFACTO = "certificacion-agentes"


def _gh(args, token, check=True):
    env = dict(os.environ, GH_TOKEN=token) if token else dict(os.environ)
    proc = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=300)
    if check and proc.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])}…: {proc.stderr.strip()[:300]}")
    return proc.stdout if proc.returncode == 0 else None


class Cliente:
    """Llamadas a GitHub: las del banco con su token, las de qa-platform con el de Actions (inyectable)."""

    def __init__(self, token_banco="", token_actions=""):
        self.token_banco = token_banco
        self.token_actions = token_actions

    def run(self, banco, run_id):
        out = _gh(["api", f"repos/{banco}/actions/runs/{run_id}"], self.token_banco, check=False)
        return json.loads(out) if out else None

    def descargar_certificado(self, banco, run_id):
        dest = tempfile.mkdtemp(prefix="banco-cert-")
        _gh(["run", "download", str(run_id), "-R", banco, "-n", ARTEFACTO, "-D", dest], self.token_banco, check=False)
        path = os.path.join(dest, "certificacion-agentes.json")
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def publicar(self, repo, sha, state, description, url):
        _gh(["api", "-X", "POST", f"repos/{repo}/statuses/{sha}", "-f", f"state={state}",
             "-f", f"context={STATUS_CONTEXT}", "-f", f"description={description[:140]}",
             "-f", f"target_url={url}"], self.token_actions)


def validar(sha, run_id, fase):
    errores = []
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        errores.append("sha inválido")
    if not re.fullmatch(r"[0-9]{1,20}", str(run_id or "")):
        errores.append("run_id inválido")
    if fase not in FASES:
        errores.append(f"fase inválida (use {' o '.join(FASES)})")
    return errores


def veredicto(cert, sha, run_id):
    """(estado, descripción) a partir del certificado de la ejecución."""
    if not cert:
        return "error", "El banco no terminó"
    ref = str(cert.get("ref", ""))
    corto = ref.rsplit("@", 1)[-1] if "@" in ref else ""
    if not corto or not sha.startswith(corto):
        return "error", f"El certificado es de otro commit ({corto or 'sin commit'})"
    if f"/runs/{run_id}" not in str(cert.get("ejecucion", "")):
        return "error", "El certificado es de otra ejecución del banco"
    agentes = (cert.get("agentes") or {}).values()
    ok = cert.get("veredicto") == "certificado"
    desc = f"{sum(1 for a in agentes if a.get('veredicto') == 'certificado')}/{len(cert.get('agentes') or {})} agentes certificados"
    return ("success" if ok else "failure"), desc


def publicar(cliente, repo, banco, sha, run_id, fase):
    """Verifica la ejecución del banco y publica el estado del commit. Devuelve 0 si publicó."""
    errores = validar(sha, run_id, fase)
    if errores or not banco:
        print("Aviso rechazado: " + ", ".join(errores or ["vars.QA_BANCO_REPO no configurada"]))
        return 1
    run = cliente.run(banco, run_id)
    if not run or not str(run.get("path", "")).endswith(WORKFLOW_BANCO):
        print(f"Aviso rechazado: la ejecución {run_id} no es del workflow {WORKFLOW_BANCO} de {banco}.")
        return 1
    url = run.get("html_url") or f"https://github.com/{banco}/actions/runs/{run_id}"
    if fase == "pendiente":
        cliente.publicar(repo, sha, "pending", "Banco en ejecución", url)
        print(f"Estado pendiente publicado en {sha[:7]}.")
        return 0
    state, desc = veredicto(cliente.descargar_certificado(banco, run_id), sha, run_id)
    cliente.publicar(repo, sha, state, desc, url)
    print(f"Estado {state} publicado en {sha[:7]}: {desc}")
    return 0
