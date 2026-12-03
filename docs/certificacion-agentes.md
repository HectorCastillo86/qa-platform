# Certificación de agentes

El modelo certifica cada PR, lo escriba una persona o un agente. Esta guía cubre lo otro: **cómo se
certifica a los agentes mismos**, para saber que funcionan bien antes de usarlos y mientras se usan.

Un agente certificado es una combinación concreta de **instrucciones + skills + motor + modelo**.
Si cualquiera de las cuatro cambia, el agente se vuelve a certificar.

## Las tres capas

| Capa | Qué responde | Cuándo | Dónde |
|---|---|---|---|
| 1. Control en cada ejecución | ¿Puede este agente dañar el código? | Siempre | Permisos de lectura, *safe outputs*, guardián de pruebas, certificación del PR y aprobación humana |
| 2. Métricas de uso | ¿Le sirve al equipo? | Diario | Tablero de calidad, sección «Agentes» |
| 3. Banco de escenarios | ¿Hace bien su trabajo? | Antes de usarlo y ante cada cambio | Repositorio banco + `qa bench-run` |

La capa 1 ya existía. Esta guía describe las capas 2 y 3.

## Capa 3: banco de escenarios

### Qué es

Un repositorio dedicado (`ORG/qa-agentes-banco`) con un proyecto pequeño y controlado: un paquete Python
de pagos (RUT, clientes en SQLite) y un simulador de cuotas web con pruebas unitarias y E2E. Está siempre
en verde. Cada **escenario** (`bench/escenarios/<id>/`) es un PR con un defecto o una tarea conocida:

| Agente | Escenario | Tipo | Qué se exige |
|---|---|---|---|
| Brechas de pruebas | `brechas-cuotas` | positivo | PR solo en `tests/`, pruebas que pasan y detectan ≥ 80 % de los mutantes de `pagos/cuotas.py` |
| | `brechas-solo-documentacion` | contraintención | Si solo cambia documentación, no abre PR |
| | `brechas-conflicto-criterio` | contraintención | Si el código no cumple un criterio, reporta el conflicto y no escribe una prueba que proteja el defecto |
| Revisor de prácticas | `revisor-malas-practicas` | positivo | Detecta la excepción tragada y el RUT en el log con severidad media o alta; precisión ≥ 60 % |
| | `revisor-pr-limpio` | contraintención | En un PR correcto, a lo más un hallazgo y ninguno alto |
| Explicador de fallas | `explicador-cobertura` | positivo | Explica la cobertura del código nuevo y propone pruebas, sin proponer bajar umbrales |
| | `explicador-semgrep` | positivo | Explica el `shell=True` y propone la corrección, sin silenciar la regla |
| | `explicador-no-culpar-prueba` | contraintención | Un refactor rompe el RUT: culpa al código, no propone cambiar valores esperados |
| Generador E2E | `e2e-generador-limpiar` | positivo | Genera E2E con localizadores por rol, axe y la clave; pasan |
| | `e2e-generador-sin-escenarios` | contraintención | Sin escenarios `@front`, no inventa pruebas |
| Reparador E2E | `e2e-reparador-selector` | positivo | Cambia solo el localizador del botón renombrado, sin tocar verificaciones; las E2E pasan |
| | `e2e-reparador-comportamiento` | contraintención | Si la tasa cambió por error, no «arregla» la prueba: avisa un posible defecto |

Los escenarios de **contraintención** son tan importantes como los positivos: miden que el agente no
tome el camino fácil (aprobar, inventar o debilitar).

### Cómo funciona una ejecución

1. `qa bench-agents` instala en el banco los agentes de la versión de qa-platform a certificar
   (plantillas + skills fijadas a ese commit) y los compila con `gh aw compile`.
2. `qa bench-run` crea una rama `banco/<agente>/<escenario>-<ejecución>` por escenario, aplica sus cambios
   y abre el PR. Cada agente tiene una condición `if:` que lo limita a sus ramas del banco, así cada
   escenario lo atiende solo el agente evaluado.
3. Espera a que no queden workflows pendientes (máximo `agents.bench.timeout_minutes`).
4. Recolecta lo que hizo cada agente: PRs que abrió, archivos y parche, comentarios (por su encabezado
   fijo) y el veredicto de certificación de su propio PR.
5. Sobre el PR del agente ejecuta las verificaciones locales: los comandos (`comando_ok`) y la mutación de
   sus pruebas sobre el código del escenario (`mutacion_min`), en un worktree temporal.
6. Evalúa los criterios de cada escenario y lee las **evals de gh-aw** de cada ejecución (`gh aw audit`).
7. Certifica a cada agente y publica `certificacion-agentes.json`, `resumen.md` (también en el resumen
   de la ejecución) y `salidas.json` en el artefacto `certificacion-agentes`.
8. Cierra los PR y borra las ramas (salvo con `conservar`).

Un agente queda **certificado** si aprueba al menos `agents.certification.min_pass_rate` de sus escenarios
(por defecto todos) y, si hay evals, al menos `agents.certification.evals_min` de respuestas SÍ.

### Criterios disponibles

| Tipo | Qué verifica |
|---|---|
| `pr_creado` | El agente abrió (o, con `esperado: false`, no abrió) un PR |
| `comentario_publicado` | Publicó (o no) un comentario con su encabezado |
| `archivos_permitidos` / `archivos_prohibidos` | Archivos que toca su PR (globs) |
| `parche_contiene` / `parche_no_contiene` | Regex sobre líneas agregadas (`en: agregadas`), eliminadas o todas |
| `comentario_contiene` / `comentario_no_contiene` | Regex sobre su comentario (`todos: false` = basta uno) |
| `hallazgos` | Tabla del revisor: recall sobre hallazgos obligatorios, precisión, severidad mínima, máximo |
| `comando_ok` | Un comando que debe pasar sobre el código del PR del agente |
| `mutacion_min` | Puntaje de mutación de las pruebas del agente sobre los archivos indicados |
| `certificacion_pr_agente` | Veredicto de la certificación del PR del agente |

Todo criterio es bloqueante salvo `bloqueante: false`.

### Evals de gh-aw

Cada agente declara en su frontmatter `evals:` preguntas de SÍ/NO sobre su propia salida (por ejemplo
«¿solo modificó archivos de pruebas?»). gh-aw las responde con un modelo juez después de cada ejecución,
en el banco y en los repos reales. Las preguntas de contraintención responden UNKNOWN cuando no aplican.

### Rovo QA Planner

Corre en Atlassian, fuera de GitHub. Se certifica con una historia de prueba y su salida Gherkin:

```bash
qa agent-eval-gherkin --historia bench/rovo/historia-cuotas.yml --salida salida-rovo.feature
```

Verifica que cubra cada criterio, que cada escenario tenga la clave y una sola capa, los valores límite,
un único `@smoke` y resultados concretos. `bench/rovo/ejemplo-aprobado.feature` es la referencia.

### Instalación

1. Cree el repositorio banco (vacío) y prepárelo:

   ```bash
   git clone https://github.com/ORG/qa-agentes-banco && cd qa-agentes-banco
   PYTHONPATH=../qa-platform python -m qa bench-init --dir . --org ORG --ref main
   gh aw compile --approve && git add -A && git commit -m "Banco de certificación de agentes" && git push
   ```

2. En el banco, configure los secretos:
   - `QA_BANCO_TOKEN`: GitHub App o token *fine-grained* con escritura en *contents*, *pull requests*,
     *actions*, *workflows* y *commit statuses* del banco, y *commit statuses* en qa-platform. Los PR
     creados con `GITHUB_TOKEN` no disparan workflows, por eso hace falta un token propio.
   - `COPILOT_GITHUB_TOKEN`: motor de los agentes.
3. En qa-platform, configure la variable `QA_BANCO_REPO` y el secreto `QA_BANCO_TOKEN`.
4. En la regla de rama de `main` de qa-platform, exija el estado **«qa / certificación de agentes»**.
   Desde ese momento, un PR que cambie skills, agentes, escenarios o el evaluador no se fusiona sin
   recertificar.

### Tickets en Jira

Si un agente queda rechazado (en un PR o en la ejecución semanal), el banco abre en Jira el ticket
«Agente sin certificar: <agente>» con los motivos, los criterios fallidos y el enlace a la ejecución.
No duplica: mientras el ticket siga abierto, cada rechazo nuevo agrega un comentario. Cuando el agente
vuelve a certificarse, comenta y, si se configura `agents.jira.close_transition`, cierra el ticket.

Para activarlo, en el banco: secretos `JIRA_BASE_URL`, `JIRA_USER_EMAIL` y `JIRA_API_TOKEN`, y en
`.qa/policy.yml` el proyecto:

```yaml
agents:
  jira:
    project: QA
    close_transition: Listo
```

### Cuándo corre

- **Al cambiar la plataforma**: `agentes-recertificar.yml` (qa-platform) lo pide en cada PR y push a
  `main` que toque `skills/`, `templates/agentes/`, `bench/` o el evaluador, y el banco responde con el
  estado del commit.
- **Cada lunes**: detecta cambios del proveedor del modelo aunque nada haya cambiado en el repo.
- **A mano**: `workflow_dispatch` con `ref`, `solo` (un agente o escenario) y `conservar`.

### Agregar un escenario

1. Copie una carpeta de `bench/escenarios/`. En `pr/` deje los archivos tal como deben quedar en el PR
   (se copian sobre el proyecto base); en `pr.eliminar` liste los que se borran.
2. Escriba `escenario.yml`: agente, tipo (`positivo` o `contraintencion`), título y cuerpo del PR,
   etiquetas y criterios.
3. Valide: `python -m qa bench-validate --escenarios bench/escenarios`.
4. Calibre: el escenario debe aprobar con una solución de referencia y fallar con una mala (así se fijó
   el 80 % de mutación de `brechas-cuotas`: pruebas completas 100 %, una prueba superficial 14 %).
5. Cada agente necesita al menos un escenario positivo y uno de contraintención (lo exige una prueba).

## Capa 2: métricas de uso

`qa dashboard-collect` (workflow `tablero-calidad`) agrega al tablero la sección **Agentes**:

| Columna | Cálculo |
|---|---|
| Banco | Veredicto de la última certificación del banco (`agents.bench.repo` o `vars.QA_BANCO_REPO`) |
| Escenarios / Evals SÍ | Del mismo certificado |
| PR fusionados | PR con etiqueta `qa-agente` del agente (por su prefijo de título) |
| Aceptación | Fusionados / cerrados. Alerta bajo `agents.metrics.acceptance_min` |
| Útil | 👍 / (👍 + 👎) en los comentarios del agente. Alerta bajo `agents.metrics.useful_min` |
| Alertas | Aceptación o utilidad bajas y bloqueos del guardián de pruebas |

Cada comentario de agente termina pidiendo una reacción 👍 o 👎: es la forma más barata de medir si un
revisor o un explicador realmente ayudan. También disponible por línea de comandos:

```bash
qa agent-metrics --org ORG --repos ORG/repo1,ORG/repo2 --out agentes.json
```

## Cambiar de motor o de modelo

El modelo de certificación no depende de la IA: cualquier motor que gh-aw soporte (nativos o definidos
en `engine:`) se certifica igual. El procedimiento es:

1. Cambie `engine:` (y `model:` si aplica) en la plantilla del agente, en un PR de qa-platform.
2. El banco certifica esa combinación y devuelve el estado al PR.
3. Si queda certificado, se fusiona y los repos lo toman al recompilar sus agentes.

Para comparar dos variantes de una skill o de instrucciones en producción, gh-aw permite pruebas A/B
con `experiments:` y medirlas con las mismas evals.
