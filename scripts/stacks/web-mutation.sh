#!/usr/bin/env bash
# Mutación de Angular / JS con Stryker solo sobre los archivos cambiados (todo con QA_MUTACION_COMPLETA=1). Requiere stryker.config.*
# (npx stryker init instala el runner adecuado: Karma, Vitest o Jest). Sale con 78 si no aplica.
set -eo pipefail
if [ -z "${QA_MUTACION_COMPLETA:-}" ] && [ -z "${QA_BASE_REF:-}" ]; then
  echo "La mutación incremental corre en pull requests (necesita rama base)."
  exit 78
fi
if ! compgen -G "stryker.conf*" >/dev/null && ! compgen -G "stryker.config.*" >/dev/null; then
  echo "Stryker no está configurado. Ejecute «npx stryker init» en el proyecto y versione stryker.config.*"
  exit 78
fi
if [ -n "${QA_MUTACION_COMPLETA:-}" ]; then
  # Auditoría: muta lo que defina «mutate» en stryker.config.* (por defecto, todo src/).
  echo "Auditoría de mutación: todo el código definido en stryker.config.*"
  npx stryker run --reporters json,html,clear-text,progress
  exit 0
fi
mapfile -t files < <(git diff --name-only --relative --diff-filter=AM "origin/${QA_BASE_REF}...HEAD" \
  -- '*.ts' '*.tsx' '*.js' '*.jsx' \
  | grep -Ev '\.(spec|test|cy|e2e)\.|\.d\.ts$|(^|/)(environments|e2e|tests?)/|(^|/)main\.ts$' || true)
if [ ${#files[@]} -eq 0 ]; then
  echo "No hay archivos de producción TypeScript/JavaScript cambiados."
  exit 78
fi
echo "Archivos a mutar: ${files[*]}"
npx stryker run --mutate "$(IFS=,; echo "${files[*]}")" --reporters json,html,clear-text,progress
