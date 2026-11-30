#!/usr/bin/env bash
# Levanta la aplicación efímera definida en app.start_command y espera a que responda.
# Uso: start-app.sh <suite>. Deja QA_APP_UP y QA_BASE_URL en GITHUB_ENV.
set -uo pipefail
SUITE="${1:?suite requerida}"
START="$(qa get app.start_command)"
BASE="$(qa get app.base_url)"
HEALTH="$(qa get app.health_url)"
TIMEOUT="$(qa get app.startup_timeout)"
TIMEOUT="${TIMEOUT:-180}"

# Servicios externos simulados (WireMock) antes de levantar la app.
MOCKS="$(qa get mocks.wiremock_dir)"
if [ -n "$MOCKS" ] && [ -d "$MOCKS" ] && ! docker ps --format '{{.Names}}' | grep -qx qa-wiremock; then
  PORT="$(qa get mocks.port)"
  qa run --suite "$SUITE" --name "Servicios simulados (WireMock)" -- \
    docker run -d --name qa-wiremock -p "${PORT:-8089}:8080" -v "$PWD/$MOCKS:/home/wiremock:ro" \
    "$(qa get images.wiremock)" --global-response-templating
  for _ in $(seq 1 30); do
    curl -fsS -o /dev/null "http://localhost:${PORT:-8089}/__admin/health" && break
    sleep 1
  done
  echo "QA_MOCK_URL=http://localhost:${PORT:-8089}" >> "$GITHUB_ENV"
fi

if [ -z "$START" ] || [ -z "$BASE" ]; then
  qa skip --suite "$SUITE" --name "Levantar aplicación" --reason "app.start_command o app.base_url no configurados"
  echo "QA_APP_UP=false" >> "$GITHUB_ENV"
  exit 0
fi

# Si el arranque falla (p. ej. la imagen no compila) no tiene sentido esperar el health check.
if ! qa run --propagate --suite "$SUITE" --name "Levantar aplicación" -- bash -c "$START"; then
  echo "QA_APP_UP=false" >> "$GITHUB_ENV"
  exit 0
fi
URL="${HEALTH:-$BASE}"
for ((elapsed = 0; elapsed < TIMEOUT; elapsed += 5)); do
  if curl -fsS -o /dev/null "$URL"; then
    echo "QA_APP_UP=true" >> "$GITHUB_ENV"
    echo "QA_BASE_URL=$BASE" >> "$GITHUB_ENV"
    echo "Aplicación disponible en $BASE"
    exit 0
  fi
  sleep 5
done
qa record --suite "$SUITE" --name "Aplicación disponible" --status failure --detail "Sin respuesta de $URL tras ${TIMEOUT}s"
echo "QA_APP_UP=false" >> "$GITHUB_ENV"
