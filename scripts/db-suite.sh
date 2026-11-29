#!/usr/bin/env bash
# shellcheck disable=SC2016  # comillas simples intencionales: los argumentos llegan como $1, $2 a bash -c
# Certificación de base de datos (PostgreSQL):
# migración incremental desde la rama base, migración desde cero, reversibilidad/validación,
# pruebas pgTAP y planes de consulta críticos.
set -uo pipefail
S=bd
ENGINE="$(qa get database.engine)"
if [ "$ENGINE" = "sqlite" ]; then
  exec bash "$QA_PLATFORM_DIR/scripts/db-sqlite.sh"
fi
if [ "$ENGINE" != "postgres" ]; then
  if [ -z "$ENGINE" ]; then
    qa skip --suite "$S" --name "Base de datos" --reason "database.engine no configurado"
  else
    qa record --suite "$S" --name "Motor $ENGINE" --status failure --non-blocking \
      --detail "Motor sin implementación de serie: extienda scripts/db-suite.sh"
  fi
  exit 0
fi

IMAGE="$(qa get database.image)"
TOOL="$(qa get database.migrations)"
TESTS="$(qa get database.tests_dir)"
PGTAP_PKG="$(qa get database.pgtap_package)"
export MIG_DIR CHANGELOG FLYWAY_IMG LIQUIBASE_IMG TOOL
MIG_DIR="$(qa get database.migrations_dir)"
CHANGELOG="$(qa get database.liquibase_changelog)"
FLYWAY_IMG="$(qa get images.flyway)"
LIQUIBASE_IMG="$(qa get images.liquibase)"
export DB_URL="jdbc:postgresql://localhost:5432/qa"
export ALEMBIC_DIR URL_ENV PG_URL
ALEMBIC_DIR="$(qa get database.alembic_dir)"
URL_ENV="$(qa get database.url_env)"
PG_URL="$(qa get database.alembic_url)"
if [ "$TOOL" = "alembic" ]; then
  # Alembic corre con el entorno Python del proyecto (uv, Poetry o pip).
  # shellcheck source=/dev/null
  source "$QA_PLATFORM_DIR/scripts/stacks/python-env.sh"
fi

MOUNT=()
if [ -n "$TESTS" ] && [ -d "$TESTS" ]; then MOUNT=(-v "$PWD/$TESTS:/qa-tests:ro"); fi
docker run -d --name qa-db -e POSTGRES_PASSWORD=qa -e POSTGRES_DB=qa -p 5432:5432 "${MOUNT[@]}" "$IMAGE" >/dev/null
ready=0
for _ in $(seq 1 40); do
  if docker exec qa-db pg_isready -U postgres -d qa >/dev/null 2>&1; then
    ready=$((ready + 1)); [ "$ready" -ge 2 ] && break
  fi
  sleep 2
done

migrate() { # $1 = raíz del código; $2.. = comando (por defecto migrate / update / upgrade head)
  local root="$1"
  if [ "$TOOL" = "alembic" ]; then
    shift
    [ $# -gt 0 ] || set -- upgrade head
    (cd "$root/$ALEMBIC_DIR" && env "$URL_ENV=$PG_URL" bash -c 'pyrun_with "alembic" alembic "$@"' _ "$@")
  elif [ "$TOOL" = "liquibase" ]; then
    docker run --rm --network host -v "$root:/liquibase/changelog:ro" "$LIQUIBASE_IMG" \
      --url="$DB_URL" --username=postgres --password=qa \
      --search-path=/liquibase/changelog --changelog-file="$CHANGELOG" "${2:-update}"
  else
    docker run --rm --network host -v "$root/$MIG_DIR:/flyway/sql:ro" "$FLYWAY_IMG" \
      -url="$DB_URL" -user=postgres -password=qa -locations=filesystem:/flyway/sql "${2:-migrate}"
  fi
}
reset_db() {
  docker exec qa-db psql -U postgres -d postgres -q \
    -c "DROP DATABASE IF EXISTS qa WITH (FORCE);" -c "CREATE DATABASE qa;"
}
export -f migrate

# 1. Camino real de producción: base → head
if [ -n "${QA_BASE_REF:-}" ] && git rev-parse --verify -q "origin/$QA_BASE_REF" >/dev/null; then
  git worktree add --detach "$RUNNER_TEMP/base-src" "origin/$QA_BASE_REF" >/dev/null 2>&1
  qa run --suite "$S" --name "Migración incremental desde $QA_BASE_REF" -- \
    bash -c 'migrate "$1" && migrate "$2"' _ "$RUNNER_TEMP/base-src" "$PWD"
  git worktree remove --force "$RUNNER_TEMP/base-src" >/dev/null 2>&1 || true
else
  qa skip --suite "$S" --name "Migración incremental" --reason "Sin rama base"
fi

# 2. Esquema completo desde cero
reset_db
qa run --suite "$S" --name "Migración desde cero" -- bash -c 'migrate "$1"' _ "$PWD"

# 3. Reversibilidad (Liquibase / Alembic) o validación de checksums (Flyway)
if [ "$TOOL" = "alembic" ]; then
  qa run --suite "$S" --name "Reversibilidad (downgrade base → upgrade head)" -- \
    bash -c 'migrate "$1" downgrade base && migrate "$1" upgrade head' _ "$PWD"
elif [ "$TOOL" = "liquibase" ]; then
  reset_db
  qa run --suite "$S" --name "Reversibilidad (update-testing-rollback)" -- \
    bash -c 'migrate "$1" update-testing-rollback' _ "$PWD"
else
  qa run --suite "$S" --name "Validación de migraciones (flyway validate)" -- bash -c 'migrate "$1" validate' _ "$PWD"
fi

# 4. Pruebas de base de datos (pgTAP)
if [ ${#MOUNT[@]} -gt 0 ]; then
  qa run --suite "$S" --name "Pruebas de base de datos (pgTAP)" -- bash -c "
    docker exec qa-db bash -c 'apt-get update -qq && apt-get install -y -qq $PGTAP_PKG libtap-parser-sourcehandler-pgtap-perl >/dev/null' &&
    docker exec qa-db psql -U postgres -d qa -qc 'CREATE EXTENSION IF NOT EXISTS pgtap;' &&
    docker exec qa-db bash -c 'pg_prove -U postgres -d qa /qa-tests/*.sql'"
else
  qa skip --suite "$S" --name "Pruebas de base de datos (pgTAP)" --reason "No existe database.tests_dir"
fi

# 5. Planes de consulta críticos
qa db-explain --container qa-db
docker rm -f qa-db >/dev/null 2>&1 || true
