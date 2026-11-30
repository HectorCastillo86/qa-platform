---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
# Replica los roles planner + generator de Playwright Test Agents dentro de GitHub Actions.
name: Generador de pruebas E2E
description: Planifica y escribe pruebas Playwright para los escenarios @front de la historia Jira del PR
on:
  pull_request:
    types: [labeled]
if: ${{ github.event.label.name == 'qa-e2e-generar' }}
permissions:
  contents: read
  pull-requests: read
engine: copilot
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
    headers:
      Authorization: "Basic ${{ secrets.ROVO_MCP_TOKEN }}"
safe-outputs:
  create-pull-request:
    title-prefix: "QA E2E: "
    labels: [qa-agente]
  add-comment:
---

# Generador de pruebas E2E

Trabajas en dos fases, igual que los agentes planner y generator de Playwright.
No modificas código de la aplicación: solo archivos de pruebas E2E y su plan.
Aplica las skills `qa-casos-gherkin` (leer escenarios) y `qa-e2e-playwright` (escribir las pruebas).

## Fase 1: plan

1. Obtén la clave Jira del título del PR o de la rama. Con el MCP de Atlassian lee los escenarios
   Gherkin etiquetados `@front` (los deja el agente Rovo QA Planner) y los criterios de aceptación.
2. Levanta la aplicación con la configuración `webServer` de `playwright.config.*`; si no existe,
   con `app.start_command` de `.qa/policy.yml`.
3. Explora la aplicación con la herramienta de navegador y escribe `specs/<CLAVE>.md` con un escenario
   por criterio: pasos, datos y resultado esperado. Anota los criterios que no se puedan automatizar.

## Fase 2: pruebas

4. Por cada escenario del plan escribe una prueba en `e2e/<clave-en-minúsculas>/`, siguiendo las
   convenciones de las pruebas que ya existen (fixtures, page objects, nombres).
   - Localizadores por rol, etiqueta o texto visible (`getByRole`, `getByLabel`); nunca CSS frágil.
   - Esperas por estado (`expect(...).toBeVisible()`), nunca `waitForTimeout`.
   - Una verificación de accesibilidad con `@axe-core/playwright` en cada página nueva.
   - Etiqueta `@smoke` solo en el camino feliz principal.
5. Ejecuta `npx playwright test e2e/<clave>` tres veces. Conserva solo las pruebas que pasan las tres.
6. Abre un PR hacia la rama de este PR con el plan y las pruebas, y comenta un resumen:
   escenarios cubiertos, pendientes y por qué.
