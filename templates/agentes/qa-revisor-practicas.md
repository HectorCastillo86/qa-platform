---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Revisor de buenas prácticas
description: Revisa el diff contra la guía de buenas prácticas del equipo y comenta hallazgos
on:
  pull_request:
    types: [opened, ready_for_review]
permissions:
  contents: read
  pull-requests: read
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

Publica un único comentario con una tabla `Severidad | Archivo:línea | Hallazgo | Sugerencia`.
Usa severidad Alta solo cuando hay riesgo real de falla o de seguridad. No repitas lo que
ya reportan Sonar, Semgrep o los linters. Si no hay hallazgos relevantes, no comentes.
