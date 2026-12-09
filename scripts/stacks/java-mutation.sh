#!/usr/bin/env bash
# Mutación Java con PIT solo sobre las clases cambiadas en el PR (todas con QA_MUTACION_COMPLETA=1). Requiere pitest-maven en el pom
# (o el plugin info.solidsoft.pitest en Gradle). Sale con 78 si no aplica.
set -eo pipefail
# shellcheck source=/dev/null
source "$QA_PLATFORM_DIR/scripts/stacks/java-env.sh"

COMPLETA="${QA_MUTACION_COMPLETA:-}"
if [ -z "$COMPLETA" ] && [ -z "${QA_BASE_REF:-}" ]; then
  echo "La mutación incremental corre en pull requests (necesita rama base)."
  exit 78
fi

if [ "$JBUILD" = maven ]; then
  if ! pom_has pitest-maven; then
    cat <<'EOF'
PIT no está configurado. Agregue al pom (build > plugins) y vuelva a ejecutar:

<plugin>
  <groupId>org.pitest</groupId>
  <artifactId>pitest-maven</artifactId>
  <version>1.30.2</version>
  <dependencies>
    <dependency>
      <groupId>org.pitest</groupId>
      <artifactId>pitest-junit5-plugin</artifactId>
      <version>1.2.3</version>
    </dependency>
  </dependencies>
</plugin>
EOF
    exit 78
  fi
  if [ -n "$COMPLETA" ]; then
    # Auditoría: PIT muta todas las clases del proyecto (targetClasses por defecto = groupId).
    echo "Auditoría de mutación: todas las clases de producción."
    "${MVN[@]}" test-compile org.pitest:pitest-maven:mutationCoverage \
      -DtimestampedReports=false -DoutputFormats=XML,HTML \
      -DfailWhenNoMutations=false -DmutationThreshold=0 -DcoverageThreshold=0
    exit 0
  fi
  mapfile -t files < <(git diff --name-only --relative --diff-filter=AM "origin/${QA_BASE_REF}...HEAD" -- '*.java' \
    | grep -E '(^|/)src/main/java/' || true)
  if [ ${#files[@]} -eq 0 ]; then
    echo "No hay clases Java de producción cambiadas."
    exit 78
  fi
  classes=()
  packages=()
  for f in "${files[@]}"; do
    fqcn="${f#*src/main/java/}"
    fqcn="${fqcn%.java}"
    fqcn="${fqcn//\//.}"
    classes+=("${fqcn}*")
    packages+=("${fqcn%.*}.*")
  done
  mapfile -t packages < <(printf '%s\n' "${packages[@]}" | sort -u)
  echo "Clases a mutar: ${classes[*]}"
  "${MVN[@]}" test-compile org.pitest:pitest-maven:mutationCoverage \
    -DtargetClasses="$(IFS=,; echo "${classes[*]}")" \
    -DtargetTests="$(IFS=,; echo "${packages[*]}")" \
    -DtimestampedReports=false -DoutputFormats=XML,HTML \
    -DfailWhenNoMutations=false -DmutationThreshold=0 -DcoverageThreshold=0
else
  if grep -qs "info.solidsoft.pitest" build.gradle build.gradle.kts; then
    "${GRADLE[@]}" pitest
  else
    echo "Gradle sin el plugin info.solidsoft.pitest: agregue id 'info.solidsoft.pitest' y outputFormats = ['XML', 'HTML']."
    exit 78
  fi
fi
