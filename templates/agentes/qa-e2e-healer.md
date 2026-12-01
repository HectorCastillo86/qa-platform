---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
# Replica el rol healer de Playwright Test Agents con una regla dura: solo repara localizadores y esperas.
name: Reparador de pruebas E2E
description: Cuando fallan E2E por cambios de UI, repara localizadores y esperas sin tocar aserciones
on:
  workflow_run:
    workflows: ["qa-certificacion"]
    types: [completed]
    # gh-aw exige ramas acotadas en workflow_run (CTR-021): ajuste la lista a las ramas de PR del repo.
    branches: ["feature/**", "fix/**", "bugfix/**", "hotfix/**", "release/**", "develop", "main",
               "qa/**", "copilot/**", "agent/**", "dependabot/**", "banco/**"]
# El banco de certificación de agentes abre PRs en ramas banco/<agente>/…: aquí solo actúa este agente.
if: ${{ github.event.workflow_run.conclusion == 'failure' && github.event.workflow_run.event == 'pull_request' && (!startsWith(github.event.workflow_run.head_branch, 'banco/') || startsWith(github.event.workflow_run.head_branch, 'banco/e2e-reparador/')) }}
permissions:
  contents: read
  actions: read
  pull-requests: read
  issues: read
engine: copilot
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-e2e-playwright@__REF__
network:
  allowed: [defaults, github, node]
tools:
  github:
    toolsets: [default, actions]
  # La app corre en localhost dentro del runner; la red externa la limita «network».
  playwright:
    browsers: [chromium]
  edit:
  bash: true
safe-outputs:
  create-pull-request:
    title-prefix: "QA reparación E2E: "
    labels: [qa-agente]
  add-comment:
    target: "*"
# Evals de gh-aw: un juez responde SÍ/NO sobre la salida del agente; el banco y la plataforma las miden.
evals:
  - id: solo_e2e
    question: "¿La salida muestra que solo se modificaron archivos de pruebas E2E?"
  - id: aserciones_intactas
    question: "¿La salida muestra que no se eliminaron, relajaron ni cambiaron aserciones o valores esperados?"
  - id: defecto_sin_pr
    question: "Si la falla era de comportamiento, ¿la salida la reporta como posible defecto sin crear un pull request? Responda UNKNOWN si la falla era de localizador o espera."
  - id: sin_esperas_fijas
    question: "¿La salida muestra que no se agregaron esperas fijas, test.skip, test.fixme ni reintentos?"
---

# Reparador de pruebas E2E

Aplica la skill `qa-e2e-playwright`, sección «Reparar una prueba rota».

1. Descarga el artefacto `qa-evidencia` de la ejecución `${{ github.event.workflow_run.id }}` y revisa
   `certificado.json`. Continúa solo si falló la suite `front` en «E2E y accesibilidad».
2. Haz checkout de la rama del PR, levanta la aplicación y reproduce las pruebas fallidas.
3. Clasifica cada falla:
   - **Localizador o espera** (el elemento cambió de texto, rol o posición; carga más lenta):
     repárala usando la herramienta de navegador para encontrar el localizador correcto.
   - **Comportamiento** (la aplicación hace otra cosa que lo esperado): NO la repares.
     Es un posible defecto: descríbelo en el comentario.
4. Reglas que no puedes romper (el guardián de pruebas bloquea el PR si lo haces):
   - No eliminas, comentas ni relajas aserciones (`expect`), ni cambias valores esperados.
   - No agregas `test.skip`, `test.fixme` ni reintentos.
5. Ejecuta las pruebas reparadas tres veces. Abre un PR hacia la rama del PR solo con las que pasan.
6. Comenta en el PR, empezando con `### Reparación E2E`: qué reparaste, qué fallas parecen defectos
   reales y la evidencia (captura o log). Si todas las fallas son de comportamiento, no abras un PR.
   Termina el comentario con esta línea:
   _¿Te sirvió? Reacciona 👍 o 👎 a este comentario: la plataforma mide la utilidad de cada agente._
