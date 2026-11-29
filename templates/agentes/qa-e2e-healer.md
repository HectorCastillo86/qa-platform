---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
# Replica el rol healer de Playwright Test Agents con una regla dura: solo repara localizadores y esperas.
name: Reparador de pruebas E2E
description: Cuando fallan E2E por cambios de UI, repara localizadores y esperas sin tocar aserciones
on:
  workflow_run:
    workflows: ["qa-certificacion"]
    types: [completed]
if: ${{ github.event.workflow_run.conclusion == 'failure' && github.event.workflow_run.event == 'pull_request' }}
permissions:
  contents: read
  actions: read
  pull-requests: read
engine: claude
network:
  allowed: [defaults, github, node]
tools:
  github:
    toolsets: [default, actions]
  playwright:
    allowed_domains: ["localhost", "127.0.0.1"]
  edit:
  bash: true
safe-outputs:
  create-pull-request:
    title-prefix: "QA reparación E2E: "
    labels: [qa-agente]
  add-comment:
    target: "*"
---

# Reparador de pruebas E2E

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
6. Comenta en el PR: qué reparaste, qué fallas parecen defectos reales y la evidencia (captura o log).
