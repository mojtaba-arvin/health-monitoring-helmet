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
AUTHOR_VIEW="$(jq -r '.author.login' <<<"$VIEW")"
BASE_SHA="$(jq -r '.baseRefOid' <<<"$VIEW")"
[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail "PR head no longer matches the event head; stale merge event"
[[ "$BASE_SHA" == "$EXPECTED_BASE" ]] || fail "PR base no longer matches the event base; stale merge event"
PR_REST="$(gh api "repos/$REPO/pulls/$PR")"
AUTHOR="$(jq -r '.user.login' <<<"$PR_REST")"
HEAD_REF="$(jq -r '.head.ref // empty' <<<"$PR_REST")"
HEAD_REPO="$(jq -r '.head.repo.full_name // empty' <<<"$PR_REST")"
[[ "$AUTHOR" == "$AUTHOR_VIEW" ]] || fail "PR author changed between GraphQL and REST admission reads"
[[ "$HEAD_REPO" == "$REPO" ]] || fail "PR head must be a branch in the same repository"
[[ "$(jq -r '.head.sha // empty' <<<"$PR_REST")" == "$HEAD" ]] || fail "REST PR head differs from the exact event head"
[[ "$(jq -r '.base.ref // empty' <<<"$PR_REST")" == "main" ]] || fail "REST PR base must be main"
[[ -n "$HEAD_REF" ]] || fail "PR head ref is unavailable"
IS_DEPENDABOT=0
case "$AUTHOR" in
  mojtaba-arvin)
    ;;
  dependabot[bot])
    IS_DEPENDABOT=1
    [[ "$HEAD_REF" == dependabot/* ]] || fail "Dependabot PR head must use the dependabot/ prefix"
    jq -e '[.labels[]?.name] as $labels |
      ($labels | index("dependencies") != null) and
      ($labels | index("allow-automation-commits") != null)' <<<"$PR_REST" >/dev/null ||
      fail "Dependabot PR requires dependencies and allow-automation-commits labels"
    ;;
  *)
    fail "PR author is not an admitted maintainer or Dependabot"
    ;;
esac
CURRENT_MAIN_SHA="$(gh api "repos/$REPO/commits/main" --jq '.sha')"
[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail "PR base is stale relative to current main; refresh from a maintainer-authored branch and rerun exact-head CI"
ISSUES="$(jq -r '.closingIssuesReferences[].number' <<<"$VIEW")"
if [[ "$IS_DEPENDABOT" -eq 1 ]]; then
  [[ -z "$ISSUES" ]] || fail "Dependabot PRs must not close task Issues"
else
  if [[ -z "$ISSUES" ]]; then
    # The one-time M0 bootstrap intentionally preserves Issue #4 as the live
    # closeout ledger instead of closing it. Require an explicit marker and
    # verify that ledger is still open; ordinary task PRs must close an Issue.
    BOOTSTRAP_MARKER="<!-- helmet-bootstrap:m0 issue:4 -->"
    grep -Fq "$BOOTSTRAP_MARKER" <<<"$(jq -r '.body // ""' <<<"$VIEW")" ||
      fail "maintainer PR must close a task Issue or carry the explicit M0 bootstrap marker"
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
fi
FILES="$(gh api --paginate "repos/$REPO/pulls/$PR/files" | jq -r '.[].filename')"
[[ -n "$FILES" ]] || fail "PR changes no files"
REQUIRES_CODE=0
REQUIRES_DOCS=0
NEED_SUPPLY_CHAIN=0
NEED_CONTAINER_IMAGE=0
NEED_CENTRAL_CONTAINER=0
NEED_FIRMWARE_MATRIX=0
NEED_RESPONDER_E2E=0
NEED_KICAD=0
while IFS= read -r FILE; do
  [[ -n "$FILE" ]] || continue
  case "$FILE" in
    docs/*|evidence/protocols/*) REQUIRES_DOCS=1 ;;
    *.md)
      case "$FILE" in
        firmware/*|hil/*|sim/*|contracts/*|proto/*|crates/*|tests/*|tools/*|.github/*) REQUIRES_CODE=1 ;;
        *) REQUIRES_DOCS=1 ;;
      esac
      ;;
    *) REQUIRES_CODE=1 ;;
  esac
  case "$FILE" in
    Cargo.toml|Cargo.lock|firmware/*|crates/*|requirements-trace.txt|pyproject.toml|Dockerfile|container/*|tools/*|security/*|tests/test_supply_chain_security.py|.github/dependabot.yml|.github/workflows/*|docs/security/release-signing.md)
      NEED_SUPPLY_CHAIN=1 ;;
  esac
  case "$FILE" in
    Dockerfile|Cargo.toml|Cargo.lock|.dockerignore|compose.yaml|container/*|dashboard/*|gateway/*|tools/*|security/*|tests/test_supply_chain_security.py|schemas/*|crates/*|requirements-trace.txt|VERSION|pyproject.toml|CHANGELOG.md|.github/workflows/container-image.yml|.github/workflows/product-release.yml)
      NEED_CONTAINER_IMAGE=1 ;;
  esac
  case "$FILE" in
    central/*|tools/central_container_smoke.sh|.github/workflows/ci-central-container.yml)
      NEED_CENTRAL_CONTAINER=1 ;;
  esac
  case "$FILE" in
    Cargo.toml|Cargo.lock|firmware/*|crates/*|tools/firmware_matrix.py|tools/release_signing/*|tools/supply_chain/*|docs/security/release-signing.md|security/*|tests/test_supply_chain_security.py|tests/test_release_workflow_signing.py|tests/test_signed_release_plan.py|.github/workflows/firmware-matrix.yml)
      NEED_FIRMWARE_MATRIX=1 ;;
  esac
  case "$FILE" in
    dashboard/responder/*|dashboard/server.py|dashboard/profile_simulation.*|dashboard/templates/profile_simulation.html|profiles/catalog.yaml|crates/helmet-py/*|crates/helmet-mock-adapters/*|Cargo.lock|dashboard/index.html|dashboard/i18n/*|central/app.py|central/incidents.py|central/notification_outbox.py|tests/e2e/*|tests/test_responder_app.py|.github/workflows/ci-responder-e2e.yml)
      NEED_RESPONDER_E2E=1 ;;
  esac
  case "$FILE" in
    docs/hardware/reference-designs/*|.github/workflows/kicad-reference-designs.yml|tools/kicad_reference_designs.py|tests/test_kicad_reference_designs.py|tests/test_nrf52840_max86141_reference.py|tests/test_stm32h7_icm42686_reference.py|tests/fixtures/kicad/*|docs/plan/tasks/m4-post-1090-hardware-sim.json|profiles/catalog.yaml|docs/plan/plan.yaml)
      NEED_KICAD=1 ;;
  esac
done <<<"$FILES"
if [[ "$IS_DEPENDABOT" -eq 1 ]]; then
  NEED_SUPPLY_CHAIN=1
fi
# A successful checks command is not enough: GitHub treats skipped workflows
# as non-failing. Require completed SUCCESS runs for this exact PR and head.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and (.event == "pull_request" or .event == "pull_request_target") and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)) |
    {id, name, path, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow() {
  local LABEL="${1:?require_workflow needs a label}"
  local WORKFLOW_PATH="${2:?require_workflow needs a workflow path}"
  local EVENT="${3:?require_workflow needs an event name}"
  local JOB="${4:?require_workflow needs a job name}"
  local RUN_ID
  RUN_ID="$(jq -r --arg path "$WORKFLOW_PATH" --arg event "$EVENT" --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" \
    '([.[] | select(.path == $path and .head_sha == $head and .event == $event and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base))] | sort_by(.created_at) | last | .id) // empty' \
    <<<"$RUNS")"
  [[ -n "$RUN_ID" ]] || fail "required workflow $LABEL has no run for this exact PR/head/base"
  local RUN_STATUS RUN_CONCLUSION
  RUN_STATUS="$(jq -r --argjson id "$RUN_ID" '[.[] | select(.id == $id)][0].status // "missing"' <<<"$RUNS")"
  RUN_CONCLUSION="$(jq -r --argjson id "$RUN_ID" '[.[] | select(.id == $id)][0].conclusion // "unknown"' <<<"$RUNS")"
  [[ "$RUN_STATUS" == "completed" && "$RUN_CONCLUSION" == "success" ]] ||
    fail "required workflow $LABEL is $RUN_STATUS/$RUN_CONCLUSION on this exact PR/head/base"
  local JOBS
  JOBS="$(gh api --paginate --slurp "repos/$REPO/actions/runs/$RUN_ID/jobs?per_page=100" |
    jq -c '[.[] | .jobs[]? | {name, status, conclusion, steps}]')"

  if [[ "$WORKFLOW_PATH" == ".github/workflows/firmware-matrix.yml" ]]; then
    jq -e '
      any(.[]; .name == "plan" and .status == "completed" and .conclusion == "success") and
      ([.[] | select(.name | startswith("build ("))] as $builds |
        ($builds | length) > 0 and
        all($builds[]; .status == "completed" and .conclusion == "success"))
    ' <<<"$JOBS" >/dev/null ||
      fail "firmware-matrix plan and every PR build matrix job must succeed; release-only signing is not a PR job"
  else
    jq -e --arg job "$JOB" --arg path "$WORKFLOW_PATH" --argjson requires_code "$REQUIRES_CODE" '
      any(.[]; .name == $job and .status == "completed" and .conclusion == "success" and
        ($requires_code == 0 or $path != ".github/workflows/ci-pr.yml" or $job != "t1" or
         any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success") or
         any(.steps[]?; .name == "Detect prior successful exact-head T1 check" and .status == "completed" and .conclusion == "success")))
    ' <<<"$JOBS" >/dev/null ||
      fail "required workflow job $LABEL/$JOB did not complete successfully on this PR head"
  fi

  # A reused T1 result is acceptable only when this run explicitly performed
  # exact-head reuse and an earlier run for the same PR/head/base actually
  # executed Supervisor T0. This prevents a reuse-only chain from becoming
  # its own evidence.
  if [[ "$REQUIRES_CODE" -eq 1 && "$WORKFLOW_PATH" == ".github/workflows/ci-pr.yml" && "$JOB" == "t1" ]]; then
    if ! jq -e 'any(.[]; .name == "t1" and any(.steps[]?; .name == "Supervisor T0: just check" and .status == "completed" and .conclusion == "success"))' <<<"$JOBS" >/dev/null; then
      jq -e 'any(.[]; .name == "t1" and any(.steps[]?; .name == "Detect prior successful exact-head T1 check" and .status == "completed" and .conclusion == "success"))' <<<"$JOBS" >/dev/null ||
        fail "T1 did not execute Supervisor T0 and did not record an exact-head reuse"
      local PRIOR_RUN_IDS
      PRIOR_RUN_IDS="$(jq -r --arg path "$WORKFLOW_PATH" --arg head "$HEAD" --arg base "$BASE_SHA" --arg pr "$PR" --arg current "$RUN_ID" '
        [.[] | select((.id | tostring) != $current and .path == $path and .head_sha == $head and .event == "pull_request" and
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

# Every PR must pass exact-head T1, Commit identity, and branch-name policy.
require_workflow "ci-pr" ".github/workflows/ci-pr.yml" "pull_request" "t1"
require_workflow "Commit identity" ".github/workflows/commit-identity.yml" "pull_request_target" "Commit identity"
require_workflow "Branch name enforcement" ".github/workflows/branch-name-enforcement.yml" "pull_request" "enforce"
[[ "$REQUIRES_DOCS" -eq 0 ]] || require_workflow "ci-docs" ".github/workflows/ci-docs.yml" "pull_request" "docs"
[[ "$NEED_SUPPLY_CHAIN" -eq 0 ]] || require_workflow "supply-chain" ".github/workflows/supply-chain.yml" "pull_request" "source-dependencies"
[[ "$NEED_CONTAINER_IMAGE" -eq 0 ]] || require_workflow "container-image" ".github/workflows/container-image.yml" "pull_request" "image"
[[ "$NEED_CENTRAL_CONTAINER" -eq 0 ]] || require_workflow "ci-central-container" ".github/workflows/ci-central-container.yml" "pull_request" "image-smoke"
[[ "$NEED_FIRMWARE_MATRIX" -eq 0 ]] || require_workflow "firmware-matrix" ".github/workflows/firmware-matrix.yml" "pull_request" "all-builds"
[[ "$NEED_RESPONDER_E2E" -eq 0 ]] || require_workflow "ci-responder-e2e" ".github/workflows/ci-responder-e2e.yml" "pull_request" "browser-e2e"
[[ "$NEED_KICAD" -eq 0 ]] || require_workflow "KiCad reference design validation" ".github/workflows/kicad-reference-designs.yml" "pull_request" "validate"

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
FINAL_VIEW="$(gh pr view "$PR" --repo "$REPO" --json state,isDraft,headRefOid,baseRefName,baseRefOid,author)"
FINAL_REST="$(gh api "repos/$REPO/pulls/$PR")"
[[ "$(jq -r '.state' <<<"$FINAL_VIEW")" == "OPEN" ]] || fail "PR changed state during final verification"
[[ "$(jq -r '.isDraft' <<<"$FINAL_VIEW")" == "false" ]] || fail "PR became draft during final verification"
[[ "$(jq -r '.baseRefName' <<<"$FINAL_VIEW")" == "main" ]] || fail "PR base changed during final verification"
[[ "$(jq -r '.headRefOid' <<<"$FINAL_VIEW")" == "$EXPECTED_HEAD" ]] || fail "PR head changed during final verification"
[[ "$(jq -r '.baseRefOid' <<<"$FINAL_VIEW")" == "$EXPECTED_BASE" ]] || fail "PR base changed during final verification"
[[ "$(jq -r '.user.login' <<<"$FINAL_REST")" == "$AUTHOR" ]] || fail "PR author changed during final verification"
[[ "$(jq -r '.head.repo.full_name // empty' <<<"$FINAL_REST")" == "$REPO" ]] || fail "PR head repository changed during final verification"
[[ "$(jq -r '.head.ref // empty' <<<"$FINAL_REST")" == "$HEAD_REF" ]] || fail "PR head ref changed during final verification"
[[ "$(jq -r '.head.sha // empty' <<<"$FINAL_REST")" == "$EXPECTED_HEAD" ]] || fail "REST PR head changed during final verification"
[[ "$(jq -r '.base.ref // empty' <<<"$FINAL_REST")" == "main" ]] || fail "REST PR base changed during final verification"
if [[ "$IS_DEPENDABOT" -eq 1 ]]; then
  [[ "$HEAD_REF" == dependabot/* ]] || fail "Dependabot head prefix changed during final verification"
  jq -e '[.labels[]?.name] as $labels |
    ($labels | index("dependencies") != null) and
    ($labels | index("allow-automation-commits") != null)' <<<"$FINAL_REST" >/dev/null ||
    fail "Dependabot admission labels changed during final verification"
fi
CURRENT_MAIN_SHA="$(gh api "repos/$REPO/commits/main" --jq '.sha')"
[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail "main advanced during final verification; refresh and rerun exact-head CI"
MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq '.mergeable')"
[[ "$MERGEABLE" == "true" ]] || fail "GitHub REST did not confirm mergeability"
# Re-read the exact-head workflow evidence after branch-update and head checks.
RUNS="$(gh api --paginate --slurp "repos/$REPO/actions/runs?head_sha=$HEAD&per_page=100" |
  jq -c --arg head "$HEAD" --arg pr "$PR" --arg base "$BASE_SHA" '[.[] | .workflow_runs[]? |
    select(.head_sha == $head and (.event == "pull_request" or .event == "pull_request_target") and
      any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)) |
    {id, name, path, status, conclusion, head_sha, event, pull_requests, created_at}]')"
require_workflow "ci-pr" ".github/workflows/ci-pr.yml" "pull_request" "t1"
require_workflow "Commit identity" ".github/workflows/commit-identity.yml" "pull_request_target" "Commit identity"
require_workflow "Branch name enforcement" ".github/workflows/branch-name-enforcement.yml" "pull_request" "enforce"
[[ "$REQUIRES_DOCS" -eq 0 ]] || require_workflow "ci-docs" ".github/workflows/ci-docs.yml" "pull_request" "docs"
[[ "$NEED_SUPPLY_CHAIN" -eq 0 ]] || require_workflow "supply-chain" ".github/workflows/supply-chain.yml" "pull_request" "source-dependencies"
[[ "$NEED_CONTAINER_IMAGE" -eq 0 ]] || require_workflow "container-image" ".github/workflows/container-image.yml" "pull_request" "image"
[[ "$NEED_CENTRAL_CONTAINER" -eq 0 ]] || require_workflow "ci-central-container" ".github/workflows/ci-central-container.yml" "pull_request" "image-smoke"
[[ "$NEED_FIRMWARE_MATRIX" -eq 0 ]] || require_workflow "firmware-matrix" ".github/workflows/firmware-matrix.yml" "pull_request" "all-builds"
[[ "$NEED_RESPONDER_E2E" -eq 0 ]] || require_workflow "ci-responder-e2e" ".github/workflows/ci-responder-e2e.yml" "pull_request" "browser-e2e"
[[ "$NEED_KICAD" -eq 0 ]] || require_workflow "KiCad reference design validation" ".github/workflows/kicad-reference-designs.yml" "pull_request" "validate"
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
