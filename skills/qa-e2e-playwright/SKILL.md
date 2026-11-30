---
name: qa-e2e-playwright
description: Escribe y repara pruebas E2E de Playwright estables y accesibles a partir de escenarios @front, con localizadores por rol, esperas por estado y verificación axe. Úsala al generar E2E desde una historia o al reparar E2E rotas por cambios de UI.
---

# E2E con Playwright

## Estructura

- Plan por historia en `specs/<CLAVE>.md`; pruebas en `e2e/<clave-en-minúsculas>/`.
- Page objects o fixtures si el repo ya los usa; si no, funciones pequeñas en el mismo archivo.
- Datos: crea lo necesario por API antes de la prueba (`request` de Playwright) y no dependas de
  datos que dejó otra prueba.

## Localizadores, en este orden de preferencia

1. `page.getByRole('button', { name: 'Pagar' })`
2. `page.getByLabel('RUT')`, `page.getByPlaceholder(...)`
3. `page.getByText('Pago registrado')`
4. `page.getByTestId('resumen-cuotas')` solo si el repo usa `data-testid`
5. Nunca: XPath, `nth-child`, clases generadas (`.mat-mdc-button-3`) ni posiciones.

## Esperas

- Aserciones web-first: `await expect(locator).toBeVisible()`, `toHaveText`, `toHaveURL`.
- Para respuestas de red: `page.waitForResponse(r => r.url().includes('/api/pagos') && r.ok())`.
- Nunca `page.waitForTimeout(...)` ni `setTimeout`.

## Accesibilidad

```ts
import AxeBuilder from '@axe-core/playwright';
const resultado = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
expect(resultado.violations).toEqual([]);
```

Una verificación por página nueva o cambiada.

## Etiquetas

- `@smoke` solo en el camino feliz principal: con riesgo bajo, la plataforma corre solo esas.
- La clave Jira en el título: `test('PAY-142 paga en 3 cuotas sin interés @smoke', ...)`.

## Reparar una prueba rota (rol reparador)

1. Reproduce la falla localmente con `npx playwright test <archivo> --trace on`.
2. Clasifica:
   - **Localizador o espera**: el elemento cambió de texto, rol o posición, o carga más lento →
     repara el localizador o la espera.
   - **Comportamiento**: la aplicación hace algo distinto a lo esperado → **no repares**; es un posible
     defecto. Descríbelo con la traza.
3. Nunca cambies valores esperados, ni elimines o relajes `expect`, ni agregues `test.skip`,
   `test.fixme` o reintentos. El guardián de pruebas bloquea el PR si lo haces.

## Verificación

```bash
npx playwright test e2e/<clave> --repeat-each=3
```

Conserva solo las pruebas que pasan las tres veces.
