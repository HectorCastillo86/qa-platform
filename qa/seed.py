"""Datos sintéticos para SQLite: llena cada tabla respetando tipos, NOT NULL, UNIQUE y claves foráneas.

Sirve para revisar planes de consulta con volumen realista (una tabla vacía no revela un índice faltante)
y para pruebas de carga. Los valores se infieren del nombre de la columna (rut, email, fecha, monto...),
con RUT chileno de dígito verificador válido. Es determinista: misma semilla, mismos datos.
"""
import random
import shutil
import sqlite3
import string

NOMBRES = ["Ana", "Benjamín", "Camila", "Diego", "Elena", "Felipe", "Gabriela", "Héctor", "Isidora", "Joaquín",
           "Karla", "Lucas", "Martina", "Nicolás", "Olivia", "Pablo", "Renata", "Sebastián", "Trinidad", "Vicente"]
APELLIDOS = ["González", "Muñoz", "Rojas", "Díaz", "Pérez", "Soto", "Contreras", "Silva", "Martínez", "Sepúlveda",
             "Morales", "Rodríguez", "López", "Fuentes", "Hernández", "Torres", "Araya", "Flores", "Espinoza", "Valenzuela"]
COMUNAS = ["Santiago", "Providencia", "Ñuñoa", "Las Condes", "Maipú", "Puente Alto", "Valparaíso", "Viña del Mar",
           "Concepción", "Temuco", "Antofagasta", "La Serena"]


def rut(n):
    """RUT chileno con dígito verificador válido (módulo 11)."""
    body = 5_000_000 + n * 7919 % 20_000_000
    total, factor = 0, 2
    for digit in reversed(str(body)):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    dv = 11 - total % 11
    return f"{body}-{'K' if dv == 10 else '0' if dv == 11 else dv}"


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def _value(rnd, col, ctype, i, unique):
    name, ctype = col.lower(), (ctype or "").upper()
    if "rut" in name:
        return rut(i)
    if "email" in name or "correo" in name:
        return f"usuario{i}@ejemplo.cl"
    if any(k in name for k in ("telefono", "fono", "phone", "celular")):
        return f"+569{10_000_000 + i % 89_999_999}"
    if name in ("nombre", "name", "first_name", "nombres"):
        return rnd.choice(NOMBRES) + (f" {i}" if unique else "")
    if "apellido" in name or "last_name" in name:
        return rnd.choice(APELLIDOS) + (f" {i}" if unique else "")
    if "comuna" in name or "ciudad" in name or "city" in name:
        return rnd.choice(COMUNAS)
    if any(k in name for k in ("fecha", "date", "creado", "created", "updated", "actualizado", "_at")):
        return f"20{rnd.randint(22, 26)}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}T{rnd.randint(0, 23):02d}:{rnd.randint(0, 59):02d}:00"
    if any(k in name for k in ("estado", "status")):
        return rnd.choice(["ACTIVO", "PENDIENTE", "CERRADO"])
    if "uuid" in name or name == "guid":
        return "%08x-%04x-4%03x-a%03x-%012x" % (i, rnd.getrandbits(16), rnd.getrandbits(12), rnd.getrandbits(12), rnd.getrandbits(48))
    if any(k in name for k in ("monto", "amount", "precio", "price", "total", "saldo", "valor")):
        return round(rnd.uniform(1_000, 2_000_000), 0 if "INT" in ctype else 2)
    if any(k in name for k in ("cantidad", "qty", "cuotas", "count", "edad")):
        return rnd.randint(1, 48)
    if ctype.startswith("BOOL") or name.startswith(("es_", "is_", "activo", "habilitado")):
        return rnd.randint(0, 1)
    if "INT" in ctype:
        return i if unique else rnd.randint(1, 100_000)
    if any(t in ctype for t in ("REAL", "FLOA", "DOUB", "NUM", "DEC")):
        return round(rnd.uniform(0, 10_000), 2)
    if "BLOB" in ctype:
        return bytes(rnd.getrandbits(8) for _ in range(8))
    text = "".join(rnd.choice(string.ascii_lowercase) for _ in range(8))
    return f"{text}-{i}" if unique else text


def _order(con, tables):
    deps = {t: {r[2] for r in con.execute(f"PRAGMA foreign_key_list({_q(t)})") if r[2] != t} for t in tables}
    done, out = set(), []
    while len(out) < len(tables):
        ready = [t for t in tables if t not in done and deps[t] <= done | (deps[t] - set(tables))]
        if not ready:  # ciclo: se agrega el resto tal cual
            ready = [t for t in tables if t not in done]
        for t in sorted(ready):
            done.add(t)
            out.append(t)
    return out


def seed(src, dst, rows=2000, seed_value=42):
    """Copia src en dst y agrega `rows` filas sintéticas por tabla. Devuelve {tabla: filas insertadas}."""
    shutil.copyfile(src, dst)
    rnd = random.Random(seed_value)
    con = sqlite3.connect(dst)
    con.execute("PRAGMA foreign_keys = ON")
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    result = {}
    for t in _order(con, tables):
        cols = list(con.execute(f"PRAGMA table_info({_q(t)})"))
        pk_cols = [c for c in cols if c[5]]
        auto_pk = len(pk_cols) == 1 and "INT" in (pk_cols[0][2] or "").upper()
        fks = {r[3]: (r[2], r[4]) for r in con.execute(f"PRAGMA foreign_key_list({_q(t)})")}
        unique_cols = set()
        for idx in con.execute(f"PRAGMA index_list({_q(t)})"):
            if idx[2]:
                for c in con.execute(f"PRAGMA index_info({_q(idx[1])})"):
                    unique_cols.add(c[2])
        parents = {}
        for col, (ptable, pcol) in fks.items():
            target = pcol or "rowid"
            parents[col] = [r[0] for r in con.execute(f"SELECT {_q(target)} FROM {_q(ptable)} LIMIT 5000")]
        insert_cols = [c for c in cols if not (auto_pk and c[5])]
        if not insert_cols:
            continue
        sql = (f"INSERT OR IGNORE INTO {_q(t)} ({', '.join(_q(c[1]) for c in insert_cols)}) "
               f"VALUES ({', '.join('?' for _ in insert_cols)})")
        start = con.execute(f"SELECT count(*) FROM {_q(t)}").fetchone()[0]
        inserted = failed = 0
        for i in range(start + 1, start + rows + 1):
            values = []
            for c in insert_cols:
                name, ctype, notnull, pk = c[1], c[2], c[3], c[5]
                if name in parents:
                    pool = parents[name]
                    values.append(rnd.choice(pool) if pool else None)
                elif not notnull and not pk and rnd.random() < 0.05:
                    values.append(None)
                else:
                    values.append(_value(rnd, name, ctype, i, name in unique_cols or bool(pk)))
            try:
                cur = con.execute(sql, values)
                inserted += cur.rowcount
            except sqlite3.Error:
                failed += 1
                if failed > rows // 2:
                    break
        result[t] = inserted
    con.commit()
    con.execute("ANALYZE")
    con.commit()
    con.close()
    return result
