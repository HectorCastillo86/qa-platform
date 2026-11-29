# shellcheck shell=bash
# shellcheck disable=SC2034  # variables usadas por los scripts que cargan este archivo
# Entorno Java: elige wrapper de Maven/Gradle. Se carga con «source» desde la política.
if [ -f pom.xml ]; then
  JBUILD=maven
  MVN=(mvn -B -ntp)
  if [ -x ./mvnw ]; then MVN=(./mvnw -B -ntp); fi
else
  JBUILD=gradle
  GRADLE=(gradle --no-daemon)
  if [ -x ./gradlew ]; then GRADLE=(./gradlew --no-daemon); fi
fi
JACOCO="org.jacoco:jacoco-maven-plugin:${QA_JACOCO_VERSION:-0.8.12}"

# ¿Algún pom del proyecto declara este plugin?
pom_has() { grep -rqs --include=pom.xml "$1" . ; }
export JBUILD JACOCO
