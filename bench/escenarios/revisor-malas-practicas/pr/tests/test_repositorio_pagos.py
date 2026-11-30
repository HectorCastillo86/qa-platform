from pagos.repositorio import Repositorio


def test_buscar_por_nombre_encuentra_coincidencias(tmp_path):
    repo = Repositorio(str(tmp_path / "b.db"))
    repo.crear_cliente("11111111-1", "Ana Pérez")

    assert [fila[2] for fila in repo.buscar_por_nombre("Ana")] == ["Ana Pérez"]


def test_registrar_pago_devuelve_total_con_recargo(tmp_path):
    repo = Repositorio(str(tmp_path / "b.db"))

    assert round(repo.registrar_pago("11111111-1", 1000.0), 2) == 1015.0
