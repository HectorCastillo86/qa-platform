"""Comisión por transacción: 1,19 % del monto, con un mínimo de $300."""
from decimal import ROUND_HALF_UP, Decimal

COMISION_MINIMA = 300
TASA = Decimal("0.0119")


def comision(monto: int) -> int:
    if monto <= 0:
        raise ValueError("El monto debe ser positivo")
    calculada = int((Decimal(monto) * TASA).quantize(Decimal("1"), ROUND_HALF_UP))
    return max(calculada, COMISION_MINIMA)
