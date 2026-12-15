#!/usr/bin/env bash
# Validación local de cobertura y mutación con las mismas reglas del pipeline (política central + .qa/policy.yml).
# Se ejecuta desde cualquier carpeta del aplicativo, con una copia local de qa-platform:
#   bash ../qa-platform/scripts/qa-local.sh [--base main] [--solo cobertura|mutacion] [--completa] [--sin-fetch]
# Mide lo mismo que el PR: los commits de la rama actual contra origin/<base>. Sale con 1 si un control
# bloqueante falla. El pipeline del PR sigue siendo la fuente oficial del veredicto.
set -eo pipefail

usage() {
  cat <<'EOF'
Uso: qa-local.sh [opciones]
  --base RAMA     Rama destino del PR (por defecto, la rama principal de origin)
  --solo SUITE    cobertura | mutacion (por defecto, las dos)
  --completa      Mutación sobre todo el código, como la auditoría semanal (más lenta)
  --sin-fetch     No actualiza origin/<base> antes de comparar
EOF
}

PLATFORM="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="" SOLO="" COMPLETA="" FETCH=1
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE="${2:?Falta la rama después de --base}"; shift 2 ;;
    --solo) SOLO="${2:?Falta la suite después de --solo}"; shift 2 ;;
    --completa) COMPLETA=1; shift ;;
    --sin-fetch) FETCH=""; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Opción desconocida: $1" >&2; usage >&2; exit 2 ;;
  esac
done
case "$SOLO" in
  ""|cobertura|mutacion) ;;
  *) echo "--solo acepta cobertura o mutacion" >&2; exit 2 ;;
esac

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "Ejecute el script dentro del repositorio del aplicativo." >&2; exit 2; }
cd "$ROOT"
if [ "$ROOT" = "$PLATFORM" ]; then
  echo "Ejecute el script desde el repositorio del aplicativo, no desde qa-platform." >&2
  exit 2
fi

# Rama destino y comparación, igual que en el PR (origin/<base>...HEAD).
if [ -z "$BASE" ]; then
  BASE="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  BASE="${BASE#origin/}"
  BASE="${BASE:-main}"
fi
if [ -n "$FETCH" ]; then
  git fetch --quiet origin "$BASE" || echo "Aviso: no se pudo actualizar origin/$BASE; se usa la copia local."
fi
if ! git rev-parse --verify --quiet "origin/$BASE" >/dev/null; then
  echo "No existe origin/$BASE. Indique la rama destino con --base." >&2
  exit 2
fi
HEAD_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Aviso: hay cambios sin commit. Las pruebas los ejecutan, pero el «código nuevo» se calcula con los commits"
  echo "de la rama contra origin/$BASE, igual que en el PR. Haga commit para que cuenten."
fi

# Python del proyecto: python-env.sh instala dependencias con pip; sin entorno virtual irían al Python del sistema.
if { [ -f pyproject.toml ] || [ -f requirements.txt ] || [ -f setup.py ]; } \
  && [ ! -f uv.lock ] && [ ! -f poetry.lock ] && [ -z "${VIRTUAL_ENV:-}" ]; then
  echo "Proyecto Python sin entorno virtual activo. Active uno antes de validar:" >&2
  echo "  python3 -m venv .venv && source .venv/bin/activate" >&2
  exit 2
fi

# CLI qa en un entorno propio (no toca el Python del proyecto).
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/qa-local"
VENV="$CACHE/venv"
STAMP="$VENV/.requirements"
if [ ! -x "$VENV/bin/python" ] || ! cmp -s "$PLATFORM/requirements.txt" "$STAMP"; then
  echo "Preparando el CLI qa en $VENV ..."
  mkdir -p "$CACHE"
  python3 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$PLATFORM/requirements.txt"
  cp "$PLATFORM/requirements.txt" "$STAMP"
fi

RESULTS="$ROOT/.qa-local"
rm -rf "$RESULTS"
mkdir -p "$RESULTS/.bin"
grep -qsx ".qa-local/" "$ROOT/.git/info/exclude" || echo ".qa-local/" >> "$ROOT/.git/info/exclude"
# shellcheck disable=SC2016  # $PYTHONPATH y "$@" se expanden cuando corre el wrapper, no aquí
printf '#!/usr/bin/env bash\nPYTHONPATH="%s${PYTHONPATH:+:$PYTHONPATH}" exec "%s" -m qa "$@"\n' "$PLATFORM" "$VENV/bin/python" > "$RESULTS/.bin/qa"
chmod +x "$RESULTS/.bin/qa"

export PATH="$RESULTS/.bin:$PATH"
export QA_PLATFORM_DIR="$PLATFORM" QA_RESULTS_DIR="$RESULTS" QA_PY="$VENV/bin/python"
export QA_BASE_REF="$BASE" QA_HEAD_REF="$HEAD_BRANCH"
if [ -n "$COMPLETA" ]; then export QA_MUTACION_COMPLETA=1; fi

echo "Validando $HEAD_BRANCH contra origin/$BASE con la política de $(git -C "$PLATFORM" describe --tags --always 2>/dev/null || echo qa-platform)"
UMBRALES="$(qa get "coverage.branches.$BASE" 2>/dev/null || true)"
if [ -n "$UMBRALES" ]; then echo "Umbrales de cobertura para la rama $BASE: $UMBRALES"; fi

if [ -z "$SOLO" ] || [ "$SOLO" = cobertura ]; then
  qa exec-stack --suite cobertura --kind coverage --name "Pruebas unitarias"
  mkdir -p "$RESULTS/cobertura"
  qa coverage collect --out "$RESULTS/cobertura/coverage.xml"
  qa coverage gate --coverage "$RESULTS/cobertura/coverage.xml" > "$RESULTS/cobertura/gate.log"
fi
if [ -z "$SOLO" ] || [ "$SOLO" = mutacion ]; then
  qa exec-stack --suite mutacion --kind mutation --name "Mutantes"
  qa mutation-gate
fi
qa local-report
