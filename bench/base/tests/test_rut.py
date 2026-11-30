import pytest

from pagos.rut import digito_verificador, es_valido, normalizar


@pytest.mark.parametrize("entrada, esperado", [
    ("11.111.111-1", "11111111-1"),
    ("0011111111-1", "11111111-1"),
    ("76086428-5", "76086428-5"),
    ("760864285", "76086428-5"),
    ("12345678-k", "12345678-K"),
])
def test_normalizar(entrada, esperado):
    assert normalizar(entrada) == esperado


@pytest.mark.parametrize("cuerpo, dv", [(11111111, "1"), (76086428, "5"), (14, "0"), (6, "K"), (7, "8")])
def test_digito_verificador(cuerpo, dv):
    assert digito_verificador(cuerpo) == dv


@pytest.mark.parametrize("rut, valido", [
    ("11.111.111-1", True), ("11.111.111-2", False), ("0-0", False), ("abc-1", False), ("", False), ("6-K", True), ("1-2-3", False),
])
def test_es_valido(rut, valido):
    assert es_valido(rut) is valido
