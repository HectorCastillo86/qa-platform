import { calcularPlan, formatear } from './calculo.mjs';

const form = document.querySelector('#simulador');
const salida = document.querySelector('#resultado');

form.addEventListener('submit', (evento) => {
  evento.preventDefault();
  const monto = Number(form.monto.value);
  const cuotas = Number(form.cuotas.value);
  try {
    const plan = calcularPlan(monto, cuotas);
    salida.textContent = `Total: ${formatear(plan.total)} en ${cuotas} cuotas de ${formatear(plan.cuota)}`;
    salida.dataset.estado = 'ok';
  } catch (error) {
    salida.textContent = error.message;
    salida.dataset.estado = 'error';
  }
});

form.addEventListener('reset', () => {
  salida.textContent = '';
  delete salida.dataset.estado;
  form.monto.focus();
});
