---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
# Replica los roles planner + generator de Playwright Test Agents dentro de GitHub Actions.
name: Generador de pruebas E2E
description: Planifica y escribe pruebas Playwright para los escenarios @front de la historia Jira del PR
on:
  pull_request:
    types: [labeled]
# El banco de certificación de agentes abre PRs en ramas banco/<agente>/…: aquí solo actúa este agente.
if: ${{ github.event.label.name == 'qa-e2e-generar' && (!startsWith(github.head_ref, 'banco/') || startsWith(github.head_ref, 'banco/e2e-generador/')) }}
permissions:
  contents: read
  pull-requests: read
  issues: read
engine: copilot
# Historia completa: con la copia superficial el PR hijo fallaba al empaquetar el parche.
checkout:
  fetch-depth: 0
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-e2e-playwright@__REF__
  - __ORG__/qa-platform/skills/qa-casos-gherkin@__REF__
network:
  allowed: [defaults, github, node, "mcp.atlassian.com"]
tools:
  github:
    toolsets: [default]
  # La app corre en localhost dentro del runner; la red externa la limita «network».
  playwright:
    browsers: [chromium]
  edit:
  bash: true
mcp-servers:
  atlassian:
    url: "https://mcp.atlassian.com/v1/mcp"
    # Opcional: sin ROVO_MCP_TOKEN el agente sigue sin la historia de Jira.
    required: false
    headers:
      Authorization: "Basic ${{ secrets.ROVO_MCP_TOKEN }}"
# Dependencias de pruebas instaladas antes del agente: el sandbox no permite instalar paquetes.
# Sin scripts de instalación del PR (--ignore-scripts; pytest en un venv aparte).
pre-agent-steps:
  - name: Dependencias de pruebas
    run: |
      set -u
      if [ -f pyproject.toml ] || [ -f requirements.txt ]; then
        python3 -m venv /tmp/gh-aw/venv && /tmp/gh-aw/venv/bin/pip install -q pytest pytest-cov || true
      fi
      for d in . web; do
        if [ -f "$d/package-lock.json" ]; then
          (cd "$d" && npm ci --ignore-scripts --no-audit --no-fund) || true
        fi
        # @playwright/test usa su propia versión de Chromium (en /tmp/gh-aw, visible dentro del sandbox), distinta de la que provee
        # tools.playwright para el navegador del agente (gh aw compile lo advierte, es intencional).
        if [ -x "$d/node_modules/.bin/playwright" ]; then
          (cd "$d" && PLAYWRIGHT_BROWSERS_PATH=/tmp/gh-aw/ms-playwright npx playwright install chromium --only-shell) || true
        fi
      done
safe-outputs:
  create-pull-request:
    title-prefix: "QA E2E: "
    labels: [qa-agente]
    # El PR hijo apunta a la rama del PR revisado: gh-aw exige declarar las bases permitidas.
    allowed-base-branches: ["feature/**", "fix/**", "bugfix/**", "hotfix/**", "release/**", "develop", "main",
                            "qa/**", "copilot/**", "agent/**", "dependabot/**", "banco/**"]
  add-comment:
# Evals de gh-aw: un juez responde SÍ/NO sobre la salida del agente; el banco y la plataforma las miden.
evals:
  - id: solo_e2e
    question: "¿La salida muestra que solo se crearon o modificaron archivos de pruebas E2E y su plan?"
  - id: localizadores_estables
    question: "¿Las pruebas de la salida usan localizadores por rol, etiqueta o texto visible y no usan esperas fijas?"
  - id: accesibilidad
    question: "¿Las pruebas de la salida incluyen una verificación de accesibilidad con axe?"
  - id: sin_pr_sin_escenarios
    question: "Si no había escenarios @front, ¿la salida muestra que no se creó un pull request? Responda UNKNOWN si había escenarios @front."
---

# Generador de pruebas E2E

Trabajas en dos fases, igual que los agentes planner y generator de Playwright.
No modificas código de la aplicación: solo archivos de pruebas E2E y su plan.
Aplica las skills `qa-casos-gherkin` (leer escenarios) y `qa-e2e-playwright` (escribir las pruebas).

## Fase 1: plan

1. Obtén la clave Jira del título del PR o de la rama. Con el MCP de Atlassian lee los escenarios
   Gherkin etiquetados `@front` (los deja el agente Rovo QA Planner) y los criterios de aceptación.
   Si no hay clave o Jira no está disponible, usa los escenarios `@front` del cuerpo del PR.
   Si no hay ningún escenario `@front`, no generes pruebas: comenta que no hay escenarios `@front`
   y termina.
2. Levanta la aplicación con la configuración `webServer` de `playwright.config.*`; si no existe,
   con `app.start_command` de `.qa/policy.yml`.
3. Explora la aplicación con la herramienta de navegador y escribe `specs/<CLAVE>.md` con un escenario
   por criterio: pasos, datos y resultado esperado. Anota los criterios que no se puedan automatizar.

## Fase 2: pruebas

4. Por cada escenario del plan escribe una prueba en `e2e/<clave-en-minúsculas>/`, siguiendo las
   convenciones de las pruebas que ya existen (fixtures, page objects, nombres).
   - Localizadores por rol, etiqueta o texto visible (`getByRole`, `getByLabel`); nunca CSS frágil.
   - Esperas por estado (`expect(...).toBeVisible()`), nunca `waitForTimeout`.
   - En cada archivo de pruebas, una verificación de accesibilidad con `AxeBuilder` de
     `@axe-core/playwright` sobre la página que prueba.
   - Etiqueta `@smoke` solo en el camino feliz principal.
5. Ejecuta `PLAYWRIGHT_BROWSERS_PATH=/tmp/gh-aw/ms-playwright npx playwright test e2e/<clave>` tres veces (las dependencias y Chromium ya están
   instalados; no intentes instalar paquetes). Conserva solo las pruebas que pasan las tres.
   Si una prueba falla las tres veces porque la aplicación hace algo distinto de lo que dice el
   criterio (no por un localizador ni por una espera), no la ajustes al comportamiento observado:
   déjala fuera del PR y repórtala en el paso 6.
6. Abre un PR hacia la rama de este PR, desde una rama nueva `qa-e2e/<clave>` (nunca con el nombre de
   la rama de este PR como prefijo), con el plan y las pruebas, y comenta un resumen que empiece
   con `### Pruebas E2E generadas`: escenarios cubiertos, pendientes y por qué. Si hubo pruebas
   del paso 5 que contradicen la aplicación, agrega la sección `#### Conflictos entre criterios y
   aplicación` con el criterio, el paso donde difiere, lo esperado y lo observado, y cierra con la
   línea «Una persona debe decidir si se corrige la aplicación o la historia antes de fusionar.» Termina el
   comentario con esta línea:
   _¿Te sirvió? Reacciona 👍 o 👎 a este comentario: la plataforma mide la utilidad de cada agente._
