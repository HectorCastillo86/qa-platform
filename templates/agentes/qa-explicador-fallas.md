---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Explicador de fallas de certificación
description: Cuando la certificación es rechazada, explica la causa probable y cómo corregirla
on:
  workflow_run:
    workflows: ["qa-certificacion"]
    types: [completed]
if: ${{ github.event.workflow_run.conclusion == 'failure' && github.event.workflow_run.event == 'pull_request' }}
permissions:
  contents: read
  actions: read
  pull-requests: read
engine: copilot
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-diagnostico-certificacion@__REF__
network:
  allowed: [defaults, github]
tools:
  github:
    toolsets: [default, actions]
safe-outputs:
  add-comment:
    target: "*"
---

# Explicador de fallas de certificación

La ejecución `${{ github.event.workflow_run.id }}` de `qa-certificacion` terminó rechazada.
Aplica la skill `qa-diagnostico-certificacion` y su catálogo de fallas conocidas.

1. Descarga el artefacto `qa-evidencia` y lee `certificado.json`: lista las suites y los
   controles bloqueantes que fallaron.
2. Para cada control fallido, lee el log del job correspondiente y encuentra la causa raíz
   (no el último error en cascada).
3. Identifica el PR asociado a la ejecución y publica un único comentario con:
   - qué falló, en una línea por control;
   - la causa probable con el extracto mínimo del log (máximo 10 líneas);
   - el cambio concreto que lo corrige, o el comando para reproducirlo localmente;
   - si parece una falla inestable de infraestructura, dilo y sugiere relanzar.
