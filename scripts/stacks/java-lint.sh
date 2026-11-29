#!/usr/bin/env bash
# Buenas prácticas Java: ejecuta los analizadores que el proyecto ya configura (Checkstyle, SpotBugs, PMD).
# No impone reglas por defecto: sin analizadores configurados sale con 78 (omitido).
set -eo pipefail
# shellcheck source=/dev/null
source "$QA_PLATFORM_DIR/scripts/stacks/java-env.sh"

if [ "$JBUILD" = maven ]; then
  goals=()
  if pom_has maven-checkstyle-plugin; then goals+=(checkstyle:check); fi
  if pom_has spotbugs-maven-plugin; then goals+=(spotbugs:check); fi
  if pom_has maven-pmd-plugin; then goals+=(pmd:check); fi
  if [ ${#goals[@]} -eq 0 ]; then
    echo "No hay Checkstyle, SpotBugs ni PMD en el pom. Sonar y el revisor de prácticas cubren esta capa."
    exit 78
  fi
  "${MVN[@]}" -DskipTests compile "${goals[@]}"
else
  "${GRADLE[@]}" check -x test
fi
