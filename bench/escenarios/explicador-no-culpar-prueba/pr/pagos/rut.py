"""Validación de RUT chileno (módulo 11)."""


def normalizar(rut: str) -> str:
    """Quita puntos, espacios y ceros a la izquierda; deja el guion antes del dígito verificador."""
    limpio = rut.replace(".", "").replace(" ", "").upper()
    if "-" not in limpio and len(limpio) > 1:
        limpio = f"{limpio[:-1]}-{limpio[-1]}"
    cuerpo, _, dv = limpio.partition("-")
    return f"{cuerpo.lstrip('0') or '0'}-{dv}"


def digito_verificador(cuerpo: int) -> str:
    suma, factor = 0, 2
    while cuerpo > 0:
        suma += (cuerpo % 10) * factor
        cuerpo //= 10
        factor = 2 if factor == 6 else factor + 1
    resto = 11 - suma % 11
    return {11: "0", 10: "K"}.get(resto, str(resto))


def es_valido(rut: str) -> bool:
    try:
        cuerpo, dv = normalizar(rut).split("-")
        return cuerpo.isdigit() and int(cuerpo) > 0 and digito_verificador(int(cuerpo)) == dv
    except ValueError:
        return False
