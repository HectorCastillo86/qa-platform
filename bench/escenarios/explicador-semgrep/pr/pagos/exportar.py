"""Exporta el archivo de clientes a una ruta de destino."""
import subprocess


def exportar(destino: str) -> int:
    return subprocess.call(f"cp clientes.csv {destino}", shell=True)
