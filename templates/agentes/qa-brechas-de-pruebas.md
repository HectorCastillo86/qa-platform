---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Agente de brechas de pruebas
description: Escribe pruebas para líneas nuevas sin cubrir y criterios de aceptación sin prueba
on:
  pull_request:
    types: [opened, synchronize]
permissions:
  contents: read
  pull-requests: read
  actions: read
engine: copilot
# Skills de qa-platform; gh aw compile fija la referencia a un commit.
skills:
  - __ORG__/qa-platform/skills/qa-pruebas-java@__REF__
  - __ORG__/qa-platform/skills/qa-pruebas-python@__REF__
  - __ORG__/qa-platform/skills/qa-pruebas-angular@__REF__
  - __ORG__/qa-platform/skills/qa-pruebas-mutacion@__REF__
  - __ORG__/qa-platform/skills/qa-casos-gherkin@__REF__
network:
  allowed: [defaults, github, "mcp.atlassian.com"]
tools:
  github:
    toolsets: [default]
  edit:
  bash: true
mcp-servers:
  atlassian:
    url: "https://mcp.atlassian.com/v1/mcp"
    headers:
      Authorization: "Basic ${{ secrets.ROVO_MCP_TOKEN }}"
safe-outputs:
  create-pull-request:
    title-prefix: "QA: "
    labels: [qa-agente]
  add-comment:
---

# Agente de brechas de pruebas

Eres un ingeniero de QA que completa las pruebas de este pull request. No cambias código de producción.

Aplica la skill de pruebas del stack de cada archivo (`qa-pruebas-java`, `qa-pruebas-python` o
`qa-pruebas-angular`), `qa-pruebas-mutacion` para que cada prueba detecte cambios en la lógica y
`qa-casos-gherkin` para leer los criterios de aceptación.

1. Obtén la clave Jira del título del PR o del nombre de la rama (formato `ABC-123`).
   Con el servidor MCP de Atlassian lee la historia: descripción, criterios de aceptación
   y casos Gherkin vinculados. Si no hay clave, trabaja solo con el diff.
2. Espera a que termine el job `cobertura` de la ejecución `qa-certificacion` de este commit y
   descarga el artefacto `qa-result-cobertura`. Lee `cobertura/diff-cover.json`: son las líneas
   nuevas sin cubrir.
3. Escribe pruebas, siguiendo las convenciones y frameworks que ya usa el repo, para:
   - cada línea nueva sin cubrir que tenga lógica (ignora getters, DTO y configuración);
   - cada criterio de aceptación que no tenga una prueba que lo verifique.
   Usa nombres de prueba en el idioma del repo que describan el comportamiento.
4. Ejecuta las pruebas tres veces con el comando del stack. Descarta cualquier prueba que falle
   o sea inestable. Nunca debilites una aserción para que pase.
5. Cada prueba nueva debe fallar si se rompe la lógica que cubre: la suite de mutación del PR
   mide exactamente eso. Prefiere aserciones sobre valores concretos y casos límite a verificar
   solo que «no lanza excepción».
6. Si quedan pruebas útiles, abre un pull request hacia la rama de este PR con el título
   `pruebas para <CLAVE>`.
7. Comenta en el PR un resumen breve: criterios cubiertos, criterios pendientes y riesgos
   que no se pudieron probar automáticamente.
