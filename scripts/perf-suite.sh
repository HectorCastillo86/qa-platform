#!/usr/bin/env bash
# Certificación de rendimiento: k6 con umbrales en el script + comparación del p95 con la rama destino.
set -uo pipefail
S=rendimiento
OUT="$QA_RESULTS_DIR/$S"
mkdir -p "$OUT"
chmod 777 "$OUT"
SCRIPT="$(qa get perf.script)"

if [ -z "$SCRIPT" ] || [ ! -f "$SCRIPT" ]; then
  qa skip --suite "$S" --name "Prueba de carga (k6)" --reason "perf.script no configurado"
  exit 0
fi
if [ "${QA_APP_UP:-false}" != "true" ]; then
  qa skip --suite "$S" --name "Prueba de carga (k6)" --reason "Aplicación no disponible"
  exit 0
fi

qa run --suite "$S" --name "Prueba de carga con umbrales (k6)" -- \
  docker run --rm --network host -v "$PWD:/work:ro" -v "$OUT:/out" -w /work -e BASE_URL="$QA_BASE_URL" \
  "$(qa get images.k6)" run --summary-export /out/k6-summary.json "$SCRIPT"

if [ -n "${QA_BASE_REF:-}" ] && [ -f "$OUT/k6-summary.json" ]; then
  bash "$QA_PLATFORM_DIR/scripts/fetch-baseline.sh" qa-perf-baseline "$QA_BASE_REF" "$RUNNER_TEMP/perf-base"
  qa perf-compare --summary "$OUT/k6-summary.json" --baseline "$RUNNER_TEMP/perf-base/k6-summary.json"
fi
