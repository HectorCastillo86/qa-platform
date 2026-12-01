#!/usr/bin/env bash
# Certificación de seguridad: secretos (Gitleaks), dependencias y configuración (Trivy),
# SBOM CycloneDX, SAST (Semgrep), IaC (Checkov, opcional) y DAST (OWASP ZAP baseline).
set -uo pipefail
S=seguridad
OUT="$QA_RESULTS_DIR/$S"
mkdir -p "$OUT" "$HOME/.cache/trivy"
chmod 777 "$OUT"
SEV="$(qa get security.severity)"
# Permite a git dentro de los contenedores leer el repo montado.
GITSAFE=(-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*')

# Secretos: en un PR solo los commits nuevos; en push, el árbol completo.
if [ -n "${QA_BASE_REF:-}" ]; then
  qa run --suite "$S" --name "Secretos en los commits del PR (Gitleaks)" -- \
    docker run --rm "${GITSAFE[@]}" -v "$PWD:/repo" "$(qa get images.gitleaks)" \
    git /repo --log-opts="origin/${QA_BASE_REF}..HEAD" --redact --no-banner
else
  qa run --suite "$S" --name "Secretos en el repositorio (Gitleaks)" -- \
    docker run --rm -v "$PWD:/repo" "$(qa get images.gitleaks)" dir /repo --redact --no-banner
fi

# Bases de datos de archivo versionadas (pueden contener datos reales). Se excluyen fixtures de pruebas.
DBFILES="$(git ls-files '*.db' '*.sqlite' '*.sqlite3' '*.db3' | grep -Ev '(^|/)(src/test|test|tests|fixtures)/' || true)"
if [ -n "$DBFILES" ]; then
  qa record --suite "$S" --name "Bases de datos versionadas en el repositorio" --status failure --non-blocking \
    --detail "Pueden exponer datos: $(echo "$DBFILES" | tr '\n' ' ')· agréguelas a .gitignore y elimínelas del historial"
fi

TRIVY=(docker run --rm -v "$PWD:/repo" -v "$HOME/.cache/trivy:/root/.cache/trivy" -v "$OUT:/out" "$(qa get images.trivy)")
TRIVY_FLAG=()
[ "$(qa get security.trivy_blocking)" = "true" ] || TRIVY_FLAG=(--non-blocking)
qa run --suite "$S" --name "Vulnerabilidades y configuración insegura (Trivy)" "${TRIVY_FLAG[@]}" -- \
  "${TRIVY[@]}" fs --scanners vuln,misconfig --severity "$SEV" --ignore-unfixed --exit-code 1 \
  --skip-dirs /repo/.qa-platform /repo
qa run --suite "$S" --name "SBOM CycloneDX" --non-blocking -- \
  "${TRIVY[@]}" fs --format cyclonedx --output /out/sbom.cdx.json --skip-dirs /repo/.qa-platform /repo

BASELINE=()
if [ -n "${QA_BASE_REF:-}" ]; then
  BASELINE=(--baseline-commit "$(git merge-base "origin/$QA_BASE_REF" HEAD)")
fi
# Semgrep deja todos los hallazgos en el SARIF (Code scanning) y solo bloquean las severidades de
# security.semgrep_block (ERROR, WARNING, INFO), leídas de su salida JSON.
SEMGREP_LEVELS="$(qa get security.semgrep_block)"
SEMGREP_EXCLUDE=(--exclude .qa-platform)
while IFS= read -r pattern; do
  [ -n "$pattern" ] && SEMGREP_EXCLUDE+=(--exclude "$pattern")
done < <(qa get security.semgrep_exclude | jq -r '.[]? // empty')
qa run --suite "$S" --name "Análisis estático de seguridad (Semgrep)" -- bash -c '
  docker run --rm "$@" && qa findings-gate --file "'"$OUT"'/semgrep.json" --levels "'"${SEMGREP_LEVELS:-ERROR,WARNING}"'"
' semgrep "${GITSAFE[@]}" -v "$PWD:/src" -v "$OUT:/out" -w /src "$(qa get images.semgrep)" \
  semgrep scan --config "$(qa get security.semgrep_config)" --metrics off \
  "${SEMGREP_EXCLUDE[@]}" --sarif-output=/out/semgrep.sarif --json-output=/out/semgrep.json "${BASELINE[@]}"

if [ "$(qa get security.checkov)" = "true" ]; then
  qa run --suite "$S" --name "Infraestructura como código (Checkov)" -- \
    docker run --rm -v "$PWD:/repo" "$(qa get images.checkov)" -d /repo --quiet --compact --skip-path .qa-platform
fi

if [ "$(qa get security.dast)" = "true" ] && [ "${QA_APP_UP:-false}" = "true" ]; then
  DAST_FLAG=()
  [ "$(qa get security.dast_blocking)" = "true" ] || DAST_FLAG=(--non-blocking)
  qa run --suite "$S" --name "DAST baseline (OWASP ZAP)" "${DAST_FLAG[@]}" -- \
    docker run --rm --network host -v "$OUT:/zap/wrk:rw" "$(qa get images.zap)" \
    zap-baseline.py -t "$QA_BASE_URL" -r zap.html -J zap.json -I
else
  qa skip --suite "$S" --name "DAST baseline (OWASP ZAP)" --reason "Aplicación no disponible o security.dast=false"
fi
