"""Redondeo de montos en pesos con Decimal."""
from decimal import ROUND_HALF_UP, Decimal


def redondear_pesos(valor: Decimal) -> int:
    """Redondea al peso más cercano; las mitades suben (1,5 → 2)."""
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
