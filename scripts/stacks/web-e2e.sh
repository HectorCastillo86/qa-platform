#!/usr/bin/env bash
# E2E web: script npm «e2e:ci» si existe; si no, Playwright o Cypress según la configuración.
# Las pruebas de accesibilidad van dentro de las E2E (@axe-core/playwright o cypress-axe).
set -eo pipefail
has_script() { node -e "process.exit(require('./package.json').scripts?.[process.argv[1]] ? 0 : 1)" "$1"; }

if has_script e2e:ci; then
  npm run e2e:ci
elif compgen -G "playwright.config.*" >/dev/null; then
  npx playwright install --with-deps
  ARGS=(--retries="${QA_TEST_RETRIES:-2}" "--reporter=line,json")
  # Riesgo bajo: solo las pruebas etiquetadas @smoke, si el proyecto las tiene.
  if [ "${QA_RISK_LEVEL:-medio}" = "bajo" ] && grep -rqs --include='*.ts' --include='*.js' "@smoke" \
       --exclude-dir=node_modules .; then
    echo "Riesgo bajo: se ejecutan solo las pruebas @smoke."
    ARGS+=(--grep @smoke)
  fi
  mkdir -p "${QA_RESULTS_DIR:-.}/front"
  PLAYWRIGHT_JSON_OUTPUT_NAME="${QA_RESULTS_DIR:-.}/front/playwright.json" npx playwright test "${ARGS[@]}"
elif compgen -G "cypress.config.*" >/dev/null; then
  echo "Cypress necesita la app levantada: defina el script e2e:ci (ej. start-server-and-test start http://localhost:4200 'cypress run')."
  exit 78
else
  echo "No hay E2E configuradas (playwright.config.*, cypress.config.* o script e2e:ci)."
  exit 78
fi
