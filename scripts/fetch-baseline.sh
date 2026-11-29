#!/usr/bin/env bash
# Descarga el artefacto de línea base de la última ejecución exitosa (push) en una rama.
# Uso: fetch-baseline.sh <artefacto> <rama> <destino>. Requiere GH_TOKEN con actions:read.
set -uo pipefail
NAME="${1:?artefacto}"
BRANCH="${2:?rama}"
DEST="${3:?destino}"
mkdir -p "$DEST"
ids="$(gh run list --repo "$GITHUB_REPOSITORY" --workflow "${QA_WORKFLOW_NAME:?}" --branch "$BRANCH" \
  --event push --status success --limit 5 --json databaseId --jq '.[].databaseId' 2>/dev/null || true)"
for id in $ids; do
  if gh run download "$id" --repo "$GITHUB_REPOSITORY" -n "$NAME" -D "$DEST" >/dev/null 2>&1; then
    echo "Línea base «$NAME» tomada de la ejecución $id ($BRANCH)"
    exit 0
  fi
done
echo "Sin línea base «$NAME» para $BRANCH"
