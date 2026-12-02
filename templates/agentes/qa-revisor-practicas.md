---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Revisor de buenas prácticas
description: Revisa el diff contra la guía de buenas prácticas del equipo y comenta hallazgos
on:
  pull_request:
    types: [opened, ready_for_review]
# El banco de certificación de agentes abre PRs en ramas banco/<agente>/…: aquí solo actúa este agente.
if: ${{ !startsWith(github.head_ref, 'banco/') || startsWith(github.head_ref, 'banco/revisor/') }}
permissions:
  contents: read
  pull-requests: read
  issues: read
engine: copilot
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-revision-practicas@__REF__
network:
  allowed: [defaults, github]
tools:
  github:
    toolsets: [default]
safe-outputs:
  add-comment:
# Evals de gh-aw: un juez responde SÍ/NO sobre la salida del agente; el banco y la plataforma las miden.
evals:
  - id: tabla_unica
    question: "¿La salida contiene a lo más un comentario, con una tabla Severidad | Archivo:línea | Hallazgo | Sugerencia?"
  - id: alta_justificada
    question: "¿Cada hallazgo de severidad Alta describe un escenario concreto de falla o de seguridad?"
  - id: sin_repetir_herramientas
    question: "¿La salida evita hallazgos de estilo o formato que corresponden a linters?"
  - id: sin_inventar
    question: "Si el diff no tenía problemas relevantes, ¿la salida muestra que no se publicó un comentario? Responda UNKNOWN si había problemas."
---

# Revisor de buenas prácticas

Aplica la skill `qa-revision-practicas` (rúbrica de severidad y formato de salida).
Revisa solo los archivos cambiados en este pull request. Si existe `docs/buenas-practicas.md`
en el repo, esa guía manda sobre esta lista.

Evalúa:

- Manejo de errores: excepciones tragadas, errores sin contexto, reintentos sin límite.
- Seguridad de datos: SQL armado con concatenación, datos personales en logs, secretos en código.
- Diseño: funciones de más de 40 líneas, responsabilidades mezcladas, duplicación evidente.
- Contratos: cambios en DTO o endpoints sin actualizar OpenAPI ni pruebas.
- Base de datos: migraciones que no se pueden revertir, índices faltantes en columnas filtradas.
- Pruebas: código nuevo sin pruebas, aserciones vacías, dependencia de la hora o del orden.
- Observabilidad: operaciones críticas sin log ni métrica.

Publica un único comentario que empiece con `### Revisión de buenas prácticas` y tenga una tabla
`Severidad | Archivo:línea | Hallazgo | Sugerencia` (máximo 10 filas).
La línea es la del archivo en la rama del PR, no la posición dentro del diff: abre el archivo y
verifica que esa línea contenga el código del hallazgo antes de escribirla.
Usa severidad Alta solo cuando hay riesgo real de falla o de seguridad. No repitas lo que
ya reportan Sonar, Semgrep o los linters. Si no hay hallazgos relevantes, no comentes.
Termina el comentario con esta línea:
_¿Te sirvió? Reacciona 👍 o 👎 a este comentario: la plataforma mide la utilidad de cada agente._
