import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

test.describe('PAY-300 simulador de cuotas', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('PAY-300 calcula 3 cuotas sin interés @smoke', async ({ page }) => {
    await page.getByLabel('Monto en pesos').fill('120000');
    await page.getByLabel('Número de cuotas').fill('3');
    await page.getByRole('button', { name: 'Calcular' }).click();
    await expect(page.getByRole('status')).toHaveText('Total: $120.000 en 3 cuotas de $40.000');
  });

  test('PAY-300 cobra interés desde la cuarta cuota', async ({ page }) => {
    await page.getByLabel('Monto en pesos').fill('120000');
    await page.getByLabel('Número de cuotas').fill('4');
    await page.getByRole('button', { name: 'Calcular' }).click();
    await expect(page.getByRole('status')).toHaveText('Total: $127.200 en 4 cuotas de $31.800');
  });

  test('PAY-300 la página cumple WCAG A y AA', async ({ page }) => {
    const resultado = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    expect(resultado.violations).toEqual([]);
  });
});
