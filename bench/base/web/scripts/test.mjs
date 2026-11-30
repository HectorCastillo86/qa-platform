// «npm test -- --coverage» de la plataforma: corre node --test con cobertura LCOV (ignora argumentos extra).
import { spawnSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';

mkdirSync('coverage', { recursive: true });
const r = spawnSync(process.execPath, [
  '--test', '--experimental-test-coverage',
  '--test-reporter=spec', '--test-reporter-destination=stdout',
  '--test-reporter=lcov', '--test-reporter-destination=coverage/lcov.info',
  '--test-coverage-include=public/**/*.mjs', '--test-coverage-exclude=public/app.mjs',
  'tests/**/*.test.mjs',
], { stdio: 'inherit' });
process.exit(r.status ?? 1);
