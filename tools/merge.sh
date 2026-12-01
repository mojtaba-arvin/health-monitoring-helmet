#!/usr/bin/env bash
set -euo pipefail
PR="${1:?usage: tools/merge.sh PR_NUMBER}"
REPO="${GITHUB_REPOSITORY:-mojtaba-arvin/health-monitoring-helmet}"
ROOT="$(git rev-parse --show-toplevel)"
# Use mkdir as a portable atomic lock across macOS and Linux.
# A concurrent invocation fails closed; remove the directory only after
# confirming no merge-gate process is still running.
LOCK_DIR="${ROOT}/.orchestrator/merge.lock.d"
mkdir -p "$(dirname "$LOCK_DIR")"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  printf 'merge-gate: another merge invocation holds %s; if stale, inspect processes and remove it manually\n' "$LOCK_DIR" >&2
  exit 1
fi
cleanup_lock() { rmdir "$LOCK_DIR" 2>/dev/null || true; }
trap cleanup_lock EXIT INT TERM
fail() { printf 'merge-gate: %s\n' "$*" >&2; exit 1; }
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
VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,baseRefOid,author,labels,closingIssuesReferences,body)"
[[ "$(jq -r '.state' <<<"$VIEW")" == "OPEN" ]] || fail "PR is not open"
[[ "$(jq -r '.isDraft' <<<"$VIEW")" == "false" ]] || fail "draft PR cannot be merged"
[[ "$(jq -r '.baseRefName' <<<"$VIEW")" == "main" ]] || fail "PR must target main"
AUTHOR="$(jq -r '.author.login' <<<"$VIEW")"
HEAD="$(jq -r '.headRefOid' <<<"$VIEW")"
BASE_SHA="$(jq -r '.baseRefOid' <<<"$VIEW")"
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
  jq -c --arg head "$HEAD" --arg pr "$PR" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber))) |
    {id, name, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow() {
  local NAME="$1"
  local JOB="$2"
  local RUN_ID
  RUN_ID="$(jq -r --arg name "$NAME" --arg head "$HEAD" --arg pr "$PR" \
    '([.[] | select(.name == $name and .head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber)))] | sort_by(.created_at) | last | .id) // empty' \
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
# The exact-head ci-pr/ci-docs jobs were validated above. Do not use `gh pr checks`
# here: when invoked by the hosted merge workflow it would wait on itself.
bash "$ROOT/tools/update_pr_branch_if_needed.sh" "$PR" "$REPO" "$HEAD" main ||
  fail "unable to update a stale PR branch safely; verify GitHub branch-update capability"
UPDATED="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName)"
[[ "$(jq -r '.state' <<<"$UPDATED")" == "OPEN" ]] || fail "PR changed state during update"
[[ "$(jq -r '.isDraft' <<<"$UPDATED")" == "false" ]] || fail "PR became draft during update"
[[ "$(jq -r '.baseRefName' <<<"$UPDATED")" == "main" ]] || fail "PR base changed during update"
# GitHub may briefly report false/null while recalculating mergeability after
# a safe branch update. Poll for a bounded interval; never merge unless the API
# explicitly confirms true. A genuine conflict remains fail-closed.
MERGEABLE=""
for attempt in $(seq 1 12); do
  MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq '.mergeable')"
  [[ "$MERGEABLE" == "true" ]] && break
  printf 'merge-gate: mergeability is %s after safe branch update (attempt %s/12); waiting 5 seconds\n' "$MERGEABLE" "$attempt" >&2
  sleep 5
done
[[ "$MERGEABLE" == "true" ]] ||
  fail "GitHub REST did not confirm mergeability after safe branch update (last value: $MERGEABLE)"
NEW_HEAD="$(jq -r '.headRefOid' <<<"$UPDATED")"
if [[ "$NEW_HEAD" != "$HEAD" ]]; then
  fail "base update changed the PR head; rerun exact-head CI after base update before merging"
fi
FINAL_HEAD="$(gh pr view "$PR" --repo "$REPO" --json headRefOid --jq '.headRefOid')"
[[ "$FINAL_HEAD" == "$HEAD" ]] || fail "PR head changed during final verification"
# Re-read the exact-head workflow evidence after branch-update and head checks.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber))) |
    {id, name, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow "ci-pr" "t1"
if [[ "$REQUIRES_DOCS" -eq 1 ]]; then require_workflow "ci-docs" "docs"; fi
gh pr merge "$PR" --repo "$REPO" --squash --delete-branch
MERGED="$(gh pr view "$PR" --repo "$REPO" --json state --jq '.state')"
[[ "$MERGED" == "MERGED" ]] || fail "GitHub did not confirm merge"
printf 'merge-gate: PR #%s merged after exact-head checks\n' "$PR"
