#!/usr/bin/env bash
# Action Factory: abre un PR en cada repo con el pipeline de certificación.
# Variables: REPOS (org/repo separados por coma), PLATFORM_REF, AGENTS (true/false), QA_OWNERS,
# PERFIL (completo | unitarias), GH_TOKEN.
set -euo pipefail
ORG="${GITHUB_REPOSITORY_OWNER:?}"
BRANCH="qa/instalar-certificacion"
gh auth setup-git
git config --global user.name "qa-platform[bot]"
git config --global user.email "qa-platform@users.noreply.github.com"

IFS=',' read -ra TARGETS <<< "$REPOS"
for raw in "${TARGETS[@]}"; do
  repo="$(echo "$raw" | xargs)"
  [ -n "$repo" ] || continue
  echo "::group::$repo"
  work="$RUNNER_TEMP/factory/${repo//\//_}"
  rm -rf "$work"
  gh repo clone "$repo" "$work" -- --depth 1 --quiet
  pushd "$work" >/dev/null
  if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "Ya existe la rama $BRANCH; se omite."
    popd >/dev/null; echo "::endgroup::"; continue
  fi
  git switch -c "$BRANCH"
  FLAGS=()
  [ "${AGENTS:-false}" = "true" ] && FLAGS+=(--agents)
  [ -n "${QA_OWNERS:-}" ] && FLAGS+=(--qa-owners "$QA_OWNERS")
  FLAGS+=(--perfil "${PERFIL:-completo}")
  qa factory --repo-dir . --org "$ORG" --ref "${PLATFORM_REF:-v2}" "${FLAGS[@]}" | tee "$RUNNER_TEMP/factory.json"
  if [ -z "$(git status --porcelain)" ]; then
    echo "Sin cambios: el repo ya tiene el pipeline."
    popd >/dev/null; echo "::endgroup::"; continue
  fi
  git add -A
  git commit -qm "Instala certificación QA (qa-platform ${PLATFORM_REF:-v2})"
  git push -q -u origin "$BRANCH"
  gh pr create --title "QA: instala el pipeline de certificación" --body "$(cat <<EOF
Este PR fue generado por **Action Factory** de \`$ORG/qa-platform\`.

- \`.github/workflows/qa.yml\`: orquestador que llama a los workflows reutilizables (perfil \`${PERFIL:-completo}\`;
  \`unitarias\` corre solo pruebas unitarias, cobertura y mutación en cada PR).
- \`.github/workflows/qa-jira-relay.yml\`: relanza la certificación cuando Jira lo pide.
- \`.qa/policy.yml\`: sobrescrituras locales (stacks, app efímera, BD, umbrales). Puede exigir más que la
  plataforma, nunca menos: los mínimos de \`fiscalizacion\` se aplican igual.
- \`.github/CODEOWNERS\` (si se indicó un equipo de QA): los cambios de política y pipeline los aprueba QA.
- \`.github/workflows/qa-auditoria.yml\`: auditoría semanal de mutación sobre todo el código.

Después de fusionar, aplique el ruleset de la plataforma para exigir el check \`certificar / veredicto\`.

\`\`\`json
$(cat "$RUNNER_TEMP/factory.json")
\`\`\`
EOF
)"
  popd >/dev/null
  echo "::endgroup::"
done
