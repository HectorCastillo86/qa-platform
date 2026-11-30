"""Clientes en SQLite, con consultas parametrizadas."""
import sqlite3

from .rut import es_valido, normalizar

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cliente (
  id INTEGER PRIMARY KEY,
  rut TEXT NOT NULL UNIQUE,
  nombre TEXT NOT NULL
);
"""


class RutInvalido(ValueError):
    pass


class Repositorio:
    def __init__(self, ruta: str = ":memory:"):
        self.con = sqlite3.connect(ruta)
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(ESQUEMA)

    def crear_cliente(self, rut: str, nombre: str) -> int:
        if not es_valido(rut):
            raise RutInvalido(rut)
        with self.con:
            cur = self.con.execute("INSERT INTO cliente (rut, nombre) VALUES (?, ?)", (normalizar(rut), nombre.strip()))
        return cur.lastrowid

    def buscar_por_rut(self, rut: str):
        fila = self.con.execute("SELECT id, rut, nombre FROM cliente WHERE rut = ?", (normalizar(rut),)).fetchone()
        return None if fila is None else {"id": fila[0], "rut": fila[1], "nombre": fila[2]}
