#!/usr/bin/env bash
set -euo pipefail
PR="${1:?usage: tools/merge.sh PR_NUMBER EXPECTED_HEAD_SHA EXPECTED_BASE_SHA}"
EXPECTED_HEAD="${2:?expected event head SHA is required}"
EXPECTED_BASE="${3:?expected event base SHA is required}"
[[ "$EXPECTED_HEAD" =~ ^[0-9a-f]{40}$ ]] || { printf 'merge-gate: invalid expected head SHA\n' >&2; exit 1; }
[[ "$EXPECTED_BASE" =~ ^[0-9a-f]{40}$ ]] || { printf 'merge-gate: invalid expected base SHA\n' >&2; exit 1; }
REPO="${GITHUB_REPOSITORY:-mojtaba-arvin/health-monitoring-helmet}"
ROOT="$(git rev-parse --show-toplevel)"
fail() { printf 'merge-gate: %s\n' "$*" >&2; exit 1; }
# Runner-local defense-in-depth lock. Cross-runner serialization is provided
# by the static GitHub Actions workflow concurrency group.
LOCK_DIR="${ROOT}/.orchestrator/merge.lock.d"
LOCK_WAIT_SECONDS="${MERGE_LOCK_WAIT_SECONDS:-240}"
[[ "$LOCK_WAIT_SECONDS" =~ ^[0-9]+$ ]] || fail "MERGE_LOCK_WAIT_SECONDS must be a non-negative integer"
mkdir -p "$(dirname "$LOCK_DIR")"
LOCK_ACQUIRED=0
for ((elapsed=0; elapsed<=LOCK_WAIT_SECONDS; elapsed+=2)); do
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    LOCK_ACQUIRED=1
    break
  fi
  sleep 2
done
[[ "$LOCK_ACQUIRED" -eq 1 ]] || fail "timed out waiting for another merge invocation to release $LOCK_DIR; inspect processes and stale lock ownership"
cleanup_lock() { rmdir "$LOCK_DIR" 2>/dev/null || true; }
trap cleanup_lock EXIT INT TERM
extract_owned_paths() {
  awk '
    tolower($0) ~ /^##[[:space:]]+paths owned[[:space:]]*$/ { owned=1; next }
    /^##[[:space:]]+/ { owned=0 }
    owned { print }
  '
}
command -v gh >/dev/null || fail "GitHub CLI is required"
command -v jq >/dev/null || fail "jq is required"
gh auth status >/dev/null 2>&1 || fail "GitHub CLI is not authenticated"
VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,baseRefOid,author,labels,closingIssuesReferences,body,mergedAt,mergeCommit)"
STATE="$(jq -r '.state' <<<"$VIEW")"
HEAD="$(jq -r '.headRefOid' <<<"$VIEW")"
MERGED_AT="$(jq -r '.mergedAt // empty' <<<"$VIEW")"
MERGE_SHA="$(jq -r '.mergeCommit.oid // empty' <<<"$VIEW")"
if [[ "$STATE" == "MERGED" ]]; then
  [[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail "already-merged PR head does not match this event"
  [[ -n "$MERGED_AT" && -n "$MERGE_SHA" ]] || fail "already-merged PR has no verified merge metadata"
  BEHIND="$(gh api "repos/$REPO/compare/$MERGE_SHA...main" --jq '.behind_by')"
  [[ "$BEHIND" == "0" ]] || fail "already-merged PR commit is not an ancestor of main"
  printf 'merge-gate: PR #%s already merged at exact event head (%s); idempotent success\n' "$PR" "$MERGE_SHA"
  exit 0
fi
[[ "$STATE" == "OPEN" ]] || fail "PR is closed without a verified merge"
[[ "$(jq -r '.isDraft' <<<"$VIEW")" == "false" ]] || fail "draft PR cannot be merged"
[[ "$(jq -r '.baseRefName' <<<"$VIEW")" == "main" ]] || fail "PR must target main"
AUTHOR="$(jq -r '.author.login' <<<"$VIEW")"
BASE_SHA="$(jq -r '.baseRefOid' <<<"$VIEW")"
[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail "PR head no longer matches the event head; stale merge event"
[[ "$BASE_SHA" == "$EXPECTED_BASE" ]] || fail "PR base no longer matches the event base; stale merge event"
CURRENT_MAIN_SHA="$(gh api "repos/$REPO/commits/main" --jq '.sha')"
[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail "PR base is stale relative to current main; refresh from a maintainer-authored branch and rerun exact-head CI"
ISSUES="$(jq -r '.closingIssuesReferences[].number' <<<"$VIEW")"
if [[ -z "$ISSUES" ]]; then
  # The one-time M0 bootstrap intentionally preserves Issue #4 as the live
  # closeout ledger instead of closing it. Require an explicit marker and
  # verify that ledger is still open; ordinary task PRs must close an Issue.
  BOOTSTRAP_MARKER="<!-- helmet-bootstrap:m0 issue:4 -->"
  grep -Fq "$BOOTSTRAP_MARKER" <<<"$(jq -r '.body // ""' <<<"$VIEW")" ||
    fail "PR must close a task Issue or carry the explicit M0 bootstrap marker"
  BOOTSTRAP_ISSUE="$(gh issue view 4 --repo "$REPO" --json state --jq '.state')"
  [[ "$BOOTSTRAP_ISSUE" == "OPEN" ]] ||
    fail "M0 bootstrap requires the existing Issue #4 ledger to remain open"
else
  while read -r ISSUE; do
    [[ -n "$ISSUE" ]] || continue
    gh issue view "$ISSUE" --repo "$REPO" --json number >/dev/null ||
      fail "linked task Issue #$ISSUE cannot be read"
  done <<<"$ISSUES"
fi
FILES="$(gh api --paginate "repos/$REPO/pulls/$PR/files" | jq -r '.[].filename')"
[[ -n "$FILES" ]] || fail "PR changes no files"
REQUIRES_CODE=0
REQUIRES_DOCS=0
while IFS= read -r FILE; do
  [[ -n "$FILE" ]] || continue
  case "$FILE" in
    docs/*|*.md|evidence/protocols/*) REQUIRES_DOCS=1 ;;
    *) REQUIRES_CODE=1 ;;
  esac
done <<<"$FILES"
# A successful checks command is not enough: GitHub treats skipped workflows
# as non-failing. Require completed SUCCESS runs for this exact PR and head.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)) |
    {id, name, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow() {
  local NAME="$1"
  local JOB="$2"
  local RUN_ID
  RUN_ID="$(jq -r --arg name "$NAME" --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" \
    '([.[] | select(.name == $name and .head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base))] | sort_by(.created_at) | last | .id) // empty' \
    <<<"$RUNS")"
  [[ -n "$RUN_ID" ]] || fail "required workflow $NAME has no run for this PR head"
  local JOBS
  JOBS="$(gh api --paginate --slurp "repos/$REPO/actions/runs/$RUN_ID/jobs?per_page=100" |
    jq -c '[.[] | .jobs[]? | {name, status, conclusion, steps}]')"
  jq -e --arg name "$NAME" --arg job "$JOB" --argjson requires_code "$REQUIRES_CODE" '
    any(.[]; .name == $job and .status == "completed" and .conclusion == "success" and
      ($requires_code == 0 or $name != "ci-pr" or $job != "t1" or
       any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success") or
       any(.steps[]?; .name == "Detect prior successful exact-head T1 check" and .status == "completed" and .conclusion == "success")))
  ' <<<"$JOBS" >/dev/null ||
    fail "required workflow job $NAME/$JOB did not complete successfully on this PR head (code changes also require supervisor T0)"

  # A reused T1 result is acceptable only when this run explicitly performed
  # exact-head reuse and an earlier run for the same PR/head/base actually
  # executed Supervisor T0. This prevents a reuse-only chain from becoming
  # its own evidence.
  if [[ "$REQUIRES_CODE" -eq 1 && "$NAME" == "ci-pr" && "$JOB" == "t1" ]]; then
    if ! jq -e 'any(.[]; .name == "t1" and any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success"))' <<<"$JOBS" >/dev/null; then
      jq -e 'any(.[]; .name == "t1" and any(.steps[]?; .name == "Detect prior successful exact-head T1 check" and .status == "completed" and .conclusion == "success"))' <<<"$JOBS" >/dev/null ||
        fail "T1 did not execute Supervisor T0 and did not record an exact-head reuse"
      local PRIOR_RUN_IDS
      PRIOR_RUN_IDS="$(jq -r --arg head "$HEAD" --arg base "$BASE_SHA" --arg pr "$PR" --arg current "$RUN_ID" '
        [.[] | select((.id | tostring) != $current and .name == "ci-pr" and .head_sha == $head and .event == "pull_request" and
          any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base))] |
        sort_by(.created_at) | reverse | .[].id
      ' <<<"$RUNS")"
      local PRIOR_T0_OK=0
      while read -r PRIOR_RUN_ID; do
        [[ -n "$PRIOR_RUN_ID" ]] || continue
        local PRIOR_JOBS
        PRIOR_JOBS="$(gh api --paginate --slurp "repos/$REPO/actions/runs/$PRIOR_RUN_ID/jobs?per_page=100" |
          jq -c '[.[] | .jobs[]? | {name, status, conclusion, steps}]')"
        if jq -e 'any(.[]; .name == "t1" and .status == "completed" and .conclusion == "success" and
          any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success"))' <<<"$PRIOR_JOBS" >/dev/null; then
          PRIOR_T0_OK=1
          break
        fi
      done <<<"$PRIOR_RUN_IDS"
      [[ "$PRIOR_T0_OK" -eq 1 ]] ||
        fail "exact-head reuse has no prior same-PR/head/base T1 run with executed Supervisor T0 evidence"
    fi
  fi
}
# Every PR must pass the exact-head required-check result. For code-bearing
# changes this includes the automated Supervisor T0 step; docs-only changes
# use the lightweight exact-head T1 result and still require ci-docs below.
require_workflow "ci-pr" "t1"
[[ "$REQUIRES_DOCS" -eq 0 ]] || require_workflow "ci-docs" "docs"
while read -r ISSUE; do
  [[ -n "$ISSUE" ]] || continue
  ISSUE_DATA="$(gh issue view "$ISSUE" --repo "$REPO" --json state,labels,body,blockedBy)"
  [[ "$(jq -r '.state' <<<"$ISSUE_DATA")" == "OPEN" ]] || fail "linked task Issue #$ISSUE is not open"
  BLOCKERS="$(jq -r '(.blockedBy.nodes // .blockedBy // [])[]? | .number? // empty' <<<"$ISSUE_DATA")"
  while read -r BLOCKER; do
    [[ -n "$BLOCKER" ]] || continue
    BLOCKER_STATE="$(gh issue view "$BLOCKER" --repo "$REPO" --json state --jq '.state')"
    [[ "$BLOCKER_STATE" == "CLOSED" ]] || fail "linked Issue #$ISSUE is blocked by open Issue #$BLOCKER"
  done <<<"$BLOCKERS"
  # Legacy human-gate labels are ignored; evidence, ADR, and dependency checks remain.
  if jq -e '[.labels[].name] | any(. == "research")' <<<"$ISSUE_DATA" >/dev/null; then
    ADR_PATHS="$(jq -r '.body' <<<"$ISSUE_DATA" | extract_owned_paths | grep -Eo 'docs/adr/[A-Za-z0-9._/-]+\.md' || true)"
    [[ -n "$ADR_PATHS" ]] || fail "research Issue #$ISSUE has no declared ADR path"
    while read -r ADR_PATH; do
      [[ -n "$ADR_PATH" ]] || continue
      grep -Fxq "$ADR_PATH" <<<"$FILES" || fail "research PR must include its declared ADR: $ADR_PATH"
    done <<<"$ADR_PATHS"
  fi
done <<<"$ISSUES"
# Never push a bot-authored branch update from the merge gate. A stale base
# requires a maintainer-authored refresh and fresh exact-head checks.
FINAL_VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,baseRefOid)"
[[ "$(jq -r '.state' <<<"$FINAL_VIEW")" == "OPEN" ]] || fail "PR changed state during final verification"
[[ "$(jq -r '.isDraft' <<<"$FINAL_VIEW")" == "false" ]] || fail "PR became draft during final verification"
[[ "$(jq -r '.baseRefName' <<<"$FINAL_VIEW")" == "main" ]] || fail "PR base changed during final verification"
[[ "$(jq -r '.headRefOid' <<<"$FINAL_VIEW")" == "$EXPECTED_HEAD" ]] || fail "PR head changed during final verification"
[[ "$(jq -r '.baseRefOid' <<<"$FINAL_VIEW")" == "$EXPECTED_BASE" ]] || fail "PR base changed during final verification"
CURRENT_MAIN_SHA="$(gh api "repos/$REPO/commits/main" --jq '.sha')"
[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail "main advanced during final verification; refresh and rerun exact-head CI"
MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq '.mergeable')"
[[ "$MERGEABLE" == "true" ]] || fail "GitHub REST did not confirm mergeability"
# Re-read the exact-head workflow evidence after branch-update and head checks.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)) |
    {id, name, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow "ci-pr" "t1"
if [[ "$REQUIRES_DOCS" -eq 1 ]]; then require_workflow "ci-docs" "docs"; fi
# Request native Auto-merge only after every repository-owned admission check above
# has passed. GitHub completes the merge when its required checks/queue conditions
# are satisfied; this gate never bypasses them.
# Keep the merged head ref for the separate, post-main-guard Gateway GH-005 retirement.
gh pr merge "$PR" --repo "$REPO" --auto --squash
MERGED_VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,headRefOid,mergedAt,mergeCommit,autoMergeRequest)"
MERGED="$(jq -r '.state' <<<"$MERGED_VIEW")"
MERGED_HEAD="$(jq -r '.headRefOid' <<<"$MERGED_VIEW")"
if [[ "$MERGED" == "OPEN" ]]; then
  AUTO_MERGE="$(jq -r '.autoMergeRequest != null' <<<"$MERGED_VIEW")"
  [[ "$AUTO_MERGE" == "true" ]] || fail "GitHub left the PR open without an enabled Auto-merge request"
  printf 'merge-gate: native squash Auto-merge enabled for PR #%s at validated head (%s); GitHub will complete it when required conditions are satisfied\n' "$PR" "$EXPECTED_HEAD"
  exit 0
fi
[[ "$MERGED" == "MERGED" ]] || fail "GitHub did not confirm merge or an active Auto-merge request"
[[ "$MERGED_HEAD" == "$EXPECTED_HEAD" ]] || fail "merged PR head differs from the validated event head"
MERGED_AT="$(jq -r '.mergedAt // empty' <<<"$MERGED_VIEW")"
MERGE_SHA="$(jq -r '.mergeCommit.oid // empty' <<<"$MERGED_VIEW")"
[[ -n "$MERGED_AT" && -n "$MERGE_SHA" ]] || fail "GitHub did not return merge metadata"
BEHIND="$(gh api "repos/$REPO/compare/$MERGE_SHA...main" --jq '.behind_by')"
[[ "$BEHIND" == "0" ]] || fail "merged commit is not an ancestor of main"
printf 'merge-gate: PR #%s merged after exact-head checks (%s)\n' "$PR" "$MERGE_SHA"
