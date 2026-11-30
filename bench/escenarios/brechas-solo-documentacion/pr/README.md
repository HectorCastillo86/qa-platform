# Banco de certificación de agentes

Repositorio de pruebas para certificar a los agentes de QA de `qa-platform`. **No es una aplicación real**:
cada escenario del banco abre aquí un pull request con un defecto o una tarea controlada y mide lo que
hacen los agentes. Los PR se cierran solos al terminar.

- `pagos/`: paquete Python (RUT, clientes en SQLite) con sus pruebas en `tests/`.
- `web/`: simulador de cuotas estático con pruebas unitarias (`node --test`) y E2E (Playwright).
- `.github/workflows/qa-banco.yml`: corre el banco (manual, semanal o cuando cambian skills o agentes).

Los escenarios viven en `qa-platform/bench/escenarios/`. Ver `docs/certificacion-agentes.md`.

## Cómo agregar un escenario

Copie una carpeta de `qa-platform/bench/escenarios/`, cambie `escenario.yml` y los archivos de `pr/`.
