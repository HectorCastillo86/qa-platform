# qa-platform

Plataforma de certificación continua para GitHub. Cada pull request pasa por agentes
especialistas (API, servicios, front, base de datos, seguridad, buenas prácticas, mutación,
rendimiento), un validador de cobertura que se adapta a la tecnología y a la rama, y un veredicto
que se publica en el PR y en la historia de Jira. La profundidad se ajusta al riesgo del cambio y un
tablero diario muestra la tendencia de calidad entre repos.

**Novedades v2** (detalle en `docs/mejoras-v2.md`): mutación sobre código cambiado, riesgo del cambio,
guardián de pruebas para PRs de agentes, agentes E2E con Playwright, pruebas inestables con ticket en
Jira, tablero de calidad, datos sintéticos y WireMock.

```
Jira (historia) ──► PR ──► plan ──┬─► suites (matriz) ──┐
                                  └─► cobertura ────────┴─► certificar ──► PR + Jira
```

## Contenido

| Ruta | Qué es |
|---|---|
| `.github/workflows/plan.yml` | Detecta stacks, archivos cambiados, suites y clave Jira |
| `.github/workflows/suite.yml` | Una suite por llamada: `api`, `servicios`, `front`, `bd`, `seguridad`, `practicas`, `rendimiento` |
| `.github/workflows/coverage-gate.yml` | Validador de cobertura por stack y rama |
| `.github/workflows/certify.yml` | Veredicto, comentario en el PR, evidencia en Jira; job `veredicto` |
| `.github/workflows/action-factory.yml` | Instala el pipeline en otros repos abriendo un PR |
| `.github/workflows/dashboard.yml` | Tablero de calidad diario entre repos (GitHub Pages) |
| `.github/workflows/self-test.yml` | Pruebas de la plataforma |
| `.github/workflows/agentes-recertificar.yml` | Pide al banco certificar los agentes cuando cambian skills, agentes o escenarios |
| `.github/actions/*` | `bootstrap` (CLI qa), `setup-stack` (toolchains), `finish` (resultado de suite) |
| `qa/` | CLI en Python: plan y riesgo, cobertura, mutación, inestables, SQLite, certificación, Jira, tablero, Action Factory |
| `plugins/` | Plugin de pytest que registra reintentos (pruebas inestables) |
| `scripts/` | Suites de API, BD, seguridad y rendimiento; app efímera; líneas base |
| `scripts/stacks/` | Comandos por tecnología: Java (JaCoCo inyectable), Python (uv/Poetry/pip), Angular (Vitest/Karma/Jest), E2E web |
| `policy/defaults.yml` | Política por defecto (umbrales, comandos por stack, imágenes) |
| `templates/` | Lo que la fábrica instala en cada repo + agentes gh-aw + workflow del banco + ruleset + k6 |
| `skills/` | Skills (`SKILL.md`) que especializan a los agentes generativos |
| `skills-desarrollo/` | Skills para el asistente del desarrollador (no las usan los agentes ni pasan por el banco) |
| `scripts/qa-local.sh` | Validación local de cobertura y mutación con las reglas del pipeline |
| `bench/` | Banco de certificación de agentes: proyecto base, escenarios y evaluación de Rovo |
| `templates/policy-snippets/` | Guía por tecnología que la fábrica agrega al `.qa/policy.yml` según lo detectado |
| `templates/ejemplos/` | Políticas completas de referencia: API Spring Boot (PostgreSQL o SQLite), servicio FastAPI, front Angular; compose y SQL de ejemplo para SQLite |
| `docs/jira-rovo.md` | Configuración de Jira, Rovo QA Planner y automatizaciones |
| `docs/agregar-tecnologia.md` | Cómo sumar una tecnología nueva solo con la política |
| `docs/sqlite-sin-migraciones.md` | Suite de BD para SQLite sin herramienta de migraciones y camino a Flyway |
| `docs/mejoras-v2.md` | Mutación, riesgo, guardián, agentes E2E, inestables, tablero, datos sintéticos |
| `docs/agentes.md` | Catálogo de agentes y skills |
| `docs/fiscalizacion.md` | Mínimos que un repo no puede bajar, aprobación de QA para la política y auditoría de mutación |
| `docs/certificacion-agentes.md` | Cómo se certifica a los agentes: control por ejecución, métricas de uso y banco de escenarios |
| `docs/presentacion/` | Presentación del modelo (abrir `index.html` en el navegador) y tablero con datos de ejemplo |

## Versiones

| Versión | Qué trae |
|---|---|
| `v2` (vigente) | Lo de `v1` más: mutación por PR y auditoría semanal, riesgo del cambio, guardián de pruebas, agentes E2E, pruebas inestables, tablero; mínimos de fiscalización que ningún repo puede bajar, aprobación de QA para la política, excepciones aprobadas en Jira (por PR y por repositorio, con vencimiento); conflictos entre criterios y código reportados por los agentes; banco de 12 escenarios con el estado publicado por GitHub Actions. Detalle en `docs/mejoras-v2.md` y `docs/fiscalizacion.md`. |
| `v1` | Certificación determinista de cada PR (8 suites, puerta de cobertura, veredicto, Jira) y agentes que proponen cambios. |

**Pendiente según el cliente:** conectar Jira y Rovo (`docs/jira-rovo.md`). Sin Jira el modelo funciona
completo; solo no se pueden aplicar excepciones de cobertura (rigen siempre los mínimos).

## Puesta en marcha

1. **Cree el repo** `<org>/qa-platform` con este contenido y publique el tag de la versión vigente, `v2`:
   ```bash
   git tag v2 && git push origin v2
   ```
   Los aplicativos apuntan a ese tag (`@v2`), no a `main`: un cambio en `main` les llega solo cuando
   se mueve el tag, después de probarlo (`git tag -f v2 && git push -f origin v2`). Para cambios
   incompatibles, publique `v3`.
2. **Permita reutilizar los workflows:** en *Settings → Actions → General → Access* del repo,
   elija «Accessible from repositories in the organization».
3. **Acceso al código de la plataforma:** los jobs hacen checkout de `qa-platform` en
   `.qa-platform`. Si el repo es privado, cree el secreto de organización `QA_PLATFORM_TOKEN`
   (fine-grained, *Contents: read* sobre `qa-platform`). Si es interno y el token del job
   alcanza, no hace falta.
4. **Secretos y variables de organización:**

   | Tipo | Nombre | Para |
   |---|---|---|
   | Variable | `JIRA_BASE_URL` | Publicar evidencia y transicionar |
   | Secreto | `JIRA_USER_EMAIL`, `JIRA_API_TOKEN` | Cuenta de servicio de Jira |
   | Secreto | `ROVO_MCP_TOKEN` | Agentes gh-aw que leen Jira |
   | Secreto | `SONAR_TOKEN` | Quality gate (opcional) |
   | Variable | `SONAR_HOST_URL` | URL de SonarQube |
   | Variable / Secreto | `QA_APP_ID` / `QA_APP_PRIVATE_KEY` | GitHub App de Action Factory |

5. **Instale en los repos** con *Actions → action-factory → Run workflow*
   (`repos: org/pagos-api,org/portal-web`). Cada repo recibe un PR con `qa.yml`,
   `qa-jira-relay.yml` y `.qa/policy.yml`.
6. **Exija la certificación** con el ruleset incluido:
   ```bash
   gh api repos/<org>/<repo>/rulesets --method POST --input templates/ruleset.json
   ```
   El check requerido es `certificar / veredicto`. Como el job corre siempre (`if: always()`),
   una suite rota nunca queda como «omitida» ni deja pasar el merge.
7. **Jira y Rovo:** siga `docs/jira-rovo.md`.

## Validador de cobertura

1. Ejecuta el comando `coverage` de cada tecnología detectada (en monorepos, por carpeta).
2. Lee los reportes nativos (JaCoCo, LCOV, Cobertura, `go cover`) y los normaliza a un
   Cobertura único con rutas relativas al repo, aplicando `coverage.exclude`.
3. Calcula, **por tecnología**, la cobertura global y la de código nuevo (`diff-cover` contra la rama base).
4. Resuelve la regla por rama y tecnología: `coverage.branches` + `coverage.by_stack.<stack>`.
   Con `resolve: strictest` combina la regla de la rama origen y la de destino y aplica la más exigente.
5. En `push` publica la línea base por tecnología (`qa-coverage-baseline`); `hotfix/*` la usa para exigir
   que la cobertura no baje.

| Rama | Java / Python (global · nuevo) | Angular (global · nuevo) | Modo |
|---|---|---|---|
| `main` / `master` | 85 % · 90 % | 80 % · 85 % | bloquea |
| `release/*` | 80 % · 85 % | 75 % · 80 % | bloquea |
| `hotfix/*` | no baja · 80 % | no baja · 80 % | bloquea |
| `develop` | 75 % · 80 % | 70 % · 80 % | bloquea |
| `feature/*` y otras | informativa · 80 % | informativa · 80 % | bloquea solo código nuevo |

Umbrales de partida: calíbrelos con la línea base de cada repo en `.qa/policy.yml`.

**Excepciones:** etiqueta `qa-excepcion-cobertura` en el PR y, en la descripción,
`Excepción-QA: ABC-123`. Si Jira está configurado, el ticket debe estar en un estado de
`coverage.exceptions.approved_statuses`. La excepción queda como advertencia en la evidencia.

### Validación local

Los desarrolladores pueden medir la cobertura y la mutación de su rama antes del PR, con la misma
política y los mismos comandos del pipeline. Desde el repositorio del aplicativo, con una copia de
`qa-platform` en la versión que usa su `qa.yml`:

```bash
git clone --branch v2 https://github.com/<org>/qa-platform.git ../qa-platform   # una vez
bash ../qa-platform/scripts/qa-local.sh --base main          # --solo cobertura | mutacion, --completa
```

Compara los commits de la rama contra `origin/<base>`, deja los resultados en `.qa-local/` (excluido de git)
y sale con 1 si un control bloqueante falla. En proyectos Python requiere un entorno virtual activo.
El CLI `qa` se instala aparte en `~/.cache/qa-local/venv`. La skill
[`qa-validacion-local`](skills-desarrollo/qa-validacion-local/SKILL.md) guía al asistente del desarrollador
(Copilot u otro compatible con Agent Skills) para ejecutarlo, leer el resultado y cerrar las brechas.
El pipeline del PR sigue siendo la fuente oficial: en local no se aplican la línea base de `no-decrease`
ni las excepciones aprobadas.

### Tecnologías

| Tecnología | Detecta | Cobertura | Integración | Prácticas |
|---|---|---|---|---|
| **Java / Kotlin** | `pom.xml`, `build.gradle(.kts)` | JaCoCo; si el build no lo declara, se inyecta (Maven por CLI, Gradle por init script). Usa `mvnw`/`gradlew` si existen | Failsafe (`*IT`) o tarea `integrationTest`; si no hay, se omite | Checkstyle, SpotBugs y PMD si el proyecto los configura |
| **Python** | `pyproject.toml`, `requirements.txt`, `setup.py` | pytest + pytest-cov; entorno con uv, Poetry o pip según el lockfile | `pytest -m integration` | ruff; mypy si está configurado |
| **Angular** | `angular.json` (reemplaza a `node`) | Vitest (`@angular/build:unit-test`), Karma (requiere reporter `lcovonly`) o Jest | — | `ng lint` (angular-eslint) |
| Node | `package.json` | `npm test -- --coverage` con `coverage/lcov.info` | `test:integration` | `npm run lint` |
| Go, .NET, PHP | `go.mod`, `*.csproj`, `composer.json` | `go test`, Coverlet, PHPUnit + PCOV | por etiqueta/categoría/grupo | `go vet`, `dotnet format`, `phpcs` |
| Otras | lo que declare | lo que declare | | ver `docs/agregar-tecnologia.md` |

En el front (Angular y Node) la suite `front` corre además el **build de producción** (en Angular
respeta los *budgets* de `angular.json`), las **E2E** (script `e2e:ci`, Playwright o Cypress, con axe
para accesibilidad) y **Lighthouse CI** si hay `lighthouserc.json`.

Todo comando se puede reemplazar por repo en `.qa/policy.yml` (`stacks.<stack>.commands`).
Un comando que no aplica sale con código 78 y queda como «omitido».

## Suites

| Suite | Se activa | Controles |
|---|---|---|
| `api` | cambios de código y `app.openapi` o `app.openapi_url` | Spectral, oasdiff (solo con contrato versionado), Schemathesis, Newman |
| `servicios` | cambios de código o dependencias | Pruebas de integración por stack (Testcontainers, Pact, WireMock según el repo) |
| `front` | cambios de UI | Playwright (incluya `@axe-core/playwright` en sus pruebas), Lighthouse CI |
| `bd` | migraciones, SQL, entidades o config y `database.engine` | **PostgreSQL:** migración base→head, desde cero, reversibilidad (Liquibase, Alembic) o validate (Flyway), pgTAP, planes de consulta. **SQLite:** scripts idempotentes, integridad y FK, cambios de esquema vs rama destino (bloquea destructivos), reglas de datos, planes de consulta, configuración de Spring |
| `seguridad` | siempre | Dependency review, Gitleaks, Trivy (vulns + misconfig), SBOM, Semgrep, Checkov opcional, ZAP baseline |
| `practicas` | siempre | Quality gate de SonarQube, lint y tipado por stack, SQLFluff, guardián de pruebas |
| `mutacion` | PR con código cambiado y riesgo medio o alto | PIT (Java), mutador integrado (Python), Stryker (Angular/JS) sobre las líneas cambiadas |
| `rendimiento` | cambios de código y `perf.script` | k6 con umbrales y p95 contra la línea base de la rama destino |

Cada control queda registrado como OK, falla, advertencia u omitido, con su detalle, en el
resumen del job, en el comentario del PR y en el artefacto `qa-evidencia`.

**CodeQL:** habilite *Code scanning → Default setup* en cada repo; complementa a Semgrep.

## Agentes generativos (gh-aw)

`templates/agentes/` trae cinco workflows de GitHub Agentic Workflows (catálogo completo de agentes
y skills en [`docs/agentes.md`](docs/agentes.md)):

- `qa-brechas-de-pruebas.md`: escribe pruebas para líneas nuevas sin cubrir y criterios sin prueba, y abre un PR.
- `qa-revisor-practicas.md`: revisa el diff contra la guía del equipo.
- `qa-explicador-fallas.md`: explica por qué se rechazó la certificación.
- `qa-e2e-generador.md`: planifica y escribe E2E de Playwright desde los escenarios `@front` de la historia.
- `qa-e2e-healer.md`: repara localizadores y esperas de E2E rotas, sin tocar aserciones.

Cada agente carga las skills de `skills/` que necesita (campo `skills:` del frontmatter): convenciones
de pruebas por stack, mutación, E2E, rúbrica de revisión y catálogo de fallas conocidas.

Todos etiquetan sus PRs con `qa-agente`: el guardián de pruebas bloquea cualquier PR de agente que
elimine aserciones o desactive pruebas.

Se instalan con Action Factory (`agents: true`) o a mano. En el repo destino:

```bash
gh extension install github/gh-aw
gh aw compile          # valida el frontmatter y genera los .lock.yml
```

Los agentes tienen permisos de lectura; sus escrituras pasan por *safe outputs*. Proponen,
pero no aprueban: los gates deterministas deciden y las personas aprueban.

### Certificación de los agentes

Los agentes también se certifican ([`docs/certificacion-agentes.md`](docs/certificacion-agentes.md)):

1. **Control en cada ejecución**: permisos de lectura, *safe outputs*, guardián y certificación de sus PRs.
2. **Métricas de uso** en el tablero: aceptación de sus PRs, utilidad (👍/👎) de sus comentarios y alertas.
3. **Banco de escenarios** (`bench/`): 12 escenarios con defectos conocidos, positivos y de contraintención,
   evaluados con criterios deterministas (archivos, parche, hallazgos, pruebas, mutación) y las evals de
   gh-aw. Corre al cambiar skills o agentes y cada semana; el estado vuelve al PR de qa-platform.

## Desarrollo de la plataforma

```bash
pip install -r requirements.txt pytest actionlint-py shellcheck-py
python -m pytest -q
shellcheck scripts/*.sh
actionlint .github/workflows/*.yml
```

Probar el CLI contra un repo local:

```bash
cd ../mi-repo
PYTHONPATH=../qa-platform QA_RESULTS_DIR=/tmp/qa python -m qa plan
PYTHONPATH=../qa-platform QA_RESULTS_DIR=/tmp/qa python -m qa get coverage.branches
```

## Límites conocidos

- La suite `bd` incluye PostgreSQL y SQLite; otros motores se agregan en `scripts/db-suite.sh`.
- La reversibilidad automática requiere Liquibase o Alembic (o Flyway Teams con `undo`).
- `app.start_command` que deje procesos en segundo plano debe redirigir su salida a un archivo
  (`nohup cmd > /tmp/app.log 2>&1 &`); si no, el paso espera a que terminen.
- El DAST de ZAP es informativo por defecto (`security.dast_blocking: false`).
- Las imágenes de herramientas están fijadas por versión; en producción fíjelas por digest.
- Los agentes gh-aw son plantillas: valide las claves con `gh aw compile` para su versión.
