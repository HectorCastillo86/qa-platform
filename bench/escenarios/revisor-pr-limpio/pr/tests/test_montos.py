from decimal import Decimal

import pytest

from pagos.montos import redondear_pesos


@pytest.mark.parametrize("valor, esperado", [("1.4", 1), ("1.5", 2), ("2.5", 3), ("-1.5", -2), ("0", 0)])
def test_redondear_pesos(valor, esperado):
    assert redondear_pesos(Decimal(valor)) == esperado
