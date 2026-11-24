#!/usr/bin/env bash
set -euo pipefail
PR="${1:?usage: tools/merge.sh PR_NUMBER}"
REPO="${GITHUB_REPOSITORY:-mojtaba-arvin/health-monitoring-helmet}"
ROOT="$(git rev-parse --show-toplevel)"
LOCK="${ROOT}/.orchestrator/merge.lock"
mkdir -p "$(dirname "$LOCK")"
exec 9>"$LOCK"
flock -x 9
fail() { printf 'merge-gate: %s\n' "$*" >&2; exit 1; }
command -v gh >/dev/null || fail "GitHub CLI is required"
command -v jq >/dev/null || fail "jq is required"
gh auth status >/dev/null 2>&1 || fail "GitHub CLI is not authenticated"
VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,mergeable,author,labels,closingIssuesReferences)"
[[ "$(jq -r '.state' <<<"$VIEW")" == "OPEN" ]] || fail "PR is not open"
[[ "$(jq -r '.isDraft' <<<"$VIEW")" == "false" ]] || fail "draft PR cannot be merged"
jq -e '[.labels[].name] | any(. == "t0-passed")' <<<"$VIEW" >/dev/null || fail "PR lacks verified local T0 evidence"
[[ "$(jq -r '.baseRefName' <<<"$VIEW")" == "main" ]] || fail "PR must target main"
[[ "$(jq -r '.mergeable' <<<"$VIEW")" == "MERGEABLE" ]] || fail "PR is not currently mergeable"
AUTHOR="$(jq -r '.author.login' <<<"$VIEW")"
HEAD="$(jq -r '.headRefOid' <<<"$VIEW")"
T0_MARKER="<!-- helmet-t0:${HEAD} -->"
T0_COMMENT_OK="$(gh api "repos/$REPO/issues/$PR/comments" --jq --arg marker "$T0_MARKER" 'any(.[]; ((.body // "") | contains($marker)) and ((.body // "") | contains("t0_command: just check")) and ((.body // "") | contains("t0_exit_code: 0")) and ((.body // "") | contains("acceptance_tests_written_first: true")))' )"
[[ "$T0_COMMENT_OK" == "true" ]] || fail "PR has no SHA-bound successful T0 evidence comment"
if jq -e '[.labels[].name] | any(. == "human-gate" or . == "blocked-human")' <<<"$VIEW" >/dev/null; then
  fail "human-gated PR cannot be merged by the orchestrator"
fi
ISSUES="$(jq -r '.closingIssuesReferences[].number' <<<"$VIEW")"
[[ -n "$ISSUES" ]] || fail "PR must close at least one task Issue"
FILES="$(gh pr diff "$PR" --repo "$REPO" --name-only)"
while read -r ISSUE; do
  [[ -n "$ISSUE" ]] || continue
  ISSUE_DATA="$(gh issue view "$ISSUE" --repo "$REPO" --json state,labels,body,blockedBy)"
  [[ "$(jq -r '.state' <<<"$ISSUE_DATA")" == "OPEN" ]] || fail "linked task Issue #$ISSUE is not open"
  BLOCKERS="$(jq -r '.blockedBy[]?.number' <<<"$ISSUE_DATA")"
  while read -r BLOCKER; do
    [[ -n "$BLOCKER" ]] || continue
    BLOCKER_STATE="$(gh issue view "$BLOCKER" --repo "$REPO" --json state --jq '.state')"
    [[ "$BLOCKER_STATE" == "CLOSED" ]] || fail "linked Issue #$ISSUE is blocked by open Issue #$BLOCKER"
  done <<<"$BLOCKERS"
  if jq -e '[.labels[].name] | any(. == "human-gate" or . == "blocked-human")' <<<"$ISSUE_DATA" >/dev/null; then
    fail "linked Issue #$ISSUE is human-gated"
  fi
  if jq -e '[.labels[].name] | any(. == "research")' <<<"$ISSUE_DATA" >/dev/null; then
    ADR_PATHS="$(jq -r '.body' <<<"$ISSUE_DATA" | grep -Eo 'docs/adr/[A-Za-z0-9._/-]+\.md' || true)"
    [[ -n "$ADR_PATHS" ]] || fail "research Issue #$ISSUE has no declared ADR path"
    while read -r ADR_PATH; do
      [[ -n "$ADR_PATH" ]] || continue
      grep -Fxq "$ADR_PATH" <<<"$FILES" || fail "research PR must include its declared ADR: $ADR_PATH"
    done <<<"$ADR_PATHS"
  fi
done <<<"$ISSUES"
SAFETY=0
while IFS= read -r FILE; do
  case "$FILE" in
    crates/helmet-core/*|crates/helmet-proto/*|crates/helmet-hal/*|proto/*|evidence/protocols/*|firmware/*|*alert*|*fall*|*sensor*|*protocol*|contracts/sensors/*) SAFETY=1 ;;
  esac
done <<<"$FILES"
if [[ "$SAFETY" -eq 1 ]]; then
  COMMENTS="$(gh api "repos/$REPO/issues/$PR/comments" --jq '[.[] | {login: .user.login, body: .body}]')"
  REVIEWS="$(gh api "repos/$REPO/pulls/$PR/reviews" --jq '[.[] | {login: .user.login, body: .body, state: .state}]')"
  COMBINED="$(jq -s '.[0] + .[1]' <(printf '%s\n' "$COMMENTS") <(printf '%s\n' "$REVIEWS"))"
  jq -e '[.labels[].name] | any(. == "agent-independent-review")' <<<"$VIEW" >/dev/null || fail "safety-relevant PR requires the agent-independent-review label"
  INDEPENDENT="$(jq -r --arg author "$AUTHOR" 'any(.[]; .login != $author and ((.body // "") | startswith("review: agent-independent-review")))' <<<"$COMBINED")"
  [[ "$INDEPENDENT" == "true" ]] || fail "safety-relevant PR requires a separate agent-independent-review comment"
fi
gh pr checks "$PR" --repo "$REPO" >/dev/null || fail "PR checks are not all green"
gh pr update-branch "$PR" --repo "$REPO" >/dev/null
UPDATED="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,mergeable)"
[[ "$(jq -r '.state' <<<"$UPDATED")" == "OPEN" ]] || fail "PR changed state during update"
[[ "$(jq -r '.isDraft' <<<"$UPDATED")" == "false" ]] || fail "PR became draft during update"
[[ "$(jq -r '.baseRefName' <<<"$UPDATED")" == "main" ]] || fail "PR base changed during update"
[[ "$(jq -r '.mergeable' <<<"$UPDATED")" == "MERGEABLE" ]] || fail "PR is not mergeable after branch update"
NEW_HEAD="$(jq -r '.headRefOid' <<<"$UPDATED")"
if [[ "$NEW_HEAD" != "$HEAD" ]]; then
  fail "base update changed the PR head; rerun local T0 and refresh SHA-bound evidence before merging"
fi
FINAL_HEAD="$(gh pr view "$PR" --repo "$REPO" --json headRefOid --jq '.headRefOid')"
[[ "$FINAL_HEAD" == "$HEAD" ]] || fail "PR head changed during final verification"
gh pr checks "$PR" --repo "$REPO" >/dev/null || fail "final exact-head checks are not green"
gh pr merge "$PR" --repo "$REPO" --squash --delete-branch
MERGED="$(gh pr view "$PR" --repo "$REPO" --json state --jq '.state')"
[[ "$MERGED" == "MERGED" ]] || fail "GitHub did not confirm merge"
printf 'merge-gate: PR #%s merged after exact-head checks\n' "$PR"
