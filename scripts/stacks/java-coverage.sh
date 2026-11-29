#!/usr/bin/env bash
# Pruebas unitarias Java con cobertura JaCoCo. Si el proyecto no declara JaCoCo, se inyecta sin tocar el build.
# Reintenta hasta 2 veces las pruebas fallidas: las que pasan al reintentar quedan como <flakyFailure>.
set -eo pipefail
RETRY=(-Dsurefire.rerunFailingTestsCount="${QA_TEST_RETRIES:-2}")
# shellcheck source=/dev/null
source "$QA_PLATFORM_DIR/scripts/stacks/java-env.sh"

if [ "$JBUILD" = maven ]; then
  if pom_has jacoco-maven-plugin; then
    "${MVN[@]}" verify "${RETRY[@]}"
  else
    echo "::notice::JaCoCo no está en el pom; se inyecta $JACOCO"
    "${MVN[@]}" "$JACOCO:prepare-agent" verify "$JACOCO:report" "${RETRY[@]}"
  fi
else
  "${GRADLE[@]}" --init-script "$QA_PLATFORM_DIR/scripts/stacks/jacoco.init.gradle" test jacocoTestReport
fi
