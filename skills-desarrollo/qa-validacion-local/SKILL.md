---
name: qa-validacion-local
description: Mide en el equipo del desarrollador la cobertura y el puntaje de mutación de la rama actual con las mismas reglas del pipeline de certificación, y guía qué pruebas faltan. Úsala antes de hacer push o abrir un PR, o cuando pregunten cuánta cobertura tiene el código nuevo, si el PR pasará la cobertura o qué mutantes sobreviven.
---

# Validación local de cobertura y mutación

El pipeline del PR (`qa-certificacion`) mide la cobertura y la mutación del código nuevo con la política
central de `qa-platform` más el `.qa/policy.yml` del repo. El script `scripts/qa-local.sh` de
`qa-platform` ejecuta esos mismos pasos en local y deja el resultado en `.qa-local/` del repo. El
pipeline sigue siendo la fuente oficial: esto sirve para llegar al PR sin sorpresas.

## Antes de ejecutar

1. **Copia de `qa-platform` en la misma versión que usa el repo.** La versión está en
   `.github/workflows/qa.yml` (`uses: <org>/qa-platform/.github/workflows/...@v2`). Busca la copia en
   `$QA_PLATFORM_DIR` o en `../qa-platform`. Si no existe, pide permiso al desarrollador y clónala:
   `git clone --branch v2 https://github.com/<org>/qa-platform.git ../qa-platform`.
   Si ya existe, confirma que está en esa versión (`git -C ../qa-platform describe --tags`).
2. **Cambios con commit.** El «código nuevo» se calcula con los commits de la rama contra
   `origin/<rama destino>`, igual que en el PR. Si hay cambios sin commit, avísalo: las pruebas los
   ejecutan, pero no cuentan como código nuevo.
3. **Rama destino.** La del PR (normalmente `main` o `develop`). Los umbrales dependen de ella.
4. **Herramientas del stack instaladas:** JDK y Maven/Gradle, Node, Python, Go, .NET o PHP, según el repo.
   - Python: entorno virtual activo (o proyecto con `uv.lock` / `poetry.lock`); el script se detiene si no.
   - Mutación Java: `pitest-maven` en el `pom.xml` (o `info.solidsoft.pitest` en Gradle).
   - Mutación Angular/JS/TS: `stryker.config.*` versionado (`npx stryker init`).
   Si falta la configuración de mutación, el script lo indica y la cobertura se mide igual.

## Ejecutar

Desde cualquier carpeta del repositorio del aplicativo:

```bash
bash ../qa-platform/scripts/qa-local.sh --base main             # cobertura y mutación
bash ../qa-platform/scripts/qa-local.sh --base main --solo cobertura
bash ../qa-platform/scripts/qa-local.sh --base main --solo mutacion
bash ../qa-platform/scripts/qa-local.sh --base main --completa  # mutación de todo el código (lenta)
```

La primera vez prepara el CLI `qa` en `~/.cache/qa-local/venv` (no toca el Python del proyecto).
Termina con un resumen en consola y sale con 1 si un control bloqueante falla, igual que el veredicto.
La mutación incremental se limita a las líneas cambiadas y suele tardar de 1 a 10 minutos.

## Leer el resultado

- Consola, sección «Validación local de QA»: cada control con `OK`, `FALLA`, `AVISO` u `OMITE`,
  el valor medido y la meta (`meta >= 90 %; reglas: main`).
- `.qa-local/local-summary.json`: cobertura global y de código nuevo por stack, y puntaje de mutación
  con detectados y sobrevivientes.
- `.qa-local/cobertura/diff-cover.md`: cada archivo cambiado con sus líneas nuevas sin cubrir.
- Reportes HTML que lista el resumen: JaCoCo, PIT (`target/pit-reports/index.html`) y Stryker
  (`reports/mutation/mutation.html`). En Python, cada mutante está en
  `.qa-local/mutacion/python-mutants.json`.

Cómo interpretarlo:

| Control | Qué mide | Si falla |
|---|---|---|
| Cobertura de código nuevo | Líneas agregadas o cambiadas en la rama que ejecuta alguna prueba | Bloquea el PR: faltan pruebas del cambio |
| Cobertura global | Todo el código del stack | Bloquea según el modo de la rama; en código heredado puede venir de antes |
| Puntaje de mutación | Mutantes detectados sobre las líneas cambiadas | Advertencia mientras `mutation.blocking` sea `false`; indica pruebas que ejecutan sin verificar |

`s/d` en código nuevo significa que la rama no cambia líneas medibles de ese stack. La regla
`no-decrease` (por ejemplo en `hotfix/*`) necesita la línea base que guarda el pipeline; en local
aparece sin dato y solo el PR la evalúa.

## Cerrar las brechas

1. **Cobertura de código nuevo:** abre `diff-cover.md`, toma las líneas sin cubrir y escribe pruebas
   del comportamiento (no de la implementación). Sigue la skill del stack: `qa-pruebas-java`,
   `qa-pruebas-python` o `qa-pruebas-angular`.
2. **Mutantes sobrevivientes:** sigue `qa-pruebas-mutacion`: una prueba que falle con el mutante y pase
   con el código original. Empieza por las rutas críticas (`risk.critical_paths`).
3. Vuelve a ejecutar solo la suite afectada (`--solo cobertura` o `--solo mutacion`) hasta que pase.
4. Resume al desarrollador en una tabla: control, valor, meta y estado; luego las pruebas agregadas.

## Prohibido

- Bajar umbrales o agregar exclusiones en `.qa/policy.yml` para que pase. La política del repo solo
  puede exigir más, y los cambios en `.qa/` los aprueban los líderes QA.
- Excluir código con lógica, desactivar pruebas o borrar aserciones (el pipeline detecta las pruebas
  desactivadas y las aserciones eliminadas).
- Pruebas sin aserciones o con aserciones genéricas (`assertNotNull`, `toBeTruthy`) para subir números.
- Versionar `.qa-local/`: el script lo agrega a `.git/info/exclude`.

## Límites

- Mide cobertura y mutación. Las otras suites del PR (API, base de datos, seguridad, rendimiento,
  prácticas) solo corren en el pipeline.
- Las excepciones aprobadas (etiquetas del PR o Jira) no se aplican en local.
- En local las dependencias se descargan con la configuración del equipo (por ejemplo, el
  `settings.xml` de Maven con el repositorio interno). El pipeline corre en runners de GitHub, así que
  un build que solo funciona dentro de la red del banco puede pasar en local y fallar en el PR.
