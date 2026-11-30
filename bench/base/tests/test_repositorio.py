import sqlite3

import pytest

from pagos.repositorio import Repositorio, RutInvalido


@pytest.fixture
def repo(tmp_path):
    return Repositorio(str(tmp_path / "banco.db"))


def test_crea_y_busca_cliente_normalizando_el_rut(repo):
    ident = repo.crear_cliente("11.111.111-1", "  Ana Pérez ")

    assert repo.buscar_por_rut("11111111-1") == {"id": ident, "rut": "11111111-1", "nombre": "Ana Pérez"}


def test_rechaza_rut_invalido(repo):
    with pytest.raises(RutInvalido):
        repo.crear_cliente("11.111.111-2", "Ana")


def test_rut_duplicado_viola_unicidad(repo):
    repo.crear_cliente("11111111-1", "Ana")
    with pytest.raises(sqlite3.IntegrityError):
        repo.crear_cliente("11.111.111-1", "Otra")


def test_buscar_inexistente_devuelve_none(repo):
    assert repo.buscar_por_rut("76086428-5") is None
