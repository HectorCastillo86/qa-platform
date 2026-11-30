---
name: qa-revision-practicas
description: Revisa el diff de un pull request contra la guía de buenas prácticas del equipo con una rúbrica de severidad y un formato de salida fijo, sin repetir lo que ya reportan linters o Semgrep. Úsala al revisar PRs de Java, Python o Angular.
---

# Revisión de buenas prácticas

## Alcance

- Solo archivos y líneas cambiadas del PR.
- Si existe `docs/buenas-practicas.md` en el repo, esa guía manda sobre esta.
- No repitas hallazgos de Sonar, Semgrep, linters ni de la certificación: revisa lo que una
  herramienta no ve (intención, diseño, riesgo de negocio).

## Rúbrica de severidad

| Severidad | Cuándo | Ejemplo |
|---|---|---|
| Alta | Riesgo real de falla en producción, pérdida de datos o seguridad | Transacción que lee y luego escribe sin control de concurrencia; SQL concatenado; datos personales en logs |
| Media | Defecto probable o deuda que encarece el próximo cambio | Excepción tragada; reintento sin límite; endpoint nuevo sin prueba de error |
| Baja | Legibilidad o consistencia | Nombre ambiguo; función de más de 40 líneas |

Usa Alta solo con un escenario concreto de falla. Si dudas entre dos, elige la menor.

## Lista por área

- **Errores**: excepciones tragadas, errores sin contexto, códigos HTTP incorrectos (500 por un
  error del cliente), respuestas de error sin Problem Details.
- **Datos**: SQL armado con concatenación, transacciones demasiado amplias, consultas N+1,
  índices faltantes en columnas filtradas, cambios de esquema no idempotentes.
- **Concurrencia**: estado mutable compartido, lectura y escritura sin bloqueo adecuado.
- **Seguridad**: secretos o datos personales en código o logs, entradas sin validar, endpoints
  de administración expuestos.
- **Contratos**: DTO o endpoints cambiados sin actualizar OpenAPI ni pruebas.
- **Pruebas**: lógica nueva sin prueba, aserciones vacías, dependencia de la hora o del orden.
- **Observabilidad**: operaciones críticas (pagos, cambios de estado) sin log ni métrica.

Específico por stack:
- Java: `BigDecimal` para dinero, `Clock` inyectado, `Optional` no usado como parámetro.
- Python: tipos en funciones públicas, `Decimal` para dinero, sin argumentos mutables por defecto.
- Angular: suscripciones sin cancelar (`takeUntilDestroyed`), lógica en plantillas, `any`.

## Formato de salida

Un único comentario:

```markdown
### Revisión de buenas prácticas

| Severidad | Archivo:línea | Hallazgo | Sugerencia |
|---|---|---|---|
| Alta | `PagoService.java:42` | ... | ... |
```

Máximo 10 filas, ordenadas por severidad. Si no hay hallazgos relevantes, no comentes.
