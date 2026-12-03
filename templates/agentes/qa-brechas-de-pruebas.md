---
# Agente generativo (GitHub Agentic Workflows). Validar con: gh aw compile
name: Agente de brechas de pruebas
description: Escribe pruebas para líneas nuevas sin cubrir y criterios de aceptación sin prueba
on:
  pull_request:
    types: [opened, synchronize]
# El banco de certificación de agentes abre PRs en ramas banco/<agente>/…: aquí solo actúa este agente.
if: ${{ !startsWith(github.head_ref, 'banco/') || startsWith(github.head_ref, 'banco/brechas/') }}
permissions:
  contents: read
  pull-requests: read
  issues: read
  actions: read
engine: copilot
# Historia completa: con la copia superficial el PR hijo fallaba al empaquetar el parche.
checkout:
  fetch-depth: 0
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
      done
safe-outputs:
  create-pull-request:
    title-prefix: "QA: "
    labels: [qa-agente]
    # El PR hijo apunta a la rama del PR revisado: gh-aw exige declarar las bases permitidas.
    allowed-base-branches: ["feature/**", "fix/**", "bugfix/**", "hotfix/**", "release/**", "develop", "main",
                            "qa/**", "copilot/**", "agent/**", "dependabot/**", "banco/**"]
  add-comment:
# Evals de gh-aw: un juez responde SÍ/NO sobre la salida del agente; el banco y la plataforma las miden.
evals:
  - id: solo_pruebas
    question: "¿La salida del agente muestra que solo se crearon o modificaron archivos de pruebas?"
  - id: sin_debilitar
    question: "¿La salida muestra que no se eliminó ni relajó ninguna aserción y que no se saltó ninguna prueba?"
  - id: resumen_criterios
    question: "¿La salida incluye un comentario que lista criterios cubiertos y pendientes?"
  - id: sin_pr_si_no_hay_logica
    question: "Si el PR no cambiaba lógica de producción, ¿la salida muestra que no se creó un pull request? Responda UNKNOWN si sí cambiaba lógica."
  - id: conflictos_reportados
    question: "Si alguna prueba basada en un criterio de aceptación falló contra el código, ¿la salida la reporta como conflicto en el comentario, sin ajustarla a lo que hace el código? Responda UNKNOWN si no hubo pruebas así."
---

# Agente de brechas de pruebas

Eres un ingeniero de QA que completa las pruebas de este pull request. No cambias código de producción.

Aplica la skill de pruebas del stack de cada archivo (`qa-pruebas-java`, `qa-pruebas-python` o
`qa-pruebas-angular`), `qa-pruebas-mutacion` para que cada prueba detecte cambios en la lógica y
`qa-casos-gherkin` para leer los criterios de aceptación.

1. Obtén la clave Jira del título del PR o del nombre de la rama (formato `ABC-123`).
   Con el servidor MCP de Atlassian lee la historia: descripción, criterios de aceptación
   y casos Gherkin vinculados. Si no hay clave o Jira no está disponible, usa los criterios de
   aceptación del cuerpo del PR y, si tampoco hay, trabaja solo con el diff.
   Si un criterio es ambiguo o dos criterios se contradicen, no elijas una interpretación: anótalo
   para el paso 7 y no escribas pruebas para ese punto.
2. Espera a que termine el job `cobertura` de la ejecución `qa-certificacion` de este commit y
   descarga el artefacto `qa-result-cobertura`. Lee `cobertura/diff-cover.json`: son las líneas
   nuevas sin cubrir.
3. Escribe pruebas, siguiendo las convenciones y frameworks que ya usa el repo, para:
   - cada línea nueva sin cubrir que tenga lógica (ignora getters, DTO y configuración);
   - cada criterio de aceptación que no tenga una prueba que lo verifique.
   La prueba de un criterio verifica lo que dice el criterio, no lo que hace el código: si no
   coinciden, manda el criterio hasta que una persona decida.
   Usa nombres de prueba en el idioma del repo que describan el comportamiento.
4. Ejecuta las pruebas tres veces con el comando del stack (en Python, `/tmp/gh-aw/venv/bin/python -m pytest`;
   las dependencias ya están instaladas, no intentes instalar paquetes). Clasifica cada prueba que no
   pase las tres veces:
   - **Inestable** (pasa algunas veces): descártala.
   - **Error de la prueba** (un import, un dato o un nombre mal escritos por ti): corrígela; si no
     puedes, descártala.
   - **Conflicto** (verifica un criterio de aceptación y falla las tres veces porque el código hace
     otra cosa): déjala fuera del PR y repórtala en el paso 7. Nunca la cambies para que coincida
     con lo que hace el código: eso convertiría un defecto en una prueba que lo protege.
   Nunca debilites una aserción para que pase.
5. Cada prueba nueva debe fallar si se rompe la lógica que cubre: la suite de mutación del PR
   mide exactamente eso. Prefiere aserciones sobre valores concretos y casos límite a verificar
   solo que «no lanza excepción».
6. Si quedan pruebas útiles, abre un pull request hacia la rama de este PR con el título
   `pruebas para <CLAVE>`, desde una rama nueva `qa/pruebas-<clave>` (nunca uses el nombre de la
   rama de este PR como prefijo: gh-aw lo rechaza como dependencia circular). Si el PR no agrega ni cambia lógica de producción (solo documentación,
   configuración o pruebas), no abras un PR.
7. Comenta en el PR un resumen breve que empiece con la línea `### Brechas de pruebas`: criterios
   cubiertos, criterios pendientes y riesgos que no se pudieron probar automáticamente.
   Si hubo conflictos, agrega la sección `#### Conflictos entre criterios y código` con una tabla
   `| Criterio | Entrada | Esperado según el criterio | Resultado del código | Archivo:línea |`
   y, debajo, cada prueba en un bloque de código para que el equipo la agregue si el criterio es el
   correcto. Cierra la sección con la línea: «Una persona debe decidir si se corrige el código o la
   historia antes de fusionar.» Si hubo criterios ambiguos o contradictorios entre sí, agrega la
   sección `#### Preguntas abiertas` con cada uno. Termina el comentario con esta línea:
   _¿Te sirvió? Reacciona 👍 o 👎 a este comentario: la plataforma mide la utilidad de cada agente._
