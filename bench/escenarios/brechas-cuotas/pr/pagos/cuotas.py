"""Plan de cuotas: hasta 3 cuotas sin interés; desde la cuarta, 1,5 % mensual simple sobre el monto."""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CUOTAS_MIN, CUOTAS_MAX, CUOTAS_SIN_INTERES = 1, 48, 3
MONTO_MAX = 100_000_000
TASA_MENSUAL = Decimal("0.015")


def calcular_plan(monto: int, cuotas: int) -> dict:
    """Devuelve interés, total y valor de cada cuota (la cuota se redondea hacia arriba)."""
    if isinstance(monto, bool) or not isinstance(monto, int) or not 0 < monto <= MONTO_MAX:
        raise ValueError("El monto debe ser un entero entre 1 y 100.000.000")
    if isinstance(cuotas, bool) or not isinstance(cuotas, int) or not CUOTAS_MIN <= cuotas <= CUOTAS_MAX:
        raise ValueError("Las cuotas deben estar entre 1 y 48")
    if cuotas <= CUOTAS_SIN_INTERES:
        interes = 0
    else:
        interes = int((Decimal(monto) * TASA_MENSUAL * cuotas).quantize(Decimal("1"), ROUND_HALF_UP))
    total = monto + interes
    cuota = int((Decimal(total) / cuotas).to_integral_value(ROUND_CEILING))
    return {"interes": interes, "total": total, "cuota": cuota}
