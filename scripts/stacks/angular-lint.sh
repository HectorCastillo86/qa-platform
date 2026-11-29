#!/usr/bin/env bash
# Lint de Angular con angular-eslint (target lint). Sale con 78 si el workspace no lo tiene.
set -eo pipefail
if grep -q '"lint"' angular.json; then
  npx ng lint
else
  echo "El workspace no tiene target lint. Agréguelo con: ng add angular-eslint"
  exit 78
fi
