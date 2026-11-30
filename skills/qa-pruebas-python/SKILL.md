---
name: qa-pruebas-python
description: Escribe pruebas Python con pytest que siguen las convenciones del repo, usan fixtures y parametrize, y detectan cambios en la lógica (mutantes). Úsala al agregar o completar pruebas en proyectos Python (FastAPI, Django, librerías).
---

# Pruebas Python (pytest)

## Antes de escribir

1. Lee `conftest.py` y 2 o 3 pruebas del mismo módulo: reutiliza sus fixtures y su forma de
   crear datos. No crees fixtures nuevos si ya existe uno equivalente.
2. Revisa `pyproject.toml` (`[tool.pytest.ini_options]`): marcadores, rutas y plugins activos.

## Cómo escribirlas

- Funciones `test_<comportamiento>`: `test_rechaza_rut_con_digito_verificador_incorrecto`.
- Una idea por prueba; `assert` directo sobre valores concretos (`assert total == Decimal("7200")`).
- Casos límite con `@pytest.mark.parametrize`, con `ids` legibles.
- Excepciones: `with pytest.raises(ValueError, match="cuotas"):`.
- Dinero con `Decimal`; nunca `float`.
- Tiempo: inyecta el reloj o usa `freezegun`/`time-machine` si el repo ya lo tiene; nunca `time.sleep`.
- Archivos y entorno: `tmp_path` y `monkeypatch`, nunca rutas fijas ni variables reales.
- APIs FastAPI: `TestClient` o `httpx.AsyncClient`; verifica estado y cuerpo de error.
- Base de datos: base real de prueba (SQLite en `tmp_path` o contenedor); mockea solo servicios externos
  (`respx`, `responses`).
- Async: `pytest-asyncio` solo si el repo ya lo usa; respeta su modo (`auto` o `strict`).

## Verificación

```bash
python -m pytest -q --cov --cov-report=xml
python -m pytest -q -p no:randomly --count 3   # si el repo tiene pytest-repeat; si no, ejecuta 3 veces
```

La plataforma muta las líneas cambiadas con su mutador Python: cada `if`, comparación y valor de
retorno nuevo necesita una prueba que falle si cambia.

## Prohibido

- `@pytest.mark.skip`, `xfail` sin motivo ni ticket, o `assert True`.
- `except Exception: pass` dentro de una prueba.
- Depender del orden de ejecución o del estado dejado por otra prueba.
