# Fiscalización de pruebas

Cómo la plataforma evita que un repositorio baje, salte u oculte los controles de pruebas unitarias.

## 1. Mínimos que un repo no puede bajar

La sección `fiscalizacion` de `policy/defaults.yml` se lee **solo de la plataforma**: el
`.qa/policy.yml` de un repo no puede apagarla.

| Qué | Regla |
|---|---|
| Cobertura (`coverage.branches`, `coverage.by_stack`) | Cada rama y stack se evalúa también con las reglas de la plataforma; gana la más exigente. `coverage.resolve` del repo no puede saltarse la combinación de origen y destino. |
| Mutación (`mutation.min_score`, `mutation.blocking`) | El puntaje mínimo no baja. Si la plataforma la declara bloqueante, el repo no puede volverla informativa. |
| Suites protegidas (`servicios`, `mutacion`) | No se desactivan, no suben su riesgo mínimo y sus rutas solo se amplían. |
| Claves bloqueadas (`coverage.exceptions`, `guard`) | Las define solo la plataforma: quién aprueba una excepción y qué cuenta como prueba desactivada. |

Un repo puede exigir **más** sin restricción. Para exigir **menos** hay excepciones con aprobación
en Jira, por PR o para el repositorio completo (sección 2).

Lo que un repo intentó bajar aparece en el plan de cada PR como **«Mínimos de la plataforma»**, con
cada ajuste. Las exclusiones adicionales (`coverage.exclude`, `mutation.exclude`) se respetan, pero
también quedan listadas ahí para que QA las revise.

## 2. Excepciones aprobadas en Jira

Hay dos formas de aceptar menos cobertura, y las dos exigen un ticket de Jira en un estado de
`coverage.exceptions.approved_statuses` (por defecto «Aprobada», «Approved», «Done», «Listo»).
Si Jira no está configurado o no se puede leer el ticket, la excepción **no se aplica**
(`coverage.exceptions.require_jira: true`).

**Para un PR puntual** (por ejemplo, un hotfix urgente):

1. Cree en Jira el ticket de excepción, con la justificación, y apruébelo.
2. En el PR agregue la etiqueta `qa-excepcion-cobertura` y en la descripción la línea
   `Excepción-QA: QA-123`.
3. La puerta de cobertura deja pasar los controles que fallan y lo registra en la certificación.

**Para un repositorio completo** (por ejemplo, un sistema heredado que no llega al mínimo):

1. Cree el ticket en Jira con la justificación, los umbrales propuestos y el plan para subirlos, y apruébelo.
2. Abra un PR a **qa-platform** (no al repo del aplicativo) que agregue la entrada en
   `fiscalizacion.excepciones_repo` de `policy/defaults.yml`:

   ```yaml
   fiscalizacion:
     excepciones_repo:
       - repo: org/aplicativo-legado
         jira: QA-45
         vence: "2027-03-31"
         coverage:
           branches: { main: { global: 60, new_code: 80 } }
         mutation: { min_score: 40 }
   ```

3. Al fusionarse, ese repo pasa a tener esos mínimos. El propio repo puede seguir exigiendo más,
   pero no puede bajar de lo aprobado.
4. En cada PR del repo, el plan muestra **«Excepción del repositorio»** con el ticket, el vencimiento
   y los umbrales que rigen. Si la excepción venció, el ticket deja de estar aprobado o no se puede
   verificar, lo dice ahí y vuelven a regir los mínimos de la plataforma, sin que nadie tenga que
   acordarse de quitarla.

## 3. Cambios a la política con aprobación de QA

Action Factory escribe `.github/CODEOWNERS` cuando se indica el equipo de QA (`qa-owners`, por
ejemplo `@org/qa`): los cambios en `.qa/`, en los workflows `qa*.yml` y en el propio CODEOWNERS
requieren su aprobación. Si el repo ya tiene CODEOWNERS, solo agrega las líneas que faltan y respeta
las existentes.

Requiere que la regla de la rama exija la revisión de dueños de código
(`require_code_owner_review: true`, ya incluido en [`templates/ruleset.json`](../templates/ruleset.json)).

## 4. Auditoría de mutación programada

La mutación de cada PR mide solo las líneas cambiadas y solo en riesgo medio o alto, para no alargar
la certificación. Para ver el resto, Action Factory instala `.github/workflows/qa-auditoria.yml`:

- corre cada semana (y a mano desde Actions);
- muta **todo** el código de producción, también el heredado que ningún PR toca;
- publica el puntaje por stack como «Auditoría de mutación · <stack>»;
- solo informa: es la línea base del repo y su tendencia. Lo que bloquea sigue siendo el puntaje de cada PR.

Límites en `mutation.auditoria` (mutantes máximos de Python y minutos de presupuesto). Java usa PIT
sobre todas las clases del proyecto y JS/TS usa el `mutate` de `stryker.config.*`.

## 5. Sin atajos en la regla de la rama

Aplique `templates/ruleset.json` **a nivel de organización** (Settings → Rules → Rulesets) y sin
actores con bypass. Así un administrador de un repo no puede quitar el check
`certificar / veredicto` ni la revisión de QA.

## Pendiente

- Evidencia permanente: los artefactos de GitHub expiran (90 días; 30 el tablero). Con Jira
  configurado, cada certificación queda comentada en su historia.
- Stacks: la mutación cubre Java, JavaScript/TypeScript (Angular) y Python.
