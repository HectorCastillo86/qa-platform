import assert from 'node:assert/strict';
import { test } from 'node:test';

import { calcularPlan, formatear } from '../public/calculo.mjs';

test('hasta 3 cuotas no hay interés', () => {
  assert.deepEqual(calcularPlan(120000, 3), { interes: 0, total: 120000, cuota: 40000 });
});

test('desde la cuarta cuota se cobra 1,5 % mensual simple', () => {
  assert.deepEqual(calcularPlan(120000, 4), { interes: 7200, total: 127200, cuota: 31800 });
});

test('la cuota se redondea hacia arriba', () => {
  assert.equal(calcularPlan(100000, 6).cuota, 18167);
});

test('límites de cuotas y monto', () => {
  assert.equal(calcularPlan(1000, 1).total, 1000);
  assert.equal(calcularPlan(120000, 48).interes, 86400);
  assert.throws(() => calcularPlan(1000, 0), RangeError);
  assert.throws(() => calcularPlan(1000, 49), RangeError);
  assert.throws(() => calcularPlan(0, 3), RangeError);
  assert.throws(() => calcularPlan(10.5, 3), RangeError);
});

test('formatea en pesos chilenos', () => {
  assert.equal(formatear(127200), '$127.200');
});
