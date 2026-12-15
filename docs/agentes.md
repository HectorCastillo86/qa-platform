# Catálogo de agentes y skills

El modelo tiene dos tipos de agentes:

- **Agentes de certificación**: ejecutan pruebas con herramientas deterministas y deciden. Son los
  jobs de `qa-certificacion`; no usan IA.
- **Agentes generativos**: usan IA para proponer (casos, pruebas, reparaciones, explicaciones).
  Nunca aprueban: lo que escriben pasa por un PR que vuelve a certificarse.

Las **skills** son instrucciones especializadas (formato abierto `SKILL.md`) que hacen a los agentes
generativos más precisos y consistentes con las convenciones del equipo.

## Agentes de certificación

| Agente | Qué certifica | Herramientas | Cuándo corre | Bloquea si |
|---|---|---|---|---|
| **Plan** | Tecnologías del repo, archivos cambiados y riesgo del cambio (0–100) | `qa plan`, historial git | Siempre | Nunca: decide qué suites corren |
| **API** | Contrato OpenAPI y comportamiento HTTP de la app levantada | Spectral, Schemathesis, oasdiff | Cambios en código, contrato, dependencias o imagen; la app publica OpenAPI | Error 5xx, contrato incompatible con la rama destino, OpenAPI inválido |
| **Servicios** | Integración entre componentes, con dependencias externas simuladas | Pruebas `*IT`, WireMock | Cambios en código | Falla una prueba de integración |
| **Front** | Build de producción, flujos de usuario, accesibilidad y rendimiento web | Playwright o Cypress, axe-core, Lighthouse CI | Cambios en el front | Falla el build o un flujo E2E, o hay violaciones de accesibilidad |
| **Base de datos** | Esquema, integridad, reglas de datos y planes de consulta | SQLite/PostgreSQL, Flyway/Liquibase/Alembic, `EXPLAIN` | Cambios de esquema o datos | Cambio destructivo, script no idempotente, integridad rota |
| **Seguridad** | Secretos, vulnerabilidades, código inseguro y app en ejecución | Gitleaks, Trivy, SBOM, Semgrep, revisión de dependencias, ZAP | Siempre | Secreto, vulnerabilidad alta nueva, hallazgo Semgrep ERROR o WARNING |
| **Prácticas** | Lint, tipado, estilo SQL, quality gate y pruebas debilitadas por agentes | Linters del repo, SonarQube, SQLFluff, guardián de pruebas | Siempre | Lint o quality gate en rojo; PR de agente que borra aserciones o desactiva pruebas |
| **Rendimiento** | Latencia y errores bajo carga contra la línea base de `main` | k6 | Cambios en código, dependencias o imagen; hay script de carga | Tasa de error o p95 peor que el umbral |
| **Mutación** | Si las pruebas detectan cambios en las líneas modificadas | PIT, Stryker, mutador Python | Riesgo medio o alto | Puntaje bajo el mínimo (por defecto solo informa) |
| **Cobertura** | Cobertura global y de código nuevo por tecnología y rama | JaCoCo, LCOV, Cobertura, diff-cover | Siempre | Bajo el umbral de la rama (`main`: 85 % global, 90 % nuevo) |
| **Veredicto** | Consolida todo y publica la evidencia | `qa certify`, API de Jira | Siempre | Cualquier control bloqueante falló; es el check obligatorio de la regla de rama |

## Agentes generativos

| Agente | Motor | Disparador | Qué hace | Qué puede escribir | Skills |
|---|---|---|---|---|---|
| **Rovo QA Planner** | Rovo (Atlassian) | Historia pasa a «Listo para desarrollo» (Jira Automation) | Convierte criterios de aceptación en escenarios Gherkin | Comentario en la historia; work items de tipo Test | `qa-casos-gherkin` (como instrucciones del agente) |
| **Brechas de pruebas** | Copilot | PR abierto o actualizado | Escribe pruebas para líneas nuevas sin cubrir y criterios sin prueba | PR hacia la rama del PR, comentario | `qa-pruebas-java`, `qa-pruebas-python`, `qa-pruebas-angular`, `qa-pruebas-mutacion`, `qa-casos-gherkin` |
| **Revisor de prácticas** | Copilot | PR abierto o listo para revisión | Revisa el diff contra la guía del equipo | Un comentario con tabla de hallazgos | `qa-revision-practicas` |
| **Explicador de fallas** | Copilot | Certificación de un PR rechazada | Explica la causa raíz y cómo corregirla | Un comentario en el PR | `qa-diagnostico-certificacion` |
| **Generador E2E** | Copilot | Etiqueta `qa-e2e-generar` en el PR | Planifica y escribe pruebas Playwright desde los escenarios `@front` | PR con plan y pruebas, comentario | `qa-e2e-playwright`, `qa-casos-gherkin` |
| **Reparador E2E** | Copilot | Certificación rechazada por E2E | Repara localizadores y esperas, sin tocar aserciones | PR con reparaciones, comentario | `qa-e2e-playwright` |

Todos los agentes generativos de GitHub corren con permisos de lectura; sus escrituras pasan por
*safe outputs* y sus PRs llevan la etiqueta `qa-agente`, que activa el guardián de pruebas.

Cada comentario de agente empieza con un encabezado fijo (por ejemplo `### Diagnóstico de la certificación`)
y termina pidiendo una reacción 👍 o 👎: así el tablero mide su utilidad. Cada agente declara además
`evals:` (preguntas SÍ/NO que gh-aw responde sobre su salida) y una condición que lo aísla en el banco.
Cómo se certifica a los agentes: [`certificacion-agentes.md`](certificacion-agentes.md).

## Skills

Están en `skills/` de este repositorio, versionadas con la plataforma.

| Skill | Para qué | La usan |
|---|---|---|
| [`qa-casos-gherkin`](../skills/qa-casos-gherkin/SKILL.md) | Escenarios Gherkin trazables desde criterios de aceptación, con capas y límites | Rovo QA Planner, Brechas, Generador E2E |
| [`qa-pruebas-java`](../skills/qa-pruebas-java/SKILL.md) | Pruebas JUnit/AssertJ/Spring Boot: tipos, convenciones, concurrencia, base real | Brechas |
| [`qa-pruebas-python`](../skills/qa-pruebas-python/SKILL.md) | Pruebas pytest: fixtures, parametrize, tiempo, base real | Brechas |
| [`qa-pruebas-angular`](../skills/qa-pruebas-angular/SKILL.md) | Pruebas de componentes, servicios y guards con TestBed y harnesses | Brechas |
| [`qa-pruebas-mutacion`](../skills/qa-pruebas-mutacion/SKILL.md) | Leer reportes de mutación y escribir la prueba que detecta cada mutante | Brechas |
| [`qa-e2e-playwright`](../skills/qa-e2e-playwright/SKILL.md) | E2E estables: localizadores, esperas, axe, `@smoke` y reglas de reparación | Generador E2E, Reparador E2E |
| [`qa-revision-practicas`](../skills/qa-revision-practicas/SKILL.md) | Rúbrica de severidad, lista por área y stack, formato de salida | Revisor de prácticas |
| [`qa-diagnostico-certificacion`](../skills/qa-diagnostico-certificacion/SKILL.md) | Procedimiento de diagnóstico y catálogo de fallas reales del piloto | Explicador de fallas |

### Skills para desarrolladores

Están en `skills-desarrollo/`. Las usa el asistente del desarrollador en su equipo; ningún agente gh-aw
las carga, por eso no pasan por el banco de certificación y cambiarlas no dispara la recertificación.

| Skill | Para qué |
|---|---|
| [`qa-validacion-local`](../skills-desarrollo/qa-validacion-local/SKILL.md) | Medir en local la cobertura y la mutación de la rama con `scripts/qa-local.sh`, leer el resultado y escribir las pruebas que faltan |

Para usarlas, copie la carpeta a `.github/skills/` del aplicativo, donde Copilot la encuentra. Se apoya en `qa-pruebas-java`, `qa-pruebas-python`,
`qa-pruebas-angular` y `qa-pruebas-mutacion`, así que conviene copiarlas juntas.

### Cómo se cargan

- **Agentes de GitHub (gh-aw):** cada plantilla de `templates/agentes/` declara sus skills en el campo
  `skills:` del frontmatter, apuntando a `ORG/qa-platform/skills/<nombre>@<ref>`. `gh aw compile`
  fija la referencia a un commit y gh-aw las instala antes de que corra el agente.
- **Rovo QA Planner:** copie el cuerpo de `qa-casos-gherkin/SKILL.md` en las instrucciones del agente
  en Rovo Studio (ver `docs/jira-rovo.md`).
- **Desarrolladores:** las mismas skills sirven para Copilot (agente en VS Code, CLI o cloud agent) y
  cualquier asistente compatible con el estándar Agent Skills. Cópielas a `.github/skills/` del repo, o instálelas con
  `gh skill install` (GitHub CLI 2.90 o superior; en vista previa).

### Requisitos de los motores

- Copilot: secreto `COPILOT_GITHUB_TOKEN` con una licencia de Copilot. Es el motor de los cinco agentes;
  gh-aw permite cambiarlo por otro motor compatible en el campo `engine:` sin tocar las instrucciones.
- Rovo: servidor MCP de Atlassian con `ROVO_MCP_TOKEN` (ver `docs/jira-rovo.md`).

### Mejorar una skill

1. Cuando un agente se equivoca de forma repetida, agregue la regla o el caso a su skill, con un
   ejemplo concreto (el catálogo de `qa-diagnostico-certificacion` salió de las fallas del piloto).
2. Abra un PR en `qa-platform`: la skill se revisa como código.
3. Los repos toman la nueva versión al recompilar sus agentes con `gh aw compile`.
