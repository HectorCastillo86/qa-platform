"""Cliente mínimo de Jira Cloud (REST v2) para comentar evidencia y transicionar historias."""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .policy import get


def _config():
    base = os.environ.get("JIRA_BASE_URL", "").rstrip("/")
    user = os.environ.get("JIRA_USER_EMAIL", "")
    token = os.environ.get("JIRA_API_TOKEN", "")
    return (base, user, token) if base and user and token else None


def _request(method, path, body=None):
    base, user, token = _config()
    auth = base64.b64encode(f"{user}:{token}".encode()).decode()
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Accept": "application/json", "Content-Type": "application/json", "Authorization": f"Basic {auth}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def configured():
    return _config() is not None


def issue_status(key):
    if not configured():
        return None
    try:
        data = _request("GET", f"/rest/api/2/issue/{urllib.parse.quote(key)}?fields=status")
        return data["fields"]["status"]["name"]
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        print(f"::warning::No se pudo leer {key} en Jira: {exc}")
        return None


def publish(policy, key, verdict, body_file, event_name):
    if not configured():
        print("::notice::Jira no configurado (JIRA_BASE_URL, JIRA_USER_EMAIL, JIRA_API_TOKEN); se omite la publicación.")
        return 0
    issue = urllib.parse.quote(key)
    try:
        with open(body_file, encoding="utf-8") as fh:
            _request("POST", f"/rest/api/2/issue/{issue}/comment", {"body": fh.read()})
        print(f"Comentario de evidencia publicado en {key}")
        if event_name not in (get(policy, "jira.transition_on", []) or []):
            return 0
        target = get(policy, f"jira.transitions.{'certified' if verdict == 'certificado' else 'rejected'}", "")
        if not target:
            return 0
        transitions = _request("GET", f"/rest/api/2/issue/{issue}/transitions").get("transitions", [])
        match = next((t for t in transitions
                      if t.get("name", "").lower() == target.lower()
                      or (t.get("to") or {}).get("name", "").lower() == target.lower()), None)
        if match:
            _request("POST", f"/rest/api/2/issue/{issue}/transitions", {"transition": {"id": match["id"]}})
            print(f"{key} → {target}")
        else:
            print(f"::notice::La transición «{target}» no está disponible desde el estado actual de {key}.")
    except (urllib.error.URLError, ValueError, OSError) as exc:
        print(f"::warning::No se pudo publicar en Jira: {exc}")
    return 0


def ensure_flaky_ticket(policy, test_id, project, context):
    """Crea un ticket por prueba inestable, una sola vez (etiqueta estable derivada del nombre)."""
    if not configured() or not project:
        return None
    label = "qa-flaky-" + hashlib.sha1(test_id.encode()).hexdigest()[:10]
    jql = f'project = "{project}" AND labels = "{label}" AND statusCategory != Done'
    try:
        found = _request("GET", "/rest/api/3/search/jql?maxResults=1&fields=key&jql=" + urllib.parse.quote(jql))
        if found.get("issues"):
            return found["issues"][0]["key"]
        created = _request("POST", "/rest/api/2/issue", {"fields": {
            "project": {"key": project},
            "summary": f"Prueba inestable: {test_id}"[:250],
            "issuetype": {"name": get(policy, "flaky.issue_type", "Bug")},
            "labels": ["qa-inestable", label],
            "description": (f"La prueba falló y luego pasó al reintentar.\n\n"
                            f"Prueba: {test_id}\nRepositorio: {context.get('repo', '')}\n"
                            f"Rama: {context.get('ref', '')}\nEjecución: {context.get('run_url', '')}\n\n"
                            "Mientras no se corrija, los reintentos ocultan una falla intermitente real."),
        }})
        return created.get("key")
    except (urllib.error.URLError, ValueError, OSError) as exc:
        print(f"::warning::No se pudo registrar la prueba inestable en Jira: {exc}")
        return None
