#!/usr/bin/env bash
# Certificación de SQLite. Obtiene el esquema desde schema.sql (modo file) o desde la base que crea
# la propia app al levantar con Docker compose (modo app: Hibernate, schema.sql o Flyway, da igual cuál).
set -uo pipefail
S=bd
OUT="$QA_RESULTS_DIR/$S"
mkdir -p "$OUT"
SRC="$(qa get database.sqlite.schema_source)"
SCHEMA="$(qa get database.sqlite.schema_file)"
DATA="$(qa get database.sqlite.data_file)"
DB="$RUNNER_TEMP/qa-sqlite.db"
BASE_DB=""
BASE_JSON=""

if [ "$SRC" = "auto" ]; then
  if [ -n "$SCHEMA" ] && [ -f "$SCHEMA" ]; then SRC="file"; else SRC="app"; fi
fi

if [ "$SRC" = "file" ]; then
  echo "Esquema desde $SCHEMA"
  qa sqlite-build --schema "$SCHEMA" --data "$DATA" --out "$DB"
  # Esquema de la rama destino, reconstruido desde sus propios scripts.
  if [ -n "${QA_BASE_REF:-}" ] && git cat-file -e "origin/${QA_BASE_REF}:${SCHEMA}" 2>/dev/null; then
    git show "origin/${QA_BASE_REF}:${SCHEMA}" > "$RUNNER_TEMP/base-schema.sql"
    BASE_DATA=""
    if [ -n "$DATA" ] && git cat-file -e "origin/${QA_BASE_REF}:${DATA}" 2>/dev/null; then
      git show "origin/${QA_BASE_REF}:${DATA}" > "$RUNNER_TEMP/base-data.sql"
      BASE_DATA="$RUNNER_TEMP/base-data.sql"
    fi
    if qa sqlite-build --quiet --schema "$RUNNER_TEMP/base-schema.sql" --data "$BASE_DATA" --out "$RUNNER_TEMP/base.db"; then
      BASE_DB="$RUNNER_TEMP/base.db"
    fi
  fi
else
  echo "Esquema desde la aplicación en ejecución"
  bash "$QA_PLATFORM_DIR/scripts/start-app.sh" "$S"
  UP="$(grep '^QA_APP_UP=' "${GITHUB_ENV:-/dev/null}" 2>/dev/null | tail -1 | cut -d= -f2)"
  if [ "$UP" != "true" ]; then
    qa record --suite "$S" --name "Base SQLite de la aplicación" --status failure \
      --detail "La app no quedó disponible: revise app.start_command y app.health_url"
    exit 0
  fi
  COMPOSE=(docker compose)
  CFILE="$(qa get database.sqlite.compose_file)"
  if [ -n "$CFILE" ]; then COMPOSE+=(-f "$CFILE"); fi
  SERVICE="$(qa get database.sqlite.compose_service)"
  CPATH="$(qa get database.sqlite.container_path)"
  qa run --suite "$S" --name "Copiar base SQLite desde $SERVICE:$CPATH" -- "${COMPOSE[@]}" cp "$SERVICE:$CPATH" "$DB"
  for ext in -wal -shm; do
    "${COMPOSE[@]}" cp "$SERVICE:$CPATH$ext" "$DB$ext" >/dev/null 2>&1 || true
  done
  if [ -n "${QA_BASE_REF:-}" ]; then
    bash "$QA_PLATFORM_DIR/scripts/fetch-baseline.sh" qa-db-schema-baseline "$QA_BASE_REF" "$RUNNER_TEMP/schema-base"
    BASE_JSON="$RUNNER_TEMP/schema-base/schema.json"
  fi
fi

[ -f "$DB" ] || exit 0
qa sqlite-inspect --db "$DB" --out "$OUT/schema.json" --baseline-db "$BASE_DB" --baseline-json "$BASE_JSON"
