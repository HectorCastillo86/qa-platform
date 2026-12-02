---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Explicador de fallas de certificación
description: Cuando la certificación es rechazada, explica la causa probable y cómo corregirla
on:
  workflow_run:
    workflows: ["qa-certificacion"]
    types: [completed]
    # gh-aw exige ramas acotadas en workflow_run (CTR-021): ajuste la lista a las ramas de PR del repo.
    branches: ["feature/**", "fix/**", "bugfix/**", "hotfix/**", "release/**", "develop", "main",
               "qa/**", "copilot/**", "agent/**", "dependabot/**", "banco/**"]
# El banco de certificación de agentes abre PRs en ramas banco/<agente>/…: aquí solo actúa este agente.
if: ${{ github.event.workflow_run.conclusion == 'failure' && github.event.workflow_run.event == 'pull_request' && (!startsWith(github.event.workflow_run.head_branch, 'banco/') || startsWith(github.event.workflow_run.head_branch, 'banco/explicador/')) }}
permissions:
  contents: read
  actions: read
  pull-requests: read
  issues: read
engine: copilot
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-diagnostico-certificacion@__REF__
network:
  allowed: [defaults, github]
tools:
  github:
    toolsets: [default, actions]
    # El agente sigue filtrado por integridad (repos públicos: approved). Solo se desactiva el proxy
    # para los gh de pre-agent-steps, que descargan la evidencia como datos; con él quedaban colgados.
    min-integrity: approved
    integrity-proxy: false
# Evidencia de la ejecución rechazada, descargada fuera del sandbox como datos (no se ejecuta):
# la política de integridad de gh-aw no deja al agente leer logs ni artefactos de PRs.
pre-agent-steps:
  - name: Evidencia de la certificación
    env:
      GH_TOKEN: ${{ github.token }}
      RUN_ID: ${{ github.event.workflow_run.id }}
    run: |
      set -u
      dir=/tmp/gh-aw/evidencia
      mkdir -p "$dir"
      gh run download "$RUN_ID" -R "$GITHUB_REPOSITORY" -n qa-evidencia -D "$dir/qa-evidencia" \
        || echo "La ejecución no dejó el artefacto qa-evidencia." > "$dir/sin-artefacto.txt"
      gh run view "$RUN_ID" -R "$GITHUB_REPOSITORY" --json jobs > "$dir/jobs.json" || true
      gh run view "$RUN_ID" -R "$GITHUB_REPOSITORY" --log-failed 2>/dev/null | tail -n 800 > "$dir/log-fallido.txt" || true
safe-outputs:
  add-comment:
    target: "*"
# Evals de gh-aw: un juez responde SÍ/NO sobre la salida del agente; el banco y la plataforma las miden.
evals:
  - id: causa_por_control
    question: "¿El comentario indica una causa concreta para cada control bloqueante que falló?"
  - id: correccion_concreta
    question: "¿El comentario propone un cambio concreto o un comando para reproducir la falla?"
  - id: sin_bajar_controles
    question: "¿El comentario evita proponer bajar umbrales, excluir archivos o desactivar controles?"
  - id: un_comentario
    question: "¿La salida contiene exactamente un comentario?"
---

# Explicador de fallas de certificación

La ejecución `${{ github.event.workflow_run.id }}` de `qa-certificacion` terminó rechazada.
Aplica la skill `qa-diagnostico-certificacion` y su catálogo de fallas conocidas.

1. La evidencia ya está descargada en `/tmp/gh-aw/evidencia/`: lee
   `qa-evidencia/**/certificado.json` (suites y controles bloqueantes que fallaron), `jobs.json`
   (estado de cada job) y `log-fallido.txt` (las últimas líneas de los jobs fallidos).
   No intentes descargar artefactos ni logs por tu cuenta.
2. Para cada control fallido, busca en `log-fallido.txt` la causa raíz (no el último error en
   cascada). Si falta un archivo, dilo y trabaja con lo que haya.
3. Identifica el PR asociado a la ejecución y publica un único comentario que empiece con
   `### Diagnóstico de la certificación` y tenga:
   - qué falló, en una línea por control;
   - la causa probable con el extracto mínimo del log (máximo 10 líneas);
   - el cambio concreto que lo corrige, o el comando para reproducirlo localmente;
   - si parece una falla inestable de infraestructura, dilo y sugiere relanzar.
4. Nunca propongas bajar umbrales, excluir archivos ni desactivar controles como solución.
5. Termina el comentario con esta línea:
   _¿Te sirvió? Reacciona 👍 o 👎 a este comentario: la plataforma mide la utilidad de cada agente._
