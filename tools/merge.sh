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
command -v gh >/dev/null || fail "GitHub CLI is required"
command -v jq >/dev/null || fail "jq is required"
gh auth status >/dev/null 2>&1 || fail "GitHub CLI is not authenticated"
VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,author,labels,closingIssuesReferences,body)"
[[ "$(jq -r '.state' <<<"$VIEW")" == "OPEN" ]] || fail "PR is not open"
[[ "$(jq -r '.isDraft' <<<"$VIEW")" == "false" ]] || fail "draft PR cannot be merged"
[[ "$(jq -r '.baseRefName' <<<"$VIEW")" == "main" ]] || fail "PR must target main"
MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq '.mergeable')"
[[ "$MERGEABLE" == "true" ]] || fail "GitHub REST has not confirmed the PR is mergeable"
AUTHOR="$(jq -r '.author.login' <<<"$VIEW")"
HEAD="$(jq -r '.headRefOid' <<<"$VIEW")"
T0_MARKER="<!-- helmet-t0:${HEAD} -->"
COMMENTS_RAW="$(gh api --paginate "repos/$REPO/issues/$PR/comments")"
COMMENTS="$(jq -s 'add' <<<"$COMMENTS_RAW")"
T0_COMMENT="$(jq -r --arg marker "$T0_MARKER" '[.[] | select((.body // "") | contains($marker))] | last | .body // empty' <<<"$COMMENTS")"
IMPLEMENTER_ID=""
if [[ -n "$T0_COMMENT" ]]; then
  IMPLEMENTER_ID="$(sed -n 's/^implementer-id: //p' <<<"$T0_COMMENT" | head -n1)"
fi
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
  jq -e --arg name "$NAME" --arg job "$JOB" '
    any(.[]; .name == $job and .status == "completed" and .conclusion == "success" and
      ($name != "ci-pr" or $job != "t1" or
       any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success")))
  ' <<<"$JOBS" >/dev/null ||
    fail "required workflow job $NAME/$JOB (including exact-head supervisor T0) did not complete successfully on this PR head"
}
if [[ "$REQUIRES_CODE" -eq 1 ]]; then
  # ci-pr checks out the PR head SHA (not the synthetic merge ref) and runs the
  # canonical just check as a separate trusted supervisor step.
  require_workflow "ci-pr" "t1"
else
  # Docs-only PRs do not start ci-pr; they must carry local supervisor evidence.
  jq -e '[.labels[].name] | any(. == "t0-passed")' <<<"$VIEW" >/dev/null ||
    fail "docs-only PR lacks supervisor-verified T0 evidence"
  [[ -n "$T0_COMMENT" ]] || fail "docs-only PR has no SHA-bound T0 evidence comment"
  grep -Fq "T0 attestation (supervisor-owned)" <<<"$T0_COMMENT" || fail "T0 evidence was not issued by the supervisor"
  grep -Fq -- "- t0_verifier: orchestrator-supervisor" <<<"$T0_COMMENT" || fail "T0 verifier identity is missing"
  grep -Fq -- "- t0_head_sha: $HEAD" <<<"$T0_COMMENT" || fail "T0 evidence head SHA does not match PR head"
  grep -Fq -- "- t0_checkout_sha: $HEAD" <<<"$T0_COMMENT" || fail "supervisor did not verify the exact checked-out SHA"
  grep -Fq -- "- t0_command: just check" <<<"$T0_COMMENT" || fail "T0 command is not just check"
  grep -Fq -- "- t0_exit_code: 0" <<<"$T0_COMMENT" || fail "supervisor just check did not exit successfully"
  LOG_SHA="$(sed -n 's/^- t0_log_sha256: //p' <<<"$T0_COMMENT" | head -n1)"
  [[ "$LOG_SHA" =~ ^[0-9a-f]{64}$ ]] || fail "T0 log digest is missing or invalid"
  grep -Fq -- "- acceptance_tests_written_first: true" <<<"$T0_COMMENT" || fail "acceptance tests were not written first"
  [[ -n "$IMPLEMENTER_ID" ]] || fail "T0 evidence has no implementer identity"
fi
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
  if jq -e '[.labels[].name] | any(. == "human-gate" or . == "blocked-human")' <<<"$ISSUE_DATA" >/dev/null; then
    TASK_ID="$(sed -n 's/^<!-- helmet-plan:task:\([A-Z0-9-]*\) -->$/\1/p' <<<"$(jq -r '.body // ""' <<<"$ISSUE_DATA")" | head -n1)"
    [[ -n "$TASK_ID" ]] || fail "human-gated Issue #$ISSUE has no canonical task marker"
    APPROVAL_SCOPE="$(sed -n 's/^Approval scope: //p' <<<"$(jq -r '.body // ""' <<<"$VIEW")" | head -n1)"
    [[ -n "$APPROVAL_SCOPE" ]] || fail "human-gated PR must declare an exact Approval scope in its body"
    python3 "$ROOT/tools/human_approval.py" --repo "$REPO" --issue "$ISSUE" --pr "$PR" --head "$HEAD" --task "$TASK_ID" --scope "$APPROVAL_SCOPE" ||
      fail "human-gated Issue #$ISSUE lacks a valid owner approval for exact PR head $HEAD and declared scope"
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
  COMMENTS_RAW="$(gh api --paginate "repos/$REPO/issues/$PR/comments")"
  REVIEWS_RAW="$(gh api --paginate "repos/$REPO/pulls/$PR/reviews")"
  COMMENTS="$(jq -s 'add | map({login: .user.login, body: .body})' <<<"$COMMENTS_RAW")"
  REVIEWS="$(jq -s 'add | map({login: .user.login, body: .body, state: .state})' <<<"$REVIEWS_RAW")"
  COMBINED="$(jq -s '.[0] + .[1]' <(printf '%s\n' "$COMMENTS") <(printf '%s\n' "$REVIEWS"))"
  jq -e '[.labels[].name] | any(. == "agent-independent-review")' <<<"$VIEW" >/dev/null || fail "safety-relevant PR requires the agent-independent-review label"
  INDEPENDENT="$(jq -r --arg author "$AUTHOR" --arg head "$HEAD" --arg implementer "$IMPLEMENTER_ID" 'any(.[]; .login != $author and ((.body // "") | startswith("review: agent-independent-review")) and ((.body // "") | contains("reviewed_sha: " + $head)) and ((.body // "") | contains("implementer_id: " + $implementer)) and ((.body // "") | contains("independent: true")) and ((.body // "") | contains("test_result: passed")) and ((.body // "") | test("test_command: .+")) and ((.body // "") | test("reviewer_id: [A-Za-z0-9._:-]+\\n")) and (((.body // "") | contains("reviewer_id: " + $implementer + "\n")) | not))' <<<"$COMBINED")"
  [[ "$INDEPENDENT" == "true" ]] || fail "safety-relevant PR requires an exact-head independent reviewer comment from a non-author identity"
fi
# The exact-head ci-pr/ci-docs jobs were validated above. Do not use `gh pr checks`
# here: when invoked by the hosted merge workflow it would wait on itself.
gh pr update-branch "$PR" --repo "$REPO" >/dev/null
UPDATED="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName)"
[[ "$(jq -r '.state' <<<"$UPDATED")" == "OPEN" ]] || fail "PR changed state during update"
[[ "$(jq -r '.isDraft' <<<"$UPDATED")" == "false" ]] || fail "PR became draft during update"
[[ "$(jq -r '.baseRefName' <<<"$UPDATED")" == "main" ]] || fail "PR base changed during update"
MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq '.mergeable')"
[[ "$MERGEABLE" == "true" ]] || fail "GitHub REST has not confirmed mergeability after branch update"
NEW_HEAD="$(jq -r '.headRefOid' <<<"$UPDATED")"
if [[ "$NEW_HEAD" != "$HEAD" ]]; then
  fail "base update changed the PR head; rerun local T0 and refresh SHA-bound evidence before merging"
fi
FINAL_HEAD="$(gh pr view "$PR" --repo "$REPO" --json headRefOid --jq '.headRefOid')"
[[ "$FINAL_HEAD" == "$HEAD" ]] || fail "PR head changed during final verification"
# Re-read the exact-head workflow evidence after branch-update and head checks.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and .event == "pull_request" and
      any(.pull_requests[]?; .number == ($pr | tonumber))) |
    {id, name, status, conclusion, head_sha, event, pull_requests, created_at}]')"
if [[ "$REQUIRES_CODE" -eq 1 ]]; then require_workflow "ci-pr" "t1"; fi
if [[ "$REQUIRES_DOCS" -eq 1 ]]; then require_workflow "ci-docs" "docs"; fi
gh pr merge "$PR" --repo "$REPO" --squash --delete-branch
MERGED="$(gh pr view "$PR" --repo "$REPO" --json state --jq '.state')"
[[ "$MERGED" == "MERGED" ]] || fail "GitHub did not confirm merge"
printf 'merge-gate: PR #%s merged after exact-head checks\n' "$PR"
