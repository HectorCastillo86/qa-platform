---
name: qa-casos-gherkin
description: Convierte criterios de aceptación de una historia Jira en escenarios Gherkin trazables, con etiquetas de capa (@api, @servicio, @front, @bd) y casos límite. Úsala al planificar pruebas desde una historia o al verificar qué criterios no tienen prueba.
---

# Casos de prueba Gherkin desde criterios de aceptación

## Cuándo usarla

- Al planificar las pruebas de una historia (agente Rovo QA Planner).
- Al buscar criterios de aceptación sin prueba (agentes de brechas y E2E).

## Procedimiento

1. Lee la historia completa: descripción, criterios de aceptación, comentarios y reglas de negocio
   enlazadas. Si un criterio es ambiguo, no inventes el comportamiento: escribe la pregunta en
   una sección `# Preguntas abiertas` y sigue con el resto. Si dos criterios se contradicen, o un
   criterio contradice una regla de negocio enlazada, no elijas uno: copia ambos textos en una
   sección `# Conflictos` y no escribas escenarios para ese punto hasta que alguien lo resuelva.
2. Escribe al menos un escenario por criterio. Un criterio con reglas numéricas o de formato lleva
   además un `Esquema del escenario` con sus valores límite.
3. Etiqueta cada escenario con la clave de la historia y **una** capa donde se automatiza:
   - `@api`: contrato HTTP (estados, cuerpo, errores Problem Details).
   - `@servicio`: lógica de negocio con su base de datos real, sin la capa HTTP.
   - `@front`: flujo visible para el usuario (lo toma el generador E2E).
   - `@bd`: reglas de datos, unicidad, integridad referencial.
   Agrega `@smoke` solo al camino feliz principal de la historia.
4. Incluye siempre, cuando aplique:
   - el camino feliz;
   - entradas inválidas y su mensaje o código de error;
   - límites: mínimo, máximo, justo fuera de rango, vacío, nulo;
   - permisos: usuario sin acceso;
   - idempotencia o duplicados, si el criterio crea registros.
5. Empieza el resultado con la línea `Historia lista: SÍ` o `Historia lista: NO`. Es `NO` cuando
   hay preguntas abiertas o conflictos: la historia vuelve a refinamiento antes de desarrollarse.

## Formato

```gherkin
# language: es
@PAY-142 @servicio
Característica: Pago en cuotas

  Esquema del escenario: Interés según número de cuotas
    Dado un pago de <monto> pesos
    Cuando se divide en <cuotas> cuotas
    Entonces el interés total es <interes> pesos

    Ejemplos:
      | monto  | cuotas | interes |
      | 120000 | 3      | 0       |
      | 120000 | 4      | 7200    |
      | 120000 | 48     | 86400   |

  @api
  Escenario: Rechaza más de 48 cuotas
    Cuando se solicita un pago de 120000 pesos en 49 cuotas
    Entonces la respuesta es 400 con un Problem Details que indica el campo "cuotas"
```

## Reglas

- Pasos en lenguaje de negocio, sin detalles de UI (nada de «hace clic en el botón azul»).
- Un `Entonces` verifica un resultado observable y concreto, no «funciona correctamente».
- Datos de prueba explícitos en la tabla de ejemplos; nunca «un valor válido».
- No dupliques escenarios que solo cambian datos: usa `Esquema del escenario`.
- Datos personales siempre ficticios (RUT de prueba, correos `@example.com`).
- Al verificar criterios contra código (agentes de GitHub): una prueba que verifica un criterio y
  falla de forma consistente es un **conflicto**, no una prueba mala. No se ajusta al código ni se
  descarta en silencio: se reporta para que una persona decida qué lado corregir.
