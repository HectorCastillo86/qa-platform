# Integración con Jira y Rovo

La plataforma usa Jira como fuente de verdad en tres momentos:

| Momento | Quién actúa | Qué pasa |
|---|---|---|
| Historia «Listo para desarrollo» | Agente Rovo **QA Planner** (Jira Automation) | Convierte los criterios de aceptación en escenarios Gherkin y los deja en la historia |
| Historia «Listo para QA» | Jira Automation → GitHub `repository_dispatch` | `qa-jira-relay.yml` relanza la certificación del PR de la historia |
| Fin de la certificación | `certify.yml` (REST de Jira) | Comenta la evidencia y transiciona a «Certificada» o «Rechazada» |

Los agentes de GitHub (gh-aw) leen la historia con el **Atlassian Rovo MCP Server**.

## 1. Estados del flujo

Agregue al workflow del proyecto los estados y transiciones que usa la política (`jira.transitions`):

`En desarrollo → Listo para QA → Certificada | Rechazada`

Si sus nombres son otros, cámbielos en `.qa/policy.yml`:

```yaml
jira:
  transitions:
    certified: "QA OK"
    rejected: "Devuelto"
```

## 2. Cuenta de servicio y secretos

1. Cree una cuenta de servicio en Atlassian con acceso solo a los proyectos que certifica.
2. Genere un token de API para esa cuenta.
3. Para el MCP sin interacción, un admin debe habilitar la autenticación por token en
   **Atlassian Administration → Rovo → Rovo MCP server → Authentication**.
4. En GitHub (organización), cree:

| Tipo | Nombre | Valor |
|---|---|---|
| Variable | `JIRA_BASE_URL` | `https://su-sitio.atlassian.net` |
| Secreto | `JIRA_USER_EMAIL` | correo de la cuenta de servicio |
| Secreto | `JIRA_API_TOKEN` | token de API |
| Secreto | `ROVO_MCP_TOKEN` | `base64(correo:token)`, para los agentes gh-aw |

El MCP respeta los permisos de la cuenta: un agente solo ve y cambia lo que esa cuenta puede.

## 3. Agente Rovo «QA Planner»

Créelo en Rovo (Studio o el creador de agentes de su sitio) con estos datos:

- **Nombre:** QA Planner
- **Descripción:** Convierte criterios de aceptación en casos de prueba Gherkin trazables.
- **Conocimiento:** el proyecto Jira y el espacio de Confluence con reglas de negocio.
- **Acciones:** leer y comentar work items; crear work items de tipo Test (Xray/Zephyr) si los usa.
- **Guía detallada:** al final de las instrucciones de abajo, pegue el cuerpo de
  [`skills/qa-casos-gherkin/SKILL.md`](../skills/qa-casos-gherkin/SKILL.md) (sin el bloque `---` inicial).
  Es la misma skill que usan los agentes de GitHub para leer los escenarios, así ambos lados hablan igual.

**Instrucciones:**

```text
Eres analista de QA. Para la historia indicada:
1. Lee la descripción, los criterios de aceptación y las páginas de Confluence enlazadas.
2. Escribe escenarios Gherkin en español (Característica / Escenario / Dado / Cuando / Entonces):
   - al menos un escenario feliz por criterio;
   - escenarios negativos para validaciones, permisos y límites;
   - un Esquema del escenario con Ejemplos cuando haya combinaciones de datos.
3. Etiqueta cada escenario con la capa que lo prueba: @api, @front, @bd, @servicio, @seguridad.
4. Lista como «Preguntas abiertas» cualquier criterio que no se pueda verificar de forma objetiva,
   y como «Conflictos» cualquier par de criterios (o criterio y regla de negocio) que se contradigan.
   No escribas escenarios para esos puntos.
5. Publica todo como un comentario en la historia con el título «Casos de prueba propuestos».
   La primera línea del comentario es «Historia lista: SÍ» o «Historia lista: NO»; es NO cuando
   hay preguntas abiertas o conflictos. No cambies el estado de la historia.
```

## 4. Reglas de Jira Automation

**Regla A — generar casos de prueba**

- Disparador: *Work item transitioned* → a «Listo para desarrollo».
- Acción: *Use Rovo agent* → QA Planner, con el prompt
  `Genera los casos de prueba para {{issue.key}}`.

**Regla A2 — devolver a refinamiento las historias con dudas**

- Disparador: *Work item commented*, por la cuenta del agente QA Planner.
- Condición: el comentario contiene `Historia lista: NO`.
- Acciones: agregar la etiqueta `qa-por-refinar`, transicionar a «Refinamiento» (o el estado
  equivalente del proyecto) y comentar mencionando al responsable de la historia
  (`{{issue.reporter}}`) para que resuelva las preguntas abiertas y los conflictos.

Así ninguna historia con criterios ambiguos o contradictorios llega a desarrollo sin que una
persona lo haya decidido. Si el equipo quiere resolver una duda sin volver a refinamiento, basta
con aclarar el criterio y volver a pedir el plan.

**Regla B — pedir la certificación a GitHub**

- Disparador: *Work item transitioned* → a «Listo para QA».
- Acción: *Send web request*
  - URL: `https://api.github.com/repos/<org>/{{issue.Repositorio}}/dispatches`
    (campo personalizado «Repositorio», o un valor fijo si el proyecto tiene un solo repo)
  - Método: `POST`
  - Encabezados: `Accept: application/vnd.github+json` y
    `Authorization: Bearer <token>` (márquelo como oculto)
  - Cuerpo:

```json
{ "event_type": "jira-listo-para-qa", "client_payload": { "jira_key": "{{issue.key}}" } }
```

El token debe ser un fine-grained PAT o de una GitHub App con **Contents: read and write**
sobre los repos destino (requisito de `repository_dispatch`).

## 5. Ver el avance en Jira

Instale **GitHub for Atlassian** y use la clave en rama, commits y título del PR
(`feature/PAY-142-pago-cuotas`). Ramas, PR, builds y despliegues aparecen en el panel de
desarrollo de la historia. Sin clave, `plan` rechaza la certificación
(se puede relajar con `jira.require_key: false`).
