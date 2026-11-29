# shellcheck shell=bash
# Entorno Python: detecta uv, Poetry o pip, instala dependencias y define pyrun_with.
# Se carga con «source» desde la política (prepare del stack python).
if [ -f uv.lock ]; then
  PYMGR=uv
  python -m pip install -q uv
  uv sync --all-extras --frozen
elif [ -f poetry.lock ]; then
  PYMGR=poetry
  python -m pip install -q poetry
  poetry install --no-interaction --all-extras
else
  PYMGR=pip
  python -m pip install -q --upgrade pip
  if [ -f requirements.txt ]; then python -m pip install -q -r requirements.txt; fi
  if [ -f requirements-dev.txt ]; then python -m pip install -q -r requirements-dev.txt; fi
  if [ -f pyproject.toml ]; then
    python -m pip install -q -e . || echo "::notice::pyproject.toml no es instalable como paquete; se continúa."
  fi
fi
export PYMGR

# pyrun_with "<paquetes extra>" <comando...>: ejecuta en el entorno del proyecto agregando herramientas.
pyrun_with() {
  local pkgs="$1"; shift
  local -a extra
  read -r -a extra <<< "$pkgs"
  case "$PYMGR" in
    uv)
      local -a args=()
      for p in "${extra[@]}"; do args+=(--with "$p"); done
      uv run "${args[@]}" "$@" ;;
    poetry)
      if [ ${#extra[@]} -gt 0 ]; then poetry run python -m pip install -q "${extra[@]}"; fi
      poetry run "$@" ;;
    *)
      if [ ${#extra[@]} -gt 0 ]; then python -m pip install -q "${extra[@]}"; fi
      "$@" ;;
  esac
}
export -f pyrun_with
