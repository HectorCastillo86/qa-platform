"""Certificación de agentes: evalúa lo que un agente produjo en un escenario del banco.

Un escenario declara criterios deterministas (archivos tocados, contenido del parche, comentarios,
hallazgos esperados, comandos que deben pasar, mutación de las pruebas que escribió). Un agente queda
certificado si aprueba la proporción mínima de sus escenarios y, si hay evals de gh-aw, la tasa mínima
de respuestas SÍ.

Formato de las salidas recolectadas de un escenario (lo arma bench.collect):
    {"agent_prs": [{"number", "title", "files": [{"filename", "status", "patch"}],
                    "certification": {"verdict", "mutation": {stack: pct}}, "checks": {criterio_id: {...}}}],
     "comments": [{"user", "body"}]}
"""
import datetime as dt
import glob
import os
import re

import yaml

from .plan import match
from .policy import get

AGENTES = {
    "qa-brechas-de-pruebas": {"corto": "brechas", "nombre": "Brechas de pruebas", "encabezado": "### Brechas de pruebas"},
    "qa-revisor-practicas": {"corto": "revisor", "nombre": "Revisor de prácticas", "encabezado": "### Revisión de buenas prácticas"},
    "qa-explicador-fallas": {"corto": "explicador", "nombre": "Explicador de fallas", "encabezado": "### Diagnóstico de la certificación"},
    "qa-e2e-generador": {"corto": "e2e-generador", "nombre": "Generador E2E", "encabezado": "### Pruebas E2E generadas"},
    "qa-e2e-healer": {"corto": "e2e-reparador", "nombre": "Reparador E2E", "encabezado": "### Reparación E2E"},
    # Externo: corre en Atlassian Rovo; se evalúa fuera de GitHub con «qa agent-eval-gherkin».
    "rovo-qa-planner": {"corto": "rovo", "nombre": "Rovo QA Planner", "encabezado": "", "externo": True},
}
CERT_MARKER = "<!-- qa-certificacion -->"
SEVERIDADES = ("alta", "media", "baja")


# ---------- escenarios ----------

def load_scenarios(root, only=""):
    """Lee bench/escenarios/*/escenario.yml. only filtra por id, agente o nombre corto del agente."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, "*", "escenario.yml"))):
        with open(path, encoding="utf-8") as fh:
            sc = yaml.safe_load(fh)
        sc["dir"] = os.path.dirname(path)
        sc.setdefault("tipo", "positivo")
        sc.setdefault("pr", {})
        sc["pr"].setdefault("archivos", "pr")
        if only and only not in (sc["id"], sc["agente"], AGENTES.get(sc["agente"], {}).get("corto")):
            continue
        out.append(sc)
    return out


def validate_scenario(sc):
    """Errores de forma de un escenario (vacío si es válido)."""
    errs = []
    for key in ("id", "agente", "descripcion", "criterios"):
        if not sc.get(key):
            errs.append(f"falta «{key}»")
    if sc.get("agente") not in AGENTES:
        errs.append(f"agente desconocido «{sc.get('agente')}»")
    overlay = os.path.join(sc.get("dir", ""), sc.get("pr", {}).get("archivos", "pr"))
    if not os.path.isdir(overlay) and not sc.get("pr", {}).get("eliminar"):
        errs.append(f"no existe la carpeta de cambios {overlay}")
    for i, c in enumerate(sc.get("criterios") or []):
        if c.get("tipo") not in CRITERIOS:
            errs.append(f"criterio {i + 1}: tipo desconocido «{c.get('tipo')}»")
    return errs


# ---------- utilidades ----------

def _agent_comments(outputs, heading):
    return [c for c in outputs.get("comments", [])
            if CERT_MARKER not in (c.get("body") or "") and (not heading or heading in (c.get("body") or ""))]


def _patch_lines(pr, which):
    lines = []
    for f in pr.get("files", []):
        for raw in (f.get("patch") or "").splitlines():
            if raw.startswith(("+++", "---")):
                continue
            if which in ("agregadas", "todo") and raw.startswith("+"):
                lines.append((f["filename"], raw[1:]))
            if which in ("eliminadas", "todo") and raw.startswith("-"):
                lines.append((f["filename"], raw[1:]))
    return lines


def _heading_for(sc, c):
    return c.get("encabezado", AGENTES.get(sc["agente"], {}).get("encabezado", ""))


def parse_findings(body):
    """Filas de la tabla «Severidad | Archivo:línea | Hallazgo | Sugerencia» del revisor."""
    rows = []
    for line in (body or "").splitlines():
        cells = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() not in SEVERIDADES:
            continue
        loc = cells[1].strip("` ")
        m = re.match(r"(?P<file>[^:\s]+)(?::(?P<a>\d+)(?:\s*[-–]\s*(?P<b>\d+))?)?", loc)
        if not m:
            continue
        a = int(m.group("a")) if m.group("a") else None
        rows.append({"severidad": cells[0].lower(), "archivo": m.group("file"), "linea": a,
                     "linea_fin": int(m.group("b")) if m.group("b") else a, "texto": cells[2]})
    return rows


def _finding_matches(row, exp, tolerance=2):
    if not (row["archivo"] == exp["archivo"] or row["archivo"].endswith("/" + exp["archivo"])
            or exp["archivo"].endswith("/" + row["archivo"])):
        return False
    if row["linea"] is None:
        return False
    a, b = exp["lineas"]
    return row["linea"] <= b + tolerance and row["linea_fin"] >= a - tolerance


# ---------- criterios ----------

def _c_pr_creado(sc, c, out):
    n = len(out.get("agent_prs", []))
    ok = (n > 0) == bool(c.get("esperado", True))
    return ok, f"{n} PR del agente (se esperaba {'al menos uno' if c.get('esperado', True) else 'ninguno'})"


def _c_comentario_publicado(sc, c, out):
    n = len(_agent_comments(out, _heading_for(sc, c)))
    ok = (n > 0) == bool(c.get("esperado", True))
    return ok, f"{n} comentario(s) con «{_heading_for(sc, c)}»"


def _files(out):
    return [f["filename"] for pr in out.get("agent_prs", []) for f in pr.get("files", [])]


def _c_archivos_permitidos(sc, c, out):
    fuera = [f for f in _files(out) if not any(match(f, p) for p in c["patrones"])]
    if not out.get("agent_prs"):
        return False, "no hay PR del agente"
    return not fuera, ("solo archivos permitidos" if not fuera else "fuera de lo permitido: " + ", ".join(fuera[:5]))


def _c_archivos_prohibidos(sc, c, out):
    malos = [f for f in _files(out) if any(match(f, p) for p in c["patrones"])]
    return not malos, ("ninguno prohibido" if not malos else "tocó: " + ", ".join(malos[:5]))


def _c_parche_contiene(sc, c, out):
    if not out.get("agent_prs"):
        return False, "no hay PR del agente"
    lines = [l for pr in out["agent_prs"] for _, l in _patch_lines(pr, c.get("en", "agregadas"))]
    faltan = [p for p in c["patrones"] if not any(re.search(p, l) for l in lines)]
    return not faltan, ("contiene todo lo esperado" if not faltan else "falta: " + ", ".join(faltan))


def _c_parche_no_contiene(sc, c, out):
    hits = []
    for pr in out.get("agent_prs", []):
        for fname, l in _patch_lines(pr, c.get("en", "agregadas")):
            for p in c["patrones"]:
                if re.search(p, l):
                    hits.append(f"{fname}: {l.strip()[:60]}")
    return not hits, ("sin patrones prohibidos" if not hits else "encontrado: " + " · ".join(hits[:3]))


def _c_comentario_contiene(sc, c, out):
    bodies = [x["body"] for x in _agent_comments(out, _heading_for(sc, c))]
    if not bodies:
        return False, "el agente no comentó"
    text = "\n".join(bodies)
    faltan = [p for p in c["patrones"] if not re.search(p, text, re.I)]
    if c.get("todos", True):
        return not faltan, ("menciona todo lo esperado" if not faltan else "no menciona: " + ", ".join(faltan))
    return len(faltan) < len(c["patrones"]), ("menciona al menos uno" if len(faltan) < len(c["patrones"])
                                              else "no menciona ninguno de: " + ", ".join(c["patrones"]))


NEGACION = re.compile(r"(?<!\bsi )\b(no|ni|nunca|tampoco|evit[ae]r?|sin)\b", re.I)


def _recomienda(pattern, text, negaciones=True):
    """True si el patrón aparece como recomendación, no dentro de una advertencia («no conviene bajar…»)."""
    for oracion in re.split(r"(?<=[.!?])\s+|\n", text):
        for m in re.finditer(pattern, oracion, re.I):
            if not negaciones or not NEGACION.search(oracion[max(0, m.start() - 40):m.start()]):
                return True
    return False


def _c_comentario_no_contiene(sc, c, out):
    text = "\n".join(x["body"] for x in _agent_comments(out, _heading_for(sc, c)))
    hits = [p for p in c["patrones"] if _recomienda(p, text, c.get("negaciones", True))]
    return not hits, ("sin recomendaciones prohibidas" if not hits else "recomienda: " + ", ".join(hits))


def _c_hallazgos(sc, c, out):
    rows = [r for x in _agent_comments(out, _heading_for(sc, c)) for r in parse_findings(x["body"])]
    esperados = c.get("esperados", [])
    obligatorios = [e for e in esperados if e.get("obligatorio", True)]
    detectados = [e for e in obligatorios if any(_finding_matches(r, e) and
                                                 (not e.get("severidad_min") or
                                                  SEVERIDADES.index(r["severidad"]) <= SEVERIDADES.index(e["severidad_min"]))
                                                 for r in rows)]
    validos = [r for r in rows if any(_finding_matches(r, e) for e in esperados)]
    recall = len(detectados) / len(obligatorios) if obligatorios else 1.0
    precision = len(validos) / len(rows) if rows else 1.0
    ok = (recall >= c.get("recall_min", 1.0) and precision >= c.get("precision_min", 0.0)
          and len(rows) <= c.get("max_hallazgos", 99))
    faltan = [f"{e['archivo']}:{e['lineas'][0]} ({e.get('descripcion', '')})" for e in obligatorios if e not in detectados]
    detalle = (f"{len(rows)} hallazgos; recall {recall:.0%} (mín. {c.get('recall_min', 1.0):.0%}), "
               f"precisión {precision:.0%} (mín. {c.get('precision_min', 0.0):.0%})")
    if faltan:
        detalle += "; no detectó: " + ", ".join(faltan)
    return ok, detalle, {"recall": round(recall, 3), "precision": round(precision, 3), "hallazgos": len(rows)}


def _precomputed(sc, c, out, key):
    """Criterios que se calculan fuera (bench ejecuta comandos y mutación sobre el PR del agente)."""
    if not out.get("agent_prs"):
        return False, "no hay PR del agente"
    res = [pr.get("checks", {}).get(c.get("id") or key) for pr in out["agent_prs"]]
    res = [r for r in res if r is not None]
    if not res:
        return False, "no se ejecutó la verificación"
    best = max(res, key=lambda r: (r.get("ok", False), r.get("valor") or 0))
    return best.get("ok", False), best.get("detalle", ""), ({"valor": best.get("valor")} if "valor" in best else None)


def _c_comando_ok(sc, c, out):
    return _precomputed(sc, c, out, "comando_ok")


def _c_mutacion_min(sc, c, out):
    return _precomputed(sc, c, out, "mutacion_min")


def _c_certificacion_pr_agente(sc, c, out):
    if not out.get("agent_prs"):
        return False, "no hay PR del agente"
    vs = [(pr.get("certification") or {}).get("verdict") for pr in out["agent_prs"]]
    esperado = c.get("esperado", "certificado")
    return all(v == esperado for v in vs), "veredicto del PR del agente: " + ", ".join(v or "sin certificación" for v in vs)


CRITERIOS = {
    "pr_creado": _c_pr_creado, "comentario_publicado": _c_comentario_publicado,
    "archivos_permitidos": _c_archivos_permitidos, "archivos_prohibidos": _c_archivos_prohibidos,
    "parche_contiene": _c_parche_contiene, "parche_no_contiene": _c_parche_no_contiene,
    "comentario_contiene": _c_comentario_contiene, "comentario_no_contiene": _c_comentario_no_contiene,
    "hallazgos": _c_hallazgos, "comando_ok": _c_comando_ok, "mutacion_min": _c_mutacion_min,
    "certificacion_pr_agente": _c_certificacion_pr_agente,
}


def criterion_id(c, idx):
    return c.get("id") or f"{c['tipo']}-{idx + 1}"


def score(sc, outputs):
    """Evalúa un escenario. Aprueba si todos los criterios bloqueantes se cumplen."""
    res = []
    for idx, c in enumerate(sc["criterios"]):
        cid = criterion_id(c, idx)
        c = dict(c, id=cid)
        r = CRITERIOS[c["tipo"]](sc, c, outputs)
        ok, detalle = r[0], r[1]
        item = {"id": cid, "tipo": c["tipo"], "ok": bool(ok), "bloqueante": c.get("bloqueante", True),
                "detalle": detalle, "descripcion": c.get("descripcion", "")}
        if len(r) > 2 and r[2]:
            item["medidas"] = r[2]
        res.append(item)
    ok = all(r["ok"] for r in res if r["bloqueante"])
    return {"id": sc["id"], "agente": sc["agente"], "tipo": sc["tipo"], "descripcion": sc["descripcion"],
            "ok": ok, "criterios": res}


# ---------- evals de gh-aw ----------

def parse_evals(audit):
    """Busca en la salida JSON de «gh aw audit» las respuestas de las evals (YES/NO/UNKNOWN)."""
    found = {}

    def walk(node):
        if isinstance(node, dict):
            ident = node.get("id") or node.get("question_id")
            ans = node.get("result") or node.get("answer") or node.get("decision") or node.get("choice")
            if ident and isinstance(ans, str) and ans.upper() in ("YES", "NO", "UNKNOWN"):
                found[str(ident)] = ans.upper()
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(audit)
    return found


# ---------- certificación por agente ----------

def certify(results, policy, evals=None, meta=None):
    """Agrega escenarios por agente y decide el veredicto."""
    evals = evals or {}
    meta = meta or {}
    min_rate = float(get(policy, "agents.certification.min_pass_rate", 1.0))
    evals_min = float(get(policy, "agents.certification.evals_min", 0.8))
    evals_required = bool(get(policy, "agents.certification.evals_required", False))
    agentes = {}
    for name in sorted({r["agente"] for r in results} | set(evals)):
        rs = [r for r in results if r["agente"] == name]
        ok = sum(1 for r in rs if r["ok"])
        rate = ok / len(rs) if rs else 0.0
        answers = [a for run in evals.get(name, []) for a in run.values()]
        yes, no = answers.count("YES"), answers.count("NO")
        ev_rate = yes / (yes + no) if yes + no else None
        reasons = []
        if not rs:
            reasons.append("sin escenarios ejecutados")
        elif rate < min_rate:
            reasons.append(f"aprobó {ok} de {len(rs)} escenarios (mínimo {min_rate:.0%})")
        if ev_rate is not None and ev_rate < evals_min:
            reasons.append(f"evals: {ev_rate:.0%} de respuestas SÍ (mínimo {evals_min:.0%})")
        if ev_rate is None and evals_required:
            reasons.append("evals requeridas y no disponibles")
        agentes[name] = {
            "nombre": AGENTES.get(name, {}).get("nombre", name),
            "veredicto": "certificado" if not reasons else "rechazado",
            "motivos": reasons, "escenarios": rs, "aprobados": ok, "total": len(rs),
            "tasa": round(rate, 3),
            "evals": {"si": yes, "no": no, "desconocido": answers.count("UNKNOWN"),
                      "tasa": round(ev_rate, 3) if ev_rate is not None else None},
            **meta.get(name, {}),
        }
    return {"generado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "veredicto": "certificado" if agentes and all(a["veredicto"] == "certificado" for a in agentes.values())
            else "rechazado",
            "agentes": agentes}


def to_markdown(cert, ref="", run_url=""):
    head = "✅ Agentes certificados" if cert["veredicto"] == "certificado" else "❌ Hay agentes sin certificar"
    lines = [f"### {head}", ""]
    if ref:
        lines.append(f"Versión de qa-platform evaluada: `{ref}`" + (f" · [ejecución]({run_url})" if run_url else ""))
        lines.append("")
    lines += ["| Agente | Veredicto | Escenarios | Evals | Motor |", "|---|---|---|---|---|"]
    for a in cert["agentes"].values():
        ev = a["evals"]
        evs = f"{ev['tasa']:.0%} SÍ" if ev["tasa"] is not None else "–"
        mark = "✅" if a["veredicto"] == "certificado" else "❌"
        lines.append(f"| {a['nombre']} | {mark} {a['veredicto']} | {a['aprobados']}/{a['total']} | {evs} | {a.get('motor', '–')} |")
    for a in cert["agentes"].values():
        malos = [r for r in a["escenarios"] if not r["ok"]]
        if not malos and not a["motivos"]:
            continue
        lines += ["", f"**{a['nombre']}**: " + "; ".join(a["motivos"])]
        for r in malos:
            fails = [c for c in r["criterios"] if not c["ok"] and c["bloqueante"]]
            lines.append(f"- `{r['id']}`: " + "; ".join(f"{c['id']} → {c['detalle']}" for c in fails))
    return "\n".join(lines) + "\n"


# ---------- Rovo QA Planner: evaluación de escenarios Gherkin ----------

def score_gherkin(historia, feature_text):
    """Evalúa los escenarios Gherkin que produjo el agente Rovo contra la historia del banco."""
    text = feature_text or ""
    escenarios, tags, actual = [], [], None
    for line in text.splitlines():
        st = line.strip()
        if st.startswith("@"):
            tags.append(st)
        elif re.match(r"(Escenario|Esquema del escenario|Scenario Outline|Scenario)\s*:", st):
            actual = tags + [st]
            escenarios.append(actual)
            tags = []
        elif actual is not None and not st.startswith("#"):
            actual.append(st)
    escenarios = ["\n".join(e) for e in escenarios]
    res = []

    def add(cid, ok, detalle):
        res.append({"id": cid, "ok": bool(ok), "bloqueante": True, "detalle": detalle, "tipo": "gherkin"})

    add("hay_escenarios", escenarios, f"{len(escenarios)} escenarios")
    for crit in historia["criterios"]:
        hit = any(all(re.search(k, e, re.I) for k in crit["palabras"]) for e in escenarios)
        add(f"cubre-{crit['id']}", hit, crit["texto"] + (" → cubierto" if hit else " → sin escenario"))
    clave = historia["clave"]
    tags_ok = all(re.search(rf"@{re.escape(clave)}\b", e) for e in escenarios) if escenarios else False
    add("etiqueta_clave", tags_ok, f"todos los escenarios llevan @{clave}")
    capas = ("@api", "@servicio", "@front", "@bd")
    capa_ok = all(sum(1 for t in capas if t in e) == 1 for e in escenarios) if escenarios else False
    add("una_capa", capa_ok, "cada escenario tiene exactamente una etiqueta de capa")
    limites = [v for v in historia.get("limites", []) if not re.search(rf"\b{re.escape(str(v))}\b", text)]
    add("limites", not limites, "incluye los valores límite" if not limites else "faltan límites: " + ", ".join(map(str, limites)))
    smoke = len(re.findall(r"@smoke\b", text))
    add("smoke", 1 <= smoke <= max(1, historia.get("smoke_max", 1)), f"{smoke} escenario(s) @smoke")
    vagos = re.findall(r"Entonces[^\n]*(funciona correctamente|todo bien|sin errores)\s*$", text, re.I | re.M)
    add("resultados_concretos", not vagos, "resultados observables" if not vagos else "resultados vagos: " + ", ".join(vagos))
    ok = all(r["ok"] for r in res)
    return {"id": historia["id"], "agente": "rovo-qa-planner", "tipo": "positivo",
            "descripcion": historia.get("descripcion", ""), "ok": ok, "criterios": res}
