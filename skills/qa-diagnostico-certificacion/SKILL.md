---
name: qa-diagnostico-certificacion
description: Diagnostica por qué una ejecución de qa-certificacion fue rechazada. Lee certificado.json y los logs, separa la causa raíz de los errores en cascada y propone la corrección, con un catálogo de fallas reales del piloto. Úsala cuando la certificación de un PR o de main falla.
---

# Diagnóstico de certificación rechazada

## Procedimiento

1. Descarga el artefacto `qa-evidencia` y lee `certificado.json`: suites, controles y cuáles
   bloquean.
2. Para cada control bloqueante fallido, abre el log del job y busca el **primer** error, no el
   último. Filtra con `##[error]`, `FAIL`, `ERROR` y `Terminó con código`.
3. Clasifica: defecto del código, prueba débil o inestable, configuración del repo, o
   infraestructura (red, cuotas, servicios externos).
4. Publica un único comentario con una línea por control: qué falló, la causa con un extracto
   de máximo 10 líneas del log y el cambio concreto o el comando para reproducirlo.
   Si es infraestructura, dilo y sugiere relanzar solo los jobs fallidos.

## Catálogo de fallas conocidas

| Señal en el log | Suite | Causa | Corrección |
|---|---|---|---|
| k6: `pago 201` con tasa de falla alta; en la app `SQLITE_BUSY` | rendimiento | Transacción SQLite diferida que lee y luego escribe | `transaction_mode=IMMEDIATE` en la URL JDBC; prueba con escrituras concurrentes |
| Schemathesis: `Server error` con `Content-Type: multipart/form-data` | api | Resolver multipart activo en una API solo JSON | `spring.servlet.multipart.enabled=false` (responde 415) |
| Schemathesis: `Undocumented HTTP status code` o `schema-valid request rejected` | api | Contrato incompleto | Documentar 400/404/409 en OpenAPI; solo bloquea 5xx salvo que la política lo cambie |
| `código nuevo 0 %` con cobertura global alta | cobertura | Código nuevo inalcanzable o sin prueba | Probarlo o eliminarlo si no puede ejecutarse |
| Semgrep `secrets-inherit` | seguridad | `secrets: inherit` en el workflow | Pasar cada secreto explícito |
| Semgrep `dependabot-missing-cooldown` | seguridad | Dependabot sin espera | `cooldown: default-days: 7` |
| Semgrep `spring-actuator-*` | seguridad | Endpoints de Actuator expuestos | `management.endpoints.web.exposure.include=health` |
| `Dependency review is not supported on this repository` | seguridad | Grafo de dependencias inactivo | Activarlo en Settings → Security; la plataforma lo omite con aviso |
| Maven `status code: 429` o `Too Many Requests` | cualquiera | Límite de Maven Central | Infraestructura: relanzar jobs fallidos; la caché lo evita |
| `secret X is not defined in the referenced workflow` | arranque | El workflow del repo pasa un secreto que la plataforma no declara | Actualizar el `qa.yml` desde la plantilla o la plataforma |
| Guardián: `aserciones eliminadas` o `pruebas desactivadas` | prácticas | Un PR de agente debilitó pruebas | Restaurar la prueba; corregir el código, no la prueba |
| `Flaky` con reintento exitoso | cualquiera | Prueba inestable | No bloquea; revisar el ticket `qa-flaky-*` en Jira |

## Reglas

- No propongas bajar umbrales ni excluir archivos como primera opción.
- Si la causa no es clara, dilo y entrega el comando exacto para reproducir localmente.
