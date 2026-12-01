#!/usr/bin/env bash
set -euo pipefail

PR="${1:?usage: update_pr_branch_if_needed.sh PR_NUMBER REPOSITORY HEAD_SHA [BASE_BRANCH]}"
REPO="${2:?repository is required}"
HEAD="${3:?PR head SHA is required}"
BASE="${4:-main}"

# Compare the PR head to the current base. With HEAD as the compare base and
# the target branch as compare head, ahead_by is the number of base commits
# missing from the PR branch.
BASE_AHEAD="$(gh api "repos/$REPO/compare/$HEAD...$BASE" --jq '.ahead_by')"
[[ "$BASE_AHEAD" =~ ^[0-9]+$ ]] || {
  printf 'merge-gate: GitHub returned an invalid base-ahead count: %s\n' "$BASE_AHEAD" >&2
  exit 1
}

if [[ "$BASE_AHEAD" -eq 0 ]]; then
  printf 'merge-gate: PR #%s already contains %s; skipping branch update\n' "$PR" "$BASE"
  exit 0
fi

if ! gh pr update-branch "$PR" --repo "$REPO" >/dev/null; then
  printf 'merge-gate: PR #%s is behind %s by %s commit(s), but GitHub could not update the branch; no history was rewritten\n' "$PR" "$BASE" "$BASE_AHEAD" >&2
  exit 1
fi
printf 'merge-gate: requested safe update of PR #%s from %s\n' "$PR" "$BASE"
