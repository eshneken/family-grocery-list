#!/usr/bin/env bash
set -euo pipefail

branch=automation/application-security
files=(.node-version Dockerfile package-lock.json)
title='fix: apply Node.js and npm security updates'
body='Daily scan of the current Node major and npm dependencies. Review the diff, scan results and CI before merging. This branch is regenerated from master. Merging deploys the app.'
if [[ ${1:-} == images ]]; then
  branch=automation/container-security
  files+=(deploy/{caddy,postgres,backup}/Dockerfile infra/cluster-foundation/variables.tf)
  title='fix: remediate high and critical container vulnerabilities'
  body="Review the ARM64 scans and smoke tests linked in the latest commit and check CI. This branch is regenerated from master. Merge deploys the app. Review and apply cluster-foundation separately for platform pins."
fi
if git diff --quiet -- "${files[@]}"; then
  echo "No automated changes." >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi

gh auth setup-git
git add -- "${files[@]}"
git diff --cached --check
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
if [[ ${1:-} == images ]]; then
  git commit -m "$title" -m "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
else
  git commit -m "$title"
fi

# Compare whole trees so an updated master refreshes the PR and reruns CI.
ref=refs/heads/$branch
previous=$(git ls-remote --heads origin "$ref" | cut -f1)
changed=true
if [[ -n "$previous" ]]; then
  git fetch --no-tags --depth=1 origin "$ref"
  if [[ "$(git show -s --format=%ae FETCH_HEAD)" != '41898282+github-actions[bot]@users.noreply.github.com' ]]; then
    echo '::error::Refusing to overwrite a manually edited branch.'
    exit 1
  fi
  if git diff --quiet FETCH_HEAD HEAD; then
    changed=false
  fi
fi
if [[ "$changed" == true ]]; then
  git push --force-with-lease="$ref:$previous" origin "HEAD:$ref"
fi

url=$(gh pr list --base master --head "$branch" --state open --json url --jq '.[0].url // empty')
if [[ -z "$url" ]]; then
  url=$(gh pr create --draft --base master --head "$branch" \
    --title "$title" --body "$body")
  changed=true
fi
echo "Security PR: $url" >> "$GITHUB_STEP_SUMMARY"

# GITHUB_TOKEN pushes do not trigger the repository's push-only CI.
if [[ "$changed" == true ]] || [[ "$(gh run list --workflow application-ci.yml --commit "$previous" --limit 1 --json databaseId --jq length)" == 0 ]]; then
  gh workflow run application-ci.yml --ref "$branch"
fi
