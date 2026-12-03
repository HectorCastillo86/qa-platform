"""Descuento para clientes frecuentes: 10 % del monto con un tope de 20.000 pesos."""

UMBRAL_FRECUENTE = 50_000
PORCENTAJE = 10
TOPE = 20_000


def calcular_descuento(monto: int, frecuente: bool) -> int:
    """Devuelve el descuento en pesos enteros para una compra."""
    if isinstance(monto, bool) or not isinstance(monto, int) or monto <= 0:
        raise ValueError("El monto debe ser un entero positivo")
    if frecuente and monto > UMBRAL_FRECUENTE:
        return min(monto * PORCENTAJE // 100, TOPE)
    return 0
