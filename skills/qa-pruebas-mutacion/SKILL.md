---
name: qa-pruebas-mutacion
description: Lee el reporte de mutación de la plataforma (PIT, Stryker o el mutador Python) y escribe las pruebas que detectan los mutantes sobrevivientes. Úsala cuando la suite de mutación del PR reporta un puntaje bajo o mutantes vivos.
---

# Pruebas de mutación: detectar mutantes sobrevivientes

Un mutante sobreviviente es un cambio en el código (por ejemplo `<=` por `<`) que ninguna prueba
detecta. La plataforma muta solo las líneas cambiadas del PR.

## Dónde están los resultados

- Artefacto `qa-result-mutacion` de la ejecución `qa-certificacion`: `summary.json` con el puntaje
  por stack sobre las líneas cambiadas.
- Java: `target/pit-reports/mutations.xml` (estado `SURVIVED` o `NO_COVERAGE`).
- Angular/JS: `reports/mutation/mutation.json` (estado `Survived` o `NoCoverage`).
- Python: `python-mutants.json` del mutador de la plataforma, dentro del mismo artefacto.

## Procedimiento

1. Agrupa los sobrevivientes por archivo y método. Empieza por rutas críticas de la política
   (`risk.critical_paths`).
2. Para cada mutante, identifica qué comportamiento quedaría sin verificar y escribe **una prueba
   que falle con el mutante y pase con el código original**:

| Mutador | Ejemplo | Prueba que lo detecta |
|---|---|---|
| Límite condicional | `cuotas <= 3` → `cuotas < 3` | Caso exacto en el límite: 3 cuotas sin interés |
| Condición negada | `if (valido)` → `if (!valido)` | Un caso válido y uno inválido con resultados distintos |
| Matemático | `monto * tasa` → `monto / tasa` | Valor esperado exacto, no solo «mayor que 0» |
| Valor de retorno | `return total` → `return 0` | Aserción sobre el valor devuelto |
| Llamada eliminada | se quita `repo.guardar(x)` | Verificar el efecto: leer de la base después |
| Incremento | `i++` → `i--` | Verificar cantidad y orden del resultado |

3. `NO_COVERAGE` significa que ninguna prueba ejecuta la línea: primero cubre la línea, después
   verifica el resultado.
4. Si un mutante es equivalente (no cambia ningún comportamiento observable), no lo fuerces:
   menciónalo en el PR con el motivo.

## Verificación

Vuelve a correr la mutación solo sobre las clases tocadas:

```bash
mvn -q org.pitest:pitest-maven:mutationCoverage -DtargetClasses=cl.acme.pagos.cuotas.*   # solo local
npx stryker run --mutate "src/app/pagos/**/*.ts"
```

En el `pom.xml` del repo no se fijan `targetClasses` ni `targetTests`: la plataforma los calcula
desde el diff.

## Prohibido

- Aserciones genéricas para «subir el puntaje» (`isNotNull`, `toBeTruthy`).
- Excluir clases o mutadores de la configuración para mejorar el puntaje.
