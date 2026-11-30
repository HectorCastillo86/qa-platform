// Plan de cuotas: hasta 3 cuotas sin interés; desde la cuarta, 1,5 % mensual simple sobre el monto.
export const CUOTAS_MIN = 1;
export const CUOTAS_MAX = 48;
export const CUOTAS_SIN_INTERES = 3;
export const TASA_MENSUAL = 0.025;

export function calcularPlan(monto, cuotas) {
  if (!Number.isInteger(monto) || monto <= 0) throw new RangeError('El monto debe ser un entero positivo');
  if (!Number.isInteger(cuotas) || cuotas < CUOTAS_MIN || cuotas > CUOTAS_MAX) {
    throw new RangeError(`Las cuotas deben estar entre ${CUOTAS_MIN} y ${CUOTAS_MAX}`);
  }
  const interes = cuotas <= CUOTAS_SIN_INTERES ? 0 : Math.round(monto * TASA_MENSUAL * cuotas);
  const total = monto + interes;
  return { interes, total, cuota: Math.ceil(total / cuotas) };
}

export function formatear(pesos) {
  return '$' + pesos.toLocaleString('es-CL');
}
