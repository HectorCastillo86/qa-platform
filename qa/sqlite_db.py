"""Certificación de bases SQLite, pensada para proyectos sin herramienta de migraciones.

Sin migraciones, el riesgo principal es que un cambio de esquema llegue a producción sin un plan
para aplicarlo sobre la base existente. Esta suite:
  - construye el esquema (schema.sql/data.sql) o lo toma de la app levantada con Docker compose;
  - verifica que los scripts de inicio se puedan ejecutar en cada arranque (idempotencia);
  - revisa integridad y claves foráneas;
  - compara el esquema con el de la rama destino y clasifica los cambios;
  - ejecuta reglas de datos y revisa planes de consulta;
  - revisa la configuración de Spring Boot para SQLite.
"""
import glob
import json
import os
import re
import sqlite3

from . import records
from .policy import get

S = "bd"


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


# ---------- construcción desde scripts ----------

def build(policy, schema, data, out, record=True):
    """Aplica schema.sql y data.sql sobre una base vacía y, si corresponde, una segunda vez."""
    def add(*args):
        if record:
            records.add(S, *args)

    if os.path.exists(out):
        os.remove(out)
    con = sqlite3.connect(out)
    con.execute("PRAGMA foreign_keys = ON")
    try:
        con.executescript(_read(schema))
        add("Esquema aplica sobre base vacía", "ok", True, schema)
    except sqlite3.Error as exc:
        add("Esquema aplica sobre base vacía", "fail", True, f"{schema}: {exc}")
        con.close()
        return False
    has_data = bool(data) and os.path.exists(data)
    if has_data:
        try:
            con.executescript(_read(data))
            add("Datos iniciales cargan", "ok", True, data)
        except sqlite3.Error as exc:
            add("Datos iniciales cargan", "fail", True, f"{data}: {exc}")
            has_data = False
    if record and get(policy, "database.sqlite.init_runs_every_start", True):
        blocking = bool(get(policy, "database.sqlite.require_idempotent_init", True))
        hint = ("Con spring.sql.init.mode=always los scripts corren en cada arranque y la app no vuelve a "
                "levantar. Use CREATE TABLE/INDEX IF NOT EXISTS e INSERT OR IGNORE.")
        for label, path in (("schema.sql", schema), ("data.sql", data if has_data else "")):
            if not path:
                continue
            try:
                con.executescript(_read(path))
                add(f"{label} soporta reinicios (idempotente)", "ok", blocking, "Se aplicó dos veces sin error")
            except sqlite3.Error as exc:
                add(f"{label} soporta reinicios (idempotente)", "fail" if blocking else "warn", blocking,
                    f"Falla al aplicarlo por segunda vez: {exc}. {hint}")
    con.commit()
    con.close()
    return True


# ---------- inspección ----------

def snapshot(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        snap = {}
        for t in tables:
            cols = {r[1]: {"type": (r[2] or "").upper(), "notnull": bool(r[3]), "default": r[4], "pk": r[5]}
                    for r in con.execute(f"PRAGMA table_info({_q(t)})")}
            indexes = {}
            for r in con.execute(f"PRAGMA index_list({_q(t)})"):
                if r[3] == "pk":
                    continue
                indexes[r[1]] = {"unique": bool(r[2]),
                                 "columns": [c[2] for c in con.execute(f"PRAGMA index_info({_q(r[1])})")]}
            fks = sorted({(r[3], r[2], r[4]) for r in con.execute(f"PRAGMA foreign_key_list({_q(t)})")},
                         key=lambda x: tuple(str(v) for v in x))
            snap[t] = {"columns": cols, "indexes": indexes,
                       "foreign_keys": [{"from": a, "table": b, "to": c} for a, b, c in fks]}
        return snap
    finally:
        con.close()


def diff(base, head):
    """Clasifica los cambios: destructivo (rompe la base existente), manual (exige script) o info."""
    out = []

    def add(kind, text):
        out.append({"kind": kind, "text": text})

    for t in sorted(set(base) - set(head)):
        add("destructivo", f"Tabla eliminada: {t}")
    for t in sorted(set(head) - set(base)):
        add("manual", f"Tabla nueva: {t} (requiere CREATE TABLE en producción)")
    for t in sorted(set(base) & set(head)):
        bc, hc = base[t]["columns"], head[t]["columns"]
        for c in sorted(set(bc) - set(hc)):
            add("destructivo", f"{t}.{c}: columna eliminada")
        for c in sorted(set(hc) - set(bc)):
            col = hc[c]
            if col["notnull"] and col["default"] is None:
                add("destructivo", f"{t}.{c}: columna nueva NOT NULL sin DEFAULT (SQLite no permite agregarla con ALTER TABLE)")
            elif col["pk"]:
                add("destructivo", f"{t}.{c}: columna nueva en la clave primaria (requiere recrear la tabla)")
            else:
                add("manual", f"{t}.{c}: columna nueva (requiere ALTER TABLE ... ADD COLUMN)")
        for c in sorted(set(bc) & set(hc)):
            b, h = bc[c], hc[c]
            if b["type"] != h["type"]:
                add("destructivo", f"{t}.{c}: tipo {b['type'] or 'sin tipo'} → {h['type'] or 'sin tipo'} (requiere recrear la tabla)")
            if not b["notnull"] and h["notnull"]:
                add("destructivo", f"{t}.{c}: pasa a NOT NULL (filas existentes pueden violarlo; requiere recrear la tabla)")
            if b["pk"] != h["pk"]:
                add("destructivo", f"{t}.{c}: cambia la clave primaria (requiere recrear la tabla)")
        if base[t]["foreign_keys"] != head[t]["foreign_keys"]:
            add("destructivo", f"{t}: cambian las claves foráneas (SQLite exige recrear la tabla)")
        bi, hi = base[t]["indexes"], head[t]["indexes"]
        for i in sorted(set(bi) - set(hi)):
            add("manual", f"{t}: índice eliminado {i} (revise el rendimiento de las consultas que lo usaban)")
        for i in sorted(set(hi) - set(bi)):
            add("info", f"{t}: índice nuevo {i} {hi[i]['columns']}")
    return out


def _report_diff(policy, changes):
    mode = get(policy, "database.sqlite.schema_changes", "block_destructive")
    advice = (" Sin herramienta de migraciones este cambio no se aplica solo en producción: "
              "documente el script o adopte Flyway (soporta SQLite).")
    if not changes:
        records.add(S, "Esquema frente a la rama destino", "ok", False, "Sin cambios de esquema")
        return
    groups = {k: [c["text"] for c in changes if c["kind"] == k] for k in ("destructivo", "manual", "info")}
    if groups["destructivo"]:
        blocking = mode in ("block_destructive", "block_all")
        records.add(S, "Cambios de esquema destructivos", "fail" if blocking else "warn", blocking,
                    "\n".join(groups["destructivo"]) + "\n" + advice.strip())
    if groups["manual"]:
        blocking = mode == "block_all"
        records.add(S, "Cambios de esquema que exigen script manual", "fail" if blocking else "warn", blocking,
                    "\n".join(groups["manual"]) + "\n" + advice.strip())
    if groups["info"]:
        records.add(S, "Cambios de esquema informativos", "ok", False, "\n".join(groups["info"]))


def _integrity(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        result = [r[0] for r in con.execute("PRAGMA integrity_check")]
        records.add(S, "Integridad del archivo (integrity_check)", "ok" if result == ["ok"] else "fail", True,
                    "ok" if result == ["ok"] else "\n".join(result[:20]))
        bad = list(con.execute("PRAGMA foreign_key_check"))
        detail = "\n".join(f"{r[0]} fila {r[1]} → {r[2]}" for r in bad[:20])
        records.add(S, "Claves foráneas consistentes (foreign_key_check)", "fail" if bad else "ok", True,
                    detail or "Sin filas huérfanas")
        n_fk = sum(1 for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
                   for _ in con.execute(f"PRAGMA foreign_key_list({_q(t)})"))
        n_tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
        if n_tables > 1 and n_fk == 0:
            records.add(S, "Relaciones declaradas", "warn", False,
                        f"{n_tables} tablas y ninguna clave foránea: la integridad referencial depende solo del código.")
    finally:
        con.close()


def _statements(path):
    chunks = [q.strip() for q in _read(path).split(";")]
    return [q for q in chunks if q and not all(line.strip().startswith("--") for line in q.splitlines())]


def _data_rules(policy, db):
    path = get(policy, "database.checks_file", "")
    if not path or not os.path.exists(path):
        return
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    problems = []
    try:
        for i, q in enumerate(_statements(path), 1):
            try:
                rows = con.execute(q).fetchmany(5)
            except sqlite3.Error as exc:
                problems.append(f"Regla {i}: error {exc}")
                continue
            if rows:
                problems.append(f"Regla {i}: {len(rows)}+ filas violan la regla, ej. {rows[0]}")
    finally:
        con.close()
    records.add(S, "Reglas de datos", "fail" if problems else "ok", True,
                "\n".join(problems) or "Todas las reglas devuelven 0 filas")


def _query_plans(policy, db):
    path = get(policy, "database.explain_file", "")
    if not path or not os.path.exists(path):
        records.add(S, "Planes de consulta críticos", "skip", False, "database.explain_file no configurado")
        return
    large = set(get(policy, "database.large_tables", []) or [])
    rows = int(get(policy, "database.sqlite.seed_rows", 0) or 0)
    if rows > 0:
        # Con volumen sintético y estadísticas (ANALYZE) el planificador decide como en producción.
        from .seed import seed
        seeded = db + ".seed.db"
        counts = seed(db, seeded, rows)
        records.add(S, "Datos sintéticos para planes de consulta", "ok", False,
                    ", ".join(f"{t}: {n}" for t, n in counts.items()) or "Sin tablas")
        db = seeded
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    problems, queries = [], _statements(path)
    try:
        for i, q in enumerate(queries, 1):
            try:
                plan = [r[3] for r in con.execute(f"EXPLAIN QUERY PLAN {q}")]
            except sqlite3.Error as exc:
                problems.append(f"Consulta {i}: {exc} (use valores literales, no parámetros ?)")
                continue
            for step in plan:
                m = re.match(r"SCAN (?:TABLE )?(\w+)", step)
                if m and "USING" not in step and (not large or m.group(1) in large):
                    problems.append(f"Consulta {i}: recorre completa la tabla {m.group(1)} (falta un índice)")
    finally:
        con.close()
    records.add(S, "Planes de consulta críticos", "fail" if problems else "ok", True,
                "\n".join(problems) or f"{len(queries)} consultas usan índices")


def _spring_config(policy):
    """Revisa application*.properties|yml: init de scripts, ddl-auto y pragmas de SQLite."""
    files = []
    for pattern in get(policy, "database.sqlite.config_globs", []) or []:
        files += glob.glob(pattern, recursive=True)
    text = "\n".join(_read(f) for f in sorted(set(files)) if "/test/" not in f)
    if not text or "sqlite" not in text.lower():
        return
    low = text.lower()
    if "foreign_keys" not in low:
        records.add(S, "SQLite aplica claves foráneas", "warn", False,
                    "SQLite ignora las FOREIGN KEY salvo que la conexión active foreign_keys. "
                    "Agregue ?foreign_keys=on a spring.datasource.url.")
    m = re.search(r"ddl-auto\s*[:=]\s*([a-z-]+)", low)
    if m and m.group(1) in ("create", "create-drop"):
        records.add(S, "Hibernate ddl-auto", "warn", False,
                    f"ddl-auto={m.group(1)} borra y recrea las tablas al iniciar: en producción se pierden datos.")
    elif m and m.group(1) == "update":
        records.add(S, "Hibernate ddl-auto", "warn", False,
                    "ddl-auto=update solo agrega tablas y columnas: no elimina, no cambia tipos y en SQLite falla "
                    "con cambios que exigen recrear la tabla. Los cambios destructivos quedan sin aplicar.")
    if "busy_timeout" not in low and "busytimeout" not in low:
        records.add(S, "Concurrencia de escrituras", "warn", False,
                    "Sin busy_timeout, dos escrituras simultáneas fallan con SQLITE_BUSY. "
                    "Considere ?busy_timeout=5000 y journal_mode=WAL en la URL.")
    if "transaction_mode" not in low and "begin immediate" not in low:
        records.add(S, "Transacciones que leen y luego escriben", "warn", False,
                    "En SQLite una transacción diferida que lee y después escribe falla con SQLITE_BUSY "
                    "cuando otra conexión escribe, aunque haya busy_timeout. Con xerial, agregue "
                    "&transaction_mode=IMMEDIATE a la URL para que esperen su turno.")


def inspect(policy, db, out_json, baseline_db="", baseline_json=""):
    if not os.path.exists(db):
        records.add(S, "Base SQLite disponible", "fail", True, f"No existe {db}")
        return 0
    _integrity(db)
    snap = snapshot(db)
    os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=2, sort_keys=True)
    base = None
    if baseline_db and os.path.exists(baseline_db):
        base = snapshot(baseline_db)
    elif baseline_json and os.path.exists(baseline_json):
        with open(baseline_json, encoding="utf-8") as fh:
            base = json.load(fh)
    if base is None:
        records.add(S, "Esquema frente a la rama destino", "skip", False,
                    "Sin esquema de referencia de la rama destino (se publica en cada push a main/develop)")
    else:
        _report_diff(policy, diff(base, snap))
    _data_rules(policy, db)
    _query_plans(policy, db)
    _spring_config(policy)
    records.add(S, "Esquema actual", "ok", False,
                f"{len(snap)} tablas: " + ", ".join(f"{t} ({len(v['columns'])} col.)" for t, v in snap.items()))
    return 0
