#!/usr/bin/env bash
# Pruebas de integración Java: Failsafe (Maven) o tarea integrationTest (Gradle). Sale con 78 si no hay.
set -eo pipefail
# shellcheck source=/dev/null
source "$QA_PLATFORM_DIR/scripts/stacks/java-env.sh"

if [ "$JBUILD" = maven ]; then
  if pom_has maven-failsafe-plugin; then
    # Omite las pruebas unitarias (ya corrieron en cobertura) y ejecuta solo *IT con Failsafe.
    "${MVN[@]}" verify -Dtest='QaNoUnitTests*' -Dsurefire.failIfNoSpecifiedTests=false -Djacoco.skip=true \
      -Dfailsafe.rerunFailingTestsCount="${QA_TEST_RETRIES:-2}"
  else
    echo "El proyecto no declara maven-failsafe-plugin: no hay pruebas de integración separadas."
    exit 78
  fi
else
  if "${GRADLE[@]}" -q tasks --all 2>/dev/null | grep -Eq '(^|:)integrationTest( |$)'; then
    "${GRADLE[@]}" integrationTest
  else
    echo "No existe la tarea integrationTest."
    exit 78
  fi
fi
