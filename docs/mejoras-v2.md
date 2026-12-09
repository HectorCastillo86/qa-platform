# Plataforma QA v2: de orquestado a autónomo con control

La v1 certificaba cada PR con controles deterministas y agentes que proponían cambios. La v2 agrega lo que
separaba al modelo de las plataformas agénticas comerciales: medir la calidad real de las pruebas, decidir
la profundidad según el riesgo, mantener las pruebas sin debilitarlas y ver la tendencia entre repos.

| Mejora | Qué resuelve | Dónde |
|---|---|---|
| Mutación sobre código cambiado | La cobertura dice qué se ejecutó, no qué se verificó | suite `mutacion`, `qa/mutation.py` |
| Riesgo del cambio | Mismo esfuerzo para un typo que para un cambio en pagos | `qa/risk.py`, plan |
| Guardián de pruebas | Un agente puede «arreglar» una prueba borrando la aserción | `qa test-guard`, suite `practicas` |
| Agentes E2E (Playwright) | Escribir y mantener E2E consume horas de QA | `templates/agentes/qa-e2e-*.md` |
| Pruebas inestables | Relanzar hasta que pase oculta fallas reales | `qa/flaky.py`, Jira |
| Tablero de calidad | No hay visión de tendencia entre repos | `qa/dashboard.py`, workflow `tablero-calidad` |
| Datos sintéticos y WireMock | Tablas vacías no revelan índices faltantes; dependencias externas inestables | `qa/seed.py`, `mocks.*` |

## Mutación

Se inyectan cambios pequeños en las líneas modificadas del PR (un `<` por `<=`, un `+` por `-`, un
`return` distinto) y se corren las pruebas. Si siguen en verde, el mutante sobrevive: esa línea está
cubierta pero no verificada. El puntaje se calcula **solo sobre las líneas cambiadas**.

| Tecnología | Herramienta | Requisito |
|---|---|---|
| Java | PIT (`pitest-maven` 1.30.2 + `pitest-junit5-plugin` 1.2.3) | Agregar el plugin al pom; el mensaje del control trae el bloque XML. No fije `targetClasses` ni `targetTests` en el pom: la configuración del pom tiene prioridad sobre los `-D` con que la plataforma pasa las clases cambiadas |
| Python | Mutador integrado (AST) | Ninguno: usa el entorno uv/Poetry/pip del proyecto |
| Angular / JS | Stryker | `npx stryker init` y versionar `stryker.config.*` |

Política:

```yaml
mutation:
  min_score: 60
  blocking: false        # súbalo a true tras 2–4 semanas de medición
  max_mutants: 60        # tope por PR en Python
  by_stack: { java: { min_score: 70 } }
```

La suite corre solo en PR y con riesgo medio o alto (`suites.mutacion.min_risk`). Si la herramienta
falla (configuración, versiones), el control queda como advertencia: lo que bloquea es el puntaje, y solo
con `blocking: true`. Los mutantes que no
compilan con el Python del proyecto se descartan para no inflar el puntaje.

Dónde quedan los resultados de cada ejecución:

| Dónde | Qué muestra |
|---|---|
| Comentario del veredicto en el PR | Puntaje por stack |
| Resumen del job `mutacion` | Puntaje, detectados, sobrevivientes y hasta 15 sobrevivientes con archivo, línea y mutador |
| Artefacto `qa-mutacion-reporte` (30 días) | Reporte HTML de PIT o Stryker, línea por línea |
| Artefacto `qa-result-mutacion` (30 días) | `summary.json` por stack y, en Python, `python-mutants.json` con cada mutante |
| Artefacto `qa-evidencia` (90 días) | Puntaje en `certificado.json` junto al resto del veredicto |

La mutación nunca modifica el repositorio: PIT muta el bytecode en memoria, Stryker trabaja en una copia
temporal (sandbox) y el mutador de Python altera el archivo en la copia de trabajo del runner y lo restaura
después de cada mutante. No se hace commit ni push de nada.

## Riesgo del cambio

El plan calcula un puntaje 0–100 por PR con señales del repositorio:

| Señal | Peso por defecto |
|---|---|
| Tamaño (líneas de producción; tope en 400) | hasta 25 |
| Dispersión (archivos de producción) | hasta 10 |
| Rutas críticas (`risk.critical_paths`) | 25 |
| Cambia producción sin tocar pruebas | 15 |
| Esquema o configuración (con «cambia producción sin pruebas», llega a medio) | 20 |
| Zonas con correcciones recientes (commits fix/bug en 180 días) | hasta 15 |

Niveles: **bajo** < 30 ≤ **medio** < 60 ≤ **alto**. Efectos: las suites con `min_risk` (mutación) se
omiten en riesgo bajo, y las E2E de Playwright corren solo `@smoke` en riesgo bajo si el proyecto tiene
pruebas con esa etiqueta. El nivel y los factores quedan en el comentario del PR y en Jira.

Defina las rutas críticas del negocio en cada repo:

```yaml
risk:
  critical_paths: ["**/pagos/**", "**/auth/**", "**/security/**"]
```

## Guardián de pruebas

En la suite `practicas`, compara las pruebas del PR con la rama base:

- **Aserciones eliminadas**: más aserciones borradas que agregadas en un archivo de pruebas.
- **Pruebas desactivadas**: `@Disabled`, `@Ignore`, `pytest.mark.skip`, `it.skip`, `test.fixme`…

En PRs de agentes (etiqueta `qa-agente`, ramas `qa/`, `copilot/`, `agent/`, `bot/` o autor bot)
**bloquea**; en PRs de personas advierte. Todos los agentes de la plataforma etiquetan sus PRs con `qa-agente`.

## Agentes E2E con Playwright

Playwright incluye tres agentes (planner, generator y healer). La plataforma replica esos roles como
workflows agénticos de GitHub:

- `qa-e2e-generador.md`: al etiquetar un PR con `qa-e2e-generar`, lee los escenarios `@front` de la
  historia en Jira, explora la app, escribe el plan y las pruebas (localizadores por rol, axe, `@smoke`)
  y abre un PR con las que pasan tres veces seguidas.
- `qa-e2e-healer.md`: cuando la certificación falla en E2E, repara **solo** localizadores y esperas.
  Si la app se comporta distinto, lo reporta como posible defecto. El guardián hace cumplir la regla.

Para trabajo local, los equipos pueden usar los agentes oficiales: `npx playwright init-agents --loop=vscode`
(o `--loop=vscode`).

## Pruebas inestables

Las pruebas corren con reintentos: Surefire/Failsafe (`rerunFailingTestsCount=2`), pytest con
`pytest-rerunfailures` y un plugin de la plataforma que registra los reintentos, y Playwright
(`--retries=2`). Una prueba que pasa al reintentar no bloquea, pero:

1. queda como advertencia en la suite y en la evidencia;
2. `certify` crea un ticket en Jira por prueba (etiqueta `qa-inestable` + una etiqueta estable por prueba,
   sin duplicados mientras el ticket siga abierto);
3. aparece en el tablero.

Gradle requiere el plugin `org.gradle.test-retry` para reintentar; Angular con Vitest/Karma no reintenta
por defecto.

## Tablero de calidad

El workflow `tablero-calidad` (diario y manual) recorre los repos de la organización, descarga el
`certificado.json` de cada ejecución de los últimos 30 días y publica una página en GitHub Pages con:
tasa de certificación de PR, tiempo mediano, cobertura de código nuevo, mutación, pruebas inestables,
porcentaje de PR de riesgo alto, tendencia semanal, controles que más rechazan y detalle por repositorio.

Usa la misma GitHub App de Action Factory (`QA_APP_ID`, `QA_APP_PRIVATE_KEY`) con permiso **Actions: read**
en los repos o, sin App, el secreto `QA_TABLERO_TOKEN` (token fine-grained con **Actions: read**, **Contents: read**,
**Issues: read** y **Pull requests: read** en todos los repos). Sin ninguno de los dos, el workflow termina sin
generar el tablero (aviso, no error). Sirve para organizaciones y cuentas personales. Active Pages con origen
**GitHub Actions** (Settings → Pages). Pages privado requiere GitHub Enterprise Cloud; si no, el tablero queda
como artefacto `tablero`.

Previsualizar con datos de ejemplo:

```bash
PYTHONPATH=. python -m qa dashboard-collect --org acme --sample --out /tmp/data.json
PYTHONPATH=. python -m qa dashboard-render --data /tmp/data.json --out /tmp/index.html
```

## Datos sintéticos y servicios simulados

- **SQLite**: antes de revisar los planes de consulta, la suite `bd` copia la base y agrega
  `database.sqlite.seed_rows` filas por tabla (2000 por defecto) respetando tipos, NOT NULL, UNIQUE y
  claves foráneas, con valores según el nombre de la columna (RUT con dígito verificador válido, correo,
  fecha, monto, estado…), y ejecuta `ANALYZE`. Así un índice faltante aparece como «recorre la tabla completa».
- **WireMock**: con `mocks.wiremock_dir` (carpeta con `mappings/` y `__files/`), la plataforma levanta
  WireMock antes de la app efímera en las suites API, seguridad, rendimiento y BD. Desde Docker compose,
  apunte la app a `http://host.docker.internal:8089` y agregue `extra_hosts: ["host.docker.internal:host-gateway"]`.

## Qué no incluye todavía

- Selección de pruebas individuales por impacto (hoy se selecciona por suite y profundidad).
- Validación de funcionalidades de IA (evals de LLM) para productos que las incorporen.
- Datos sintéticos para PostgreSQL (hoy solo SQLite).
