// Prueba de humo de carga (k6). Copie a perf/smoke.js y ajuste rutas y umbrales.
// Si un umbral no se cumple, k6 termina con error y la suite de rendimiento bloquea.
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '1m',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
  },
};

const BASE = __ENV.BASE_URL;

export default function () {
  const res = http.get(`${BASE}/health`);
  check(res, { 'responde 200': (r) => r.status === 200 });
  sleep(1);
}
