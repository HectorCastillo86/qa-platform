#!/usr/bin/env bash
# Pruebas unitarias de Angular con cobertura LCOV. Detecta el runner por el builder del target test:
#   @angular/build:unit-test (Vitest, por defecto desde Angular 21) · Karma · @angular-builders/jest
set -eo pipefail
CFG=angular.json
[ -f "$CFG" ] || { echo "No existe angular.json"; exit 1; }

if grep -q '"@angular/build:unit-test"' "$CFG"; then
  if grep -q '"browsers"' "$CFG"; then npx playwright install --with-deps chromium; fi
  npx ng test --no-watch --coverage --coverage-reporters=lcovonly --coverage-reporters=text-summary
elif grep -Eq '"@angular(-devkit)?/build(-angular)?:karma"' "$CFG"; then
  npx ng test --no-watch --code-coverage --browsers=ChromeHeadless
  if ! find coverage -name lcov.info 2>/dev/null | grep -q .; then
    echo "::error::Karma no generó lcov.info. En karma.conf.js agregue { type: 'lcovonly' } a coverageReporter.reporters."
    exit 1
  fi
elif grep -q '@angular-builders/jest' "$CFG"; then
  npx ng test --coverage
else
  echo "::warning::Builder de pruebas no reconocido; se usa npm test."
  npm test -- --watch=false --coverage
fi
