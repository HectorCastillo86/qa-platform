# Pruebas unitarias en el pipeline

Este documento reúne todo lo referente a pruebas unitarias en GitHub Actions: cómo corren hoy en el
perfil completo, el perfil `unitarias` (solo pruebas unitarias, cobertura y mutación), cómo hacer que la
mutación corra en cada PR y cómo sumarlas a un workflow que el aplicativo ya tiene. Para medir lo mismo
en el equipo del desarrollador, ver «Validación local» en el README.

## 1. Cómo corren hoy (perfil completo)

El workflow `qa-certificacion` del aplicativo (`.github/workflows/qa.yml`) tiene cuatro jobs. Los que
tocan pruebas unitarias son estos:

| Job | Workflow de la plataforma | Qué hace con las pruebas unitarias |
|---|---|---|
| `plan` | `plan.yml` | Detecta los stacks (Java, Python, Angular…), los archivos cambiados y el riesgo del cambio (0 a 100) |
| `cobertura` | `coverage-gate.yml` | Corre el comando `coverage` de cada stack, registra las pruebas inestables, normaliza los reportes y aplica los umbrales de la rama |
| `suites` → `mutacion` | `suite.yml` | Muta las líneas cambiadas y corre las pruebas por cada mutante; solo si el riesgo es medio o alto |
| `certificar` | `certify.yml` | Junta los resultados y publica el veredicto (check `certificar / veredicto`) |

Paso a paso del job `cobertura`:

1. Descarga `qa-platform` en la versión del aplicativo (`v2`) e instala el CLI `qa` y el toolchain de cada stack.
2. `qa exec-stack --kind coverage`: corre las pruebas con la herramienta nativa (Java: Maven/Gradle con
   JaCoCo, que se inyecta si el `pom.xml` no lo trae; Python: pytest-cov; Angular: Vitest, Karma o Jest).
   Las pruebas que fallan se reintentan hasta 2 veces; las que pasan al reintentar quedan como inestables.
3. En un PR descarga la línea base de cobertura de la rama destino (artefacto `qa-coverage-baseline`).
4. `qa coverage collect` normaliza JaCoCo, LCOV, Cobertura o `go cover` a un único reporte, aplicando
   `coverage.exclude`.
5. `qa coverage gate` calcula por stack la cobertura global y la del código nuevo (`diff-cover` contra la
   rama destino) y aplica la regla más exigente entre la rama origen y la destino.
6. En un push a una rama protegida publica la nueva línea base.

Umbrales por defecto para Java y Python (Angular exige 5 puntos menos en `main`, `release/*` y `develop`):

| Rama | Global | Código nuevo |
|---|---|---|
| `main` / `master` | 85 % | 90 % |
| `release/*` | 80 % | 85 % |
| `hotfix/*` | no baja | 80 % |
| `develop` | 75 % | 80 % |
| `feature/*` y otras | informativa | 80 % |

La mutación (`suite.yml`, job `mutacion`) usa PIT en Java, Stryker en Angular/JS/TS y el mutador de la
plataforma en Python, solo sobre las líneas cambiadas. Mínimo 60 % y, por defecto, solo informa
(`mutation.blocking: false`). Corre cuando el riesgo del PR es medio o alto (30 puntos o más: tamaño del
cambio, rutas críticas, código sin pruebas, esquema de BD, archivos con historial de correcciones).

Dónde se ve el resultado:

- **Checks del PR:** `cobertura / gate`, `suites (mutacion) / mutacion` y `certificar / veredicto`.
- **Resumen de la ejecución:** tabla de controles y el detalle de líneas nuevas sin cubrir.
- **Comentario del PR:** veredicto, cobertura por stack y puntaje de mutación.
- **Artefactos:** `qa-result-cobertura`, `qa-result-mutacion`, `qa-mutacion-reporte` (HTML de PIT o
  Stryker) y `qa-evidencia`.

## 2. Perfil «unitarias»: solo pruebas unitarias

`templates/qa-unitarias.yml` es un `qa.yml` reducido: `plan`, `cobertura`, `mutacion` y `certificar`.
No corre API, servicios, front, BD, seguridad, prácticas ni rendimiento. Sirve para empezar con un
aplicativo, para librerías sin aplicación desplegable o para equipos que solo adoptan esta parte.

Diferencias con el perfil completo:

| | Perfil completo | Perfil `unitarias` |
|---|---|---|
| Cobertura global y de código nuevo | En cada PR y push | Igual |
| Mutación | PR con riesgo medio o alto | **En cada PR**, cualquiera sea el riesgo |
| Seguridad, prácticas y demás suites | Según el plan | No corren |
| Suites obligatorias del veredicto | `plan`, `cobertura`, `seguridad`, `practicas` + las planificadas | `plan`, `cobertura` y, en PR, `mutacion` |
| Check que exige la regla de rama | `certificar / veredicto` | El mismo |

El nombre del workflow sigue siendo `qa-certificacion`: la regla de rama, el tablero, el relevo de Jira y
los agentes que reaccionan a la certificación funcionan igual. Las suites obligatorias del perfil están en
`certification.perfiles` de la política central y un repo no puede cambiarlas desde su `.qa/policy.yml`.

Cómo instalarlo:

- **Aplicativo nuevo:** en `qa-platform`, **Actions → action-factory → Run workflow** con
  `perfil: unitarias`.
- **Aplicativo que ya tiene el perfil completo:** reemplazar `.github/workflows/qa.yml` por el contenido
  de `templates/qa-unitarias.yml` cambiando `__ORG__` y `__REF__`. El cambio lo aprueban los líderes QA
  (CODEOWNERS).
- **Volver al perfil completo:** el mismo reemplazo con `templates/qa.yml`.

Límite: sin la suite `practicas` no corre el guardián que detecta aserciones eliminadas y pruebas
desactivadas en el diff. La mutación en cada PR compensa en parte: una prueba sin aserciones deja vivos
los mutantes.

## 3. Mutación en cada PR con el perfil completo

En el perfil completo, la mutación depende del riesgo. Para que corra en todos los PR del aplicativo,
agregue en su `.qa/policy.yml`:

```yaml
suites:
  mutacion:
    min_risk: bajo
```

Es un cambio que exige más, así que la fiscalización lo acepta. Para que además bloquee el PR cuando el
puntaje queda bajo el mínimo:

```yaml
mutation:
  blocking: true
  min_score: 70        # opcional: solo puede subir el mínimo central (60)
```

Costo: la mutación incremental suele tomar de 1 a 10 minutos por PR (tope de 45 minutos).

## 4. Sumar las pruebas unitarias a un workflow que ya existe

Si el aplicativo ya tiene su propio workflow (build, despliegue), no hace falta un archivo aparte: copie los
cuatro jobs de `templates/qa-unitarias.yml` en ese workflow, reemplace `__ORG__` y `__REF__`, y agregue al
workflow los permisos `contents: read`, `actions: read` y `pull-requests: write`.

```yaml
jobs:
  build:                      # job existente del aplicativo
    ...

  plan:                       # desde aquí, copiado de templates/qa-unitarias.yml
    uses: acme/qa-platform/.github/workflows/plan.yml@v2
    ...
  cobertura:
    needs: plan
    ...
  mutacion:
    needs: plan
    ...
  certificar:
    needs: [plan, cobertura, mutacion]
    if: always()
    ...
```

Tenga en cuenta:

- **Nombre del check:** mientras el job se llame `certificar`, el check es `certificar / veredicto` y sirve
  la regla de rama de la plataforma.
- **Agentes:** el Explicador y el Reparador reaccionan al workflow llamado `qa-certificacion`. Si el
  workflow del aplicativo tiene otro nombre, esos agentes no se activan: renómbrelo o use el archivo aparte.
- **Disparadores:** el workflow debe correr en `pull_request` (para el código nuevo y la mutación) y en
  `push` a las ramas protegidas (para la línea base de cobertura).
- **Orden:** si quiere que la certificación espere al build, agregue `build` en el `needs` de `plan`.
- **Jenkins u otro CI fuera de GitHub:** se puede ejecutar el mismo CLI en un paso del pipeline con
  `scripts/qa-local.sh` (ver «Validación local» en el README), pero el veredicto oficial, el comentario del
  PR y la regla de rama dependen de GitHub Actions.
