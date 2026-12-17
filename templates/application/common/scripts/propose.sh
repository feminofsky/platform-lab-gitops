#!/usr/bin/env bash
set -euo pipefail
repo=feminofsky/platform-lab-gitops
file=teams/__TEAM__/__NS__/__NAME__/kustomization.yaml
[[ "$GITHUB_REPOSITORY" == feminofsky/__APP__ && "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]
branch="release/__APP__-$GITHUB_SHA"
scripts/render.sh "$1" > "$RUNNER_TEMP/proposal.yaml"

# Never propose an old run over a newer release.
latest=$(git ls-remote --exit-code https://github.com/feminofsky/__APP__.git refs/heads/main)
if [[ "${latest%%[[:space:]]*}" != "$GITHUB_SHA" ]]; then
  echo 'Superseded by a newer main commit. Skipping promotion.' | tee -a "$GITHUB_STEP_SUMMARY"
  exit 0
fi
# Scope Git authentication to this job. No stored credentials or global Git changes.
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=credential.helper GIT_CONFIG_VALUE_0=''
export GIT_CONFIG_KEY_1=credential.https://github.com.helper GIT_CONFIG_VALUE_1='!gh auth git-credential'
git clone --no-tags --depth 1 --branch main "https://github.com/$repo.git" "$RUNNER_TEMP/catalog"
cd "$RUNNER_TEMP/catalog"
for path in teams teams/__TEAM__ teams/__TEAM__/__NS__ teams/__TEAM__/__NS__/__NAME__ "$file"; do
  [[ ! -L "$path" ]] || exit 1
done
if cmp -s "$RUNNER_TEMP/proposal.yaml" "$file"; then
  echo 'Catalog main already contains this release.' | tee -a "$GITHUB_STEP_SUMMARY"
  exit 0
fi

# Look up closed PRs too. A retry must never reopen a declined proposal.
previous=$(gh pr list --repo "$repo" --head "$branch" --base main --state all \
  --json url,state,isCrossRepository --jq '[.[] | select(.isCrossRepository == false)][0] | if . then .state + " " + .url else "" end')
if [[ -n "$previous" ]]; then
  echo "Existing proposal left unchanged: $previous" | tee -a "$GITHUB_STEP_SUMMARY"
  exit 0
fi

remote=$(git ls-remote origin "refs/heads/$branch")
if [[ -n "$remote" ]]; then
  # The previous attempt may have pushed successfully before PR creation failed.
  git fetch --depth 1 origin "refs/heads/$branch"
  if [[ "$(git diff --name-only HEAD FETCH_HEAD)" != "$file" ]] ||
      [[ "$(git ls-tree FETCH_HEAD -- "$file")" != "100644 blob "* ]] ||
      ! git show "FETCH_HEAD:$file" | cmp - "$RUNNER_TEMP/proposal.yaml"; then
    echo 'Existing branch differs from the expected single-file change. Review it manually.' >&2
    exit 1
  fi
else
  # Keep hand-edited overlays intact. A promotion may change only the digest.
  if [[ -e "$file" ]]; then
    old=$(sed -n 's|^ *value: ghcr.io/feminofsky/__APP__@||p' "$file")
    if [[ ! "$old" =~ ^sha256:[a-f0-9]{64}$ ]] ||
        ! sed "s/$old/$1/g" "$file" | cmp -s - "$RUNNER_TEMP/proposal.yaml"; then
      echo 'The catalog overlay has custom changes. Review the release artifact manually.' >&2
      exit 1
    fi
  fi
  git switch -c "$branch"
  mkdir -p "$(dirname "$file")"
  cp "$RUNNER_TEMP/proposal.yaml" "$file"
  git add -- "$file"
  git -c user.name="$APP_SLUG[bot]" -c user.email="$APP_SLUG[bot]@users.noreply.github.com" \
    commit -m "Promote __APP__ ${GITHUB_SHA:0:12} to __NS__"
  git push origin "HEAD:refs/heads/$branch"
fi

gh pr create --repo "$repo" --base main --head "$branch" \
  --title "__APP__ ${GITHUB_SHA:0:12}" \
  --body "Signed image ghcr.io/feminofsky/__APP__@$1

Source https://github.com/$GITHUB_REPOSITORY/commit/$GITHUB_SHA
Evidence https://github.com/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID

Review the digest and catalog check before merging. Argo CD tracks catalog main." | tee -a "$GITHUB_STEP_SUMMARY"
