#!/usr/bin/env bash
# Certificación de API: contrato (Spectral), cambios incompatibles (oasdiff),
# pruebas por propiedades y negativas (Schemathesis) y colección Postman (Newman).
set -uo pipefail
S=api
OUT="$QA_RESULTS_DIR/$S"
mkdir -p "$OUT"
SPEC="$(qa get app.openapi)"
SPEC_URL="$(qa get app.openapi_url)"
GENERATED=false

if [ -n "$SPEC" ] && [ -f "$SPEC" ]; then
  echo "Contrato versionado: $SPEC"
elif [ -n "$SPEC_URL" ] && [ "${QA_APP_UP:-false}" = "true" ] && curl -fsS "$SPEC_URL" -o "$RUNNER_TEMP/openapi-app.json"; then
  SPEC="$RUNNER_TEMP/openapi-app.json"
  GENERATED=true
  cp "$SPEC" "$OUT/openapi-generado.json"
  echo "Contrato generado por la aplicación: $SPEC_URL"
else
  qa skip --suite "$S" --name "Contrato OpenAPI" --reason "Sin app.openapi versionado ni app.openapi_url accesible"
  exit 0
fi

RULESET=".spectral.yaml"
[ -f "$RULESET" ] || RULESET="$QA_PLATFORM_DIR/rulesets/spectral.yaml"
qa run --suite "$S" --name "Lint del contrato (Spectral)" -- \
  npx --yes @stoplight/spectral-cli@6 lint "$SPEC" --ruleset "$RULESET" --fail-severity error

if [ "$GENERATED" = "true" ]; then
  qa skip --suite "$S" --name "Cambios incompatibles del contrato (oasdiff)" \
    --reason "El contrato se genera en ejecución; versione app.openapi para comparar con la rama base"
elif [ -n "${QA_BASE_REF:-}" ] && git cat-file -e "origin/${QA_BASE_REF}:${SPEC}" 2>/dev/null; then
  EXT="${SPEC##*.}"
  mkdir -p "$RUNNER_TEMP/oas"
  git show "origin/${QA_BASE_REF}:${SPEC}" > "$RUNNER_TEMP/oas/base.$EXT"
  cp "$SPEC" "$RUNNER_TEMP/oas/head.$EXT"
  qa run --suite "$S" --name "Cambios incompatibles del contrato (oasdiff)" -- \
    docker run --rm -v "$RUNNER_TEMP/oas:/oas" "$(qa get images.oasdiff)" \
    breaking "/oas/base.$EXT" "/oas/head.$EXT" --fail-on ERR
else
  qa skip --suite "$S" --name "Cambios incompatibles del contrato (oasdiff)" --reason "El contrato no existe en la rama base"
fi

if [ "${QA_APP_UP:-false}" != "true" ]; then
  qa skip --suite "$S" --name "Pruebas sobre la API en ejecución" --reason "Aplicación no disponible (ver app.* en la política)"
  exit 0
fi

SPEC_DIR="$(cd "$(dirname "$SPEC")" && pwd)"
qa run --suite "$S" --name "Pruebas por propiedades y negativas (Schemathesis)" -- \
  docker run --rm --network host -v "$SPEC_DIR:/spec:ro" "$(qa get images.schemathesis)" \
  run "/spec/$(basename "$SPEC")" --url "$QA_BASE_URL" --checks "$(qa get app.schemathesis_checks)"

COLLECTION="$(qa get app.postman_collection)"
if [ -n "$COLLECTION" ] && [ -f "$COLLECTION" ]; then
  qa run --suite "$S" --name "Colección funcional (Newman)" -- \
    npx --yes newman@6 run "$COLLECTION" --env-var "baseUrl=$QA_BASE_URL" \
    --reporters cli,junit --reporter-junit-export "$OUT/newman.xml"
fi
