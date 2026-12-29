import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class CiWorkflowTests(unittest.TestCase):
    def test_draft_prs_skip_t1_and_exact_head_is_checked(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.pull_request.draft == false", workflow)
        self.assertIn("types: [opened, ready_for_review, synchronize, reopened, labeled, unlabeled]", workflow)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", workflow)
        self.assertIn("Supervisor T0: just check", workflow)
        self.assertIn("bash tools/ci_check.sh", workflow)
        self.assertIn("\n  t1:", workflow)

    def test_all_pull_requests_keep_a_lightweight_required_check(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", workflow)
        self.assertNotIn("paths:", workflow)
        self.assertIn("Classify changed paths", workflow)
        self.assertIn("needs.classify.outputs.suite", workflow)
        self.assertIn("T1_SUITE: ${{ needs.classify.outputs.suite }}", workflow)
        self.assertIn('bash tools/ci_check.sh "$T1_SUITE"', workflow)
        self.assertIn("Documentation-only required-check result", workflow)
        self.assertIn("needs.classify.outputs.docs_only", workflow)
        self.assertIn("Fail closed if path classification failed", workflow)

    def test_t1_installs_rust_for_python_rust_or_full_suites(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("needs.classify.outputs.suite == 'python' || needs.classify.outputs.suite == 'rust' || needs.classify.outputs.suite == 'full'", workflow)

    def test_python_and_full_suites_install_embedded_target_for_cross_target_tests(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        target_step = workflow.split("name: Install embedded Rust target required by Python contract tests", 1)[1].split(
            "name: Read pinned Go toolchain version", 1
        )[0]
        self.assertIn("needs.classify.outputs.suite == 'python' || needs.classify.outputs.suite == 'full'", target_step)
        self.assertIn("rustup toolchain install 1.88.0 --profile minimal --component rustfmt --component clippy", workflow)
        self.assertIn("needs.classify.outputs.suite == 'python' || needs.classify.outputs.suite == 'rust' || needs.classify.outputs.suite == 'full'", workflow)
        self.assertLess(
            workflow.index("name: Install Rust"),
            workflow.index("name: Install embedded Rust target required by Python contract tests"),
        )
        self.assertIn("rustup target add --toolchain 1.88.0 thumbv8m.main-none-eabihf", target_step)
        self.assertLess(
            workflow.index("Install embedded Rust target required by Python contract tests"),
            workflow.index("Supervisor T0: just check"),
        )

    def test_t1_installs_pinned_go_for_python_or_full_suites(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        tool_versions = (ROOT / "deploy" / "secrets" / "tool-versions.env").read_text(encoding="utf-8")
        self.assertIn("actions/setup-go@", workflow)
        self.assertIn("needs.classify.outputs.suite == 'python' || needs.classify.outputs.suite == 'full'", workflow)
        self.assertIn("GO_VERSION=1.25.8", tool_versions)

    def test_cache_is_lockfile_and_toolchain_keyed(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("actions/cache@", workflow)
        self.assertIn("hashFiles('Cargo.lock')", workflow)
        self.assertIn("rust-1.88.0", workflow)
        self.assertIn("target", workflow)
        cache_key = next(line for line in workflow.splitlines() if line.strip().startswith("key:"))
        self.assertNotIn("head.sha", cache_key)
        self.assertNotIn("~/.rustup/toolchains", workflow)

    def test_no_apt_or_redundant_post_check_steps(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertNotIn("apt-get update", workflow)
        self.assertNotIn("Install just", workflow)
        self.assertNotIn("Manifest-generated result tables", workflow)
        self.assertNotIn("Documentation integrity", workflow)

    def test_newer_pr_revision_cancels_stale_work_and_t1_uses_fifo_queue(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertNotIn("  push:", workflow)
        self.assertIn("cancel-in-progress: true", workflow)
        self.assertIn("group: ci-${{ github.event.pull_request.number }}", workflow)
        self.assertIn("github.event.pull_request.head.sha", workflow)
        self.assertNotIn("group: ci-t1-", workflow)
        self.assertNotIn("cancel-in-progress: false", workflow)
        self.assertIn("Wait for FIFO T1 slot admission", workflow)
        self.assertIn("python3 tools/ci_t1_queue.py wait", workflow)
        self.assertIn("timeout-minutes: 360", workflow)
        self.assertNotIn("actions: read", workflow)
        self.assertIn("checks: read", workflow)
        self.assertIn("pull-requests: read", workflow)

    def test_t1_reuses_only_successful_exact_head_and_base_results(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("Detect prior successful exact-head T1 check", workflow)
        self.assertIn('check.get("head_sha") == head', workflow)
        self.assertIn('pr.get("number") == int(pr_number)', workflow)
        self.assertIn('pr.get("base", {}).get("sha") == base', workflow)
        self.assertIn('check.get("conclusion") == "success"', workflow)
        self.assertIn("REQUIRE_EVIDENCE", workflow)
        self.assertIn("steps.reuse.outputs.reuse != 'true'", workflow)

    def test_t1_reuse_lookup_failure_falls_back_to_full_validation(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        reuse_step = workflow.split("name: Detect prior successful exact-head T1 check", 1)[1].split(
            "name: Checkout exact PR head", 1
        )[0]
        self.assertIn('elif ! gh api "repos/$GH_REPO/commits/$EXPECTED_HEAD_SHA/check-runs?per_page=100"', reuse_step)
        self.assertIn('echo "reuse=false" >> "$GITHUB_OUTPUT"', reuse_step)
        self.assertIn("full validation", reuse_step)
        self.assertIn("except Exception as exc", reuse_step)
        self.assertIn('if [[ "$REQUIRE_EVIDENCE" == "true" ]]', reuse_step)

    def test_docs_cache_lookup_failure_falls_back_to_full_docs_validation(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        reuse_step = workflow.split("name: Detect prior successful exact-head docs check", 1)[1].split(
            "name: Documentation integrity", 1
        )[0]
        self.assertIn('if ! gh api "repos/$GH_REPO/commits/$EXPECTED_HEAD_SHA/check-runs?per_page=100"', reuse_step)
        self.assertIn('echo "reuse=false" >> "$GITHUB_OUTPUT"', reuse_step)
        self.assertIn("full documentation validation", reuse_step)
        self.assertIn("full documentation integrity and traceability checks", reuse_step)
        self.assertIn("except Exception as exc", reuse_step)

    def test_second_vendor_bsp_lock_artifact_is_optional(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        artifact_step = workflow.split("name: Upload second-vendor BSP dependency lock", 1)[1].split(
            "name: Evidence manifest and claims gate", 1
        )[0]
        self.assertIn("hashFiles('crates/helmet-bsp-second-vendor/Cargo.lock') != ''", artifact_step)
        self.assertIn("if-no-files-found: ignore", artifact_step)

    def test_docs_reuses_only_successful_exact_head_and_base_results(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("Detect prior successful exact-head docs check", workflow)
        self.assertIn('check.get("head_sha") == head', workflow)
        self.assertIn('pr.get("base", {}).get("sha") == base', workflow)
        self.assertIn('check.get("conclusion") == "success"', workflow)

    def test_docs_workflow_cancels_stale_revisions_per_pr(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("group: ci-docs-${{ github.event.pull_request.number }}", workflow)
        self.assertIn("cancel-in-progress: true", workflow)

    def test_docs_workflow_remains_a_separate_required_validation_path(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("docs/**", workflow)
        self.assertIn("**/*.md", workflow)
        self.assertIn("Documentation integrity", workflow)
        self.assertIn("Requirements and hazard traceability", workflow)

    def test_lean_and_frozen_admission_requires_slot_one(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE == 'normal'", workflow)
        self.assertIn("vars.CI_MODE == 'lean' && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)
        self.assertIn("vars.CI_MODE == 'frozen' && contains(github.event.pull_request.labels.*.name, 'ci-allow') && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)

    def test_ci_slot_policy_preserves_unverified_mode_fail_closed(self):
        adr = (ROOT / "docs" / "adr" / "0014-owner-scope-and-ci-admission.md").read_text(encoding="utf-8")
        self.assertIn("Supersedes: ADR 0001", adr)
        self.assertIn("ci-slot-1", adr)
        self.assertIn("ci-slot-2", adr)
        self.assertIn("Unverified mode admits no new T1 work", adr)
        self.assertIn("Issue #4", adr)

    def test_plan_seeder_runs_only_on_main_with_least_privilege(self):
        workflow = (WORKFLOWS / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("push:\n    branches: [main]", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertIn("issues: write", workflow)
        self.assertIn("pull-requests: read", workflow)
        self.assertIn("python3 tools/seed-plan.py", workflow)
        self.assertIn("--task M0-BOOTSTRAP --close", workflow)
        self.assertIn("--task M0-ENTRY --close", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_m1_evaluation_uses_container_git_metadata_and_bash(self):
        workflow = (WORKFLOWS / "m1-evaluation.yml").read_text(encoding="utf-8")
        self.assertIn('git config --global --add safe.directory "$GITHUB_WORKSPACE"', workflow)
        self.assertIn('git -C "$GITHUB_WORKSPACE" ls-files -s -z >/dev/null', workflow)
        verify_step = workflow.split("name: Run the one registered deterministic verification command", 1)[1].split("name: Build exact-head schema-v2 evidence", 1)[0]
        self.assertIn("shell: bash", verify_step)
        self.assertIn("result=${PIPESTATUS[0]}", verify_step)

    def test_authorized_merge_gate_serializes_per_source_head_and_filters_at_step_level(self):
        workflow = (WORKFLOWS / "authorized-merge-v2.yml").read_text(encoding="utf-8")
        for required_workflow in (
            "ci-pr",
            "ci-docs",
            "Commit identity",
            "Branch name enforcement",
            "supply-chain",
            "container-image",
            "ci-central-container",
            "firmware-matrix",
            "ci-responder-e2e",
            "KiCad reference design validation",
        ):
            self.assertIn(f'- "{required_workflow}"', workflow)
        self.assertIn("types: [completed]", workflow)
        self.assertNotIn("concurrency:", workflow.split("jobs:", 1)[0])
        job = workflow.split("jobs:", 1)[1].split("steps:", 1)[0]
        self.assertIn("concurrency:\n      group: helmet-authorized-merge-${{ github.event.workflow_run.head_sha }}\n      cancel-in-progress: false", job)
        self.assertIn("${{ github.event.workflow_run.head_sha }}", job)
        self.assertNotIn("helmet-authorized-merge-global", workflow)
        self.assertIn("runs-on: ubuntu-latest", job)
        self.assertNotIn("if:", job)
        self.assertIn("Ignore unsuccessful source workflow completions", workflow)
        self.assertIn("if: ${{ github.event.workflow_run.conclusion != 'success' }}", workflow)
        self.assertIn("if: ${{ github.event.workflow_run.conclusion == 'success' }}", workflow)
        self.assertIn("HEAD_SHA: ${{ github.event.workflow_run.head_sha }}", workflow)
        self.assertIn('tools/merge.sh "$PR_NUMBER" "$HEAD_SHA" "$BASE_SHA"', workflow)
        self.assertNotIn("sleep 10", workflow)

    def test_authorized_merge_gate_rechecks_exact_head_base_and_idempotency(self):
        workflow = (WORKFLOWS / "authorized-merge-v2.yml").read_text(encoding="utf-8")
        self.assertIn('OPEN_PRS="$(gh api --paginate "repos/$GH_REPO/pulls?state=open&per_page=100"', workflow)
        self.assertNotIn('commits/$HEAD_SHA/pulls', workflow)
        self.assertIn('tools/eligible_pr.py --repo "$GH_REPO" --head "$HEAD_SHA"', workflow)
        self.assertIn("unique)", workflow)
        self.assertIn("no_match)", workflow)
        self.assertIn("ambiguous)", workflow)
        self.assertIn('PR_NUMBER="$(jq -r \'.pr_number\' <<< "$RESOLUTION")"', workflow)
        self.assertIn('(.user.login == "mojtaba-arvin")', workflow)
        self.assertIn('(.user.login == "dependabot[bot]" and', workflow)
        resolver = (ROOT / "tools" / "eligible_pr.py").read_text(encoding="utf-8")
        self.assertIn('_DEPENDABOT_LABELS = frozenset({"dependencies", "allow-automation-commits"})', resolver)
        self.assertIn(".head.sha == $head", workflow)
        self.assertIn('.base.ref == "main"', workflow)
        self.assertIn("BASE_SHA=\"$(jq -r '.base.sha' <<< \"$PR_DATA\")\"", workflow)
        self.assertIn("any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)", workflow)
        self.assertIn('".github/workflows/ci-pr.yml:pull_request"', workflow)
        self.assertIn('".github/workflows/commit-identity.yml:pull_request_target"', workflow)
        self.assertIn('".github/workflows/branch-name-enforcement.yml:pull_request"', workflow)
        self.assertIn("later workflow completion will re-evaluate this PR", workflow)
        self.assertIn("No eligible open PR targets this exact head; nothing to merge.", workflow)
        self.assertIn("Multiple eligible open PRs target this exact head; refusing to merge.", workflow)
        self.assertNotIn("sleep 10", workflow)


    def test_merge_script_rechecks_all_exact_head_workflows_with_full_arguments(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text(encoding="utf-8")
        final_recheck = merge_script.split(
            "# Re-read the exact-head workflow evidence after branch-update and head checks.",
            1,
        )[1].split("# Request native Auto-merge", 1)[0]
        self.assertIn(
            '(.event == "pull_request" or .event == "pull_request_target")',
            final_recheck,
        )
        self.assertIn("{id, name, path, status, conclusion, head_sha, event, pull_requests, created_at}", final_recheck)
        for required_call in (
            'require_workflow "ci-pr" ".github/workflows/ci-pr.yml" "pull_request" "t1"',
            'require_workflow "Commit identity" ".github/workflows/commit-identity.yml" "pull_request_target" "Commit identity"',
            'require_workflow "Branch name enforcement" ".github/workflows/branch-name-enforcement.yml" "pull_request" "enforce"',
            'require_workflow "supply-chain" ".github/workflows/supply-chain.yml" "pull_request" "source-dependencies"',
            'require_workflow "container-image" ".github/workflows/container-image.yml" "pull_request" "image"',
        ):
            self.assertIn(required_call, final_recheck)
        self.assertNotIn('require_workflow "ci-pr" "t1"', final_recheck)
        self.assertNotIn('require_workflow "ci-docs" "docs"', final_recheck)

    def test_merge_gate_requires_code_ci_for_protected_markdown_paths(self):
        workflow = (WORKFLOWS / "authorized-merge-v2.yml").read_text(encoding="utf-8")
        self.assertIn("firmware/*|hil/*|sim/*|contracts/*|proto/*|crates/*|tests/*|tools/*|.github/*", workflow)
        self.assertIn("docs/*|evidence/protocols/*", workflow)

    def test_ci_mode_remains_wired_into_admission_controls(self):
        ci_pr = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        ci_docs = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        main_guard = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE", ci_pr)
        self.assertIn("vars.CI_MODE", ci_docs)
        self.assertIn("CI_MODE:", main_guard)
        self.assertFalse((WORKFLOWS / "budget-guard.yml").exists())


    def test_main_guard_run_name_exposes_gateway_request_id_directly(self):
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn(
            "run-name: Main guard / ${{ inputs.gateway_request_id }} / ${{ github.event_name == 'workflow_run' && format('merge-{0}', github.event.workflow_run.head_sha) || github.event_name }} / ${{ github.event_name == 'workflow_run' && github.event.workflow_run.head_sha || github.sha }}",
            workflow,
        )
        dispatch = workflow.split("workflow_dispatch:", 1)[1]
        self.assertIn(
            "before_sha:\n        description: Exact previous main commit SHA to validate the range from\n        required: true\n        type: string",
            dispatch,
        )
        self.assertIn(
            "gateway_request_id:\n        description: Correlation ID injected by the configured GitHub Agent Gateway\n        required: true\n        type: string",
            dispatch,
        )
        self.assertIn("branches: [main]", workflow)

    def test_main_guard_run_name_preserves_event_sha_context(self):
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        run_name = next(line for line in workflow.splitlines() if line.startswith("run-name:"))
        self.assertIn("github.event_name == 'workflow_run' && format('merge-{0}', github.event.workflow_run.head_sha)", run_name)
        self.assertIn("github.event_name == 'workflow_run' && github.event.workflow_run.head_sha || github.sha", run_name)
        self.assertIn("github.event_name", run_name)

    def test_main_guard_runs_after_successful_authorized_merge_workflow(self):
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn('workflow_run:\n    workflows: ["Authorized merge gate"]\n    types: [completed]', workflow)
        self.assertIn("github.event.workflow_run.name == 'Authorized merge gate'", workflow)
        self.assertIn("github.event.workflow_run.event == 'workflow_run'", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn("python3 tools/resolve_main_guard_range.py", workflow)
        self.assertIn("python3 tools/main_guard.py", workflow)
        self.assertNotIn("\n  pull_request_target:\n", workflow)
        self.assertIn("permissions:\n  contents: read\n  pull-requests: read", workflow)
        self.assertNotIn("actions: read", workflow)
        self.assertNotIn("actions: write", workflow)

    def test_main_guard_uses_workflow_run_head_branch_for_admission(self):
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn("github.event_name == 'workflow_run'", workflow)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn(
            "(github.event_name != 'workflow_run' && github.ref == 'refs/heads/main')",
            workflow,
        )
        self.assertIn("Record authorized merge trigger context", workflow)
        self.assertIn("MERGE_GATE_HEAD_BRANCH: ${{ github.event.workflow_run.head_branch }}", workflow)
        self.assertIn("MERGE_GATE_HEAD_SHA: ${{ github.event.workflow_run.head_sha }}", workflow)

    def test_main_guard_resolves_merged_pr_by_workflow_run_head_and_merge_parent(self):
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        resolver = (ROOT / "tools" / "resolve_main_guard_range.py").read_text(encoding="utf-8")
        self.assertIn("HEAD_SHA: ${{ github.event.workflow_run.head_sha }}", workflow)
        self.assertNotRegex(workflow, r"(?m)^\s*HEAD_BRANCH:")
        self.assertIn("git fetch --no-tags origin +refs/heads/main:refs/remotes/origin/main", workflow)
        self.assertIn("python3 tools/resolve_main_guard_range.py", workflow)
        self.assertIn("merge_commit_sha", resolver)
        self.assertIn("head_sha", resolver)
        self.assertIn("first_parent(root, head_sha)", resolver)
        self.assertIn("origin/main", resolver)
        self.assertIn("is_ancestor(root, head_sha, after_sha)", resolver)
        self.assertIn("AFTER_SHA: ${{ github.event_name == 'workflow_run' && steps.baseline.outputs.after_sha || github.sha }}", workflow)

    def test_main_guard_never_advances_baseline_from_prior_workflow_run(self):
        resolver = (ROOT / "tools" / "resolve_main_guard_range.py").read_text(encoding="utf-8")
        workflow = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertNotIn("actions/workflows/main-guard.yml/runs?branch=main&status=success", resolver)
        self.assertNotIn("successful_runs", resolver)
        self.assertIn("before_sha = event_before", resolver)
        self.assertIn("prior workflow success is not baseline evidence", resolver)
        self.assertNotIn("actions: read", workflow)

    def test_tier3_reads_published_manifest_commit_not_originating_source_commit(self):
        workflow = (WORKFLOWS / "ci-tier3.yml").read_text(encoding="utf-8")
        self.assertIn("manifest_commit_sha:", workflow)
        self.assertIn("ref: ${{ github.event.inputs.manifest_commit_sha }}", workflow)
        self.assertIn('MANIFEST_COMMIT_SHA: ${{ github.event.inputs.manifest_commit_sha }}', workflow)
        self.assertIn('test "$actual_head" = "$MANIFEST_COMMIT_SHA"', workflow)
        self.assertIn('git merge-base --is-ancestor "$SOURCE_SHA" FETCH_HEAD', workflow)
        self.assertIn('git merge-base --is-ancestor "$MANIFEST_COMMIT_SHA" FETCH_HEAD', workflow)
        self.assertIn('git merge-base --is-ancestor "$SOURCE_SHA" "$MANIFEST_COMMIT_SHA"', workflow)
        self.assertIn('run.get("commit_sha") != source_sha', workflow)
        self.assertIn("printf -- '- Manifest publication SHA: `%s`\\n' \"$MANIFEST_COMMIT_SHA\"", workflow)
        self.assertNotIn("ref: ${{ github.event.inputs.source_sha }}", workflow)


    def test_tier3_summary_renders_backtick_wrapped_values_literally(self):
        workflow = (WORKFLOWS / "ci-tier3.yml").read_text(encoding="utf-8")
        summary = workflow.split("name: Record Tier 3 boundary and provenance", 1)[1]
        self.assertIn("printf -- '- Source SHA: `%s`\\n' \"$SOURCE_SHA\"", summary)
        self.assertIn("printf -- '- Manifest publication SHA: `%s`\\n' \"$MANIFEST_COMMIT_SHA\"", summary)
        self.assertIn("printf -- '- Manifest: `%s`\\n' \"$MANIFEST_PATH\"", summary)
        self.assertIn("printf -- '- Scope: %s\\n' \"$ACCEPTANCE_SCOPE\"", summary)
        self.assertIn("printf -- '- Authorization record: %s\\n' \"$AUTHORIZATION_REFERENCE\"", summary)
        self.assertIn("printf -- '- Workflow run: %s/%s/actions/runs/%s\\n' \"$GITHUB_SERVER_URL\" \"$GITHUB_REPOSITORY\" \"$GITHUB_RUN_ID\"", summary)
        self.assertNotIn('echo "- Source SHA: `$SOURCE_SHA`"', summary)
        self.assertNotIn('echo "- Manifest: `$MANIFEST_PATH`"', summary)


    def test_tier3_environment_is_not_misrepresented_as_approval_gate(self):
        workflow = (WORKFLOWS / "ci-tier3.yml").read_text(encoding="utf-8")
        docs = (ROOT / "docs" / "ci-three-tier.md").read_text(encoding="utf-8")
        slots = (ROOT / ".orchestrator" / "ci_slots.json").read_text(encoding="utf-8")
        self.assertIn("run-name: Tier 3 / ${{ inputs.gateway_request_id }} / ${{ github.sha }}", workflow)
        dispatch = workflow.split("workflow_dispatch:", 1)[1]
        self.assertIn(
            "gateway_request_id:\n        description: Correlation ID injected by the configured GitHub Agent Gateway\n        required: true\n        type: string",
            dispatch,
        )
        self.assertIn("environment: tier3-acceptance", workflow)
        self.assertIn("permissions:\n  contents: read\n  issues: read\n  pull-requests: read", workflow)
        self.assertIn("accepted scope and applicable authorization context", workflow)
        self.assertNotIn("human/release authorization", workflow)
        self.assertNotIn("requires the configured tier3-acceptance environment approval", workflow)
        self.assertIn("first Tier 3 dispatch on 2026-12-12", docs)
        self.assertIn("protection_rules: []", docs)
        self.assertIn("deployment_branch_policy: null", docs)
        self.assertIn("can_admins_bypass: true", docs)
        self.assertNotIn("must be configured with required reviewers", docs)
        self.assertIn("tier3-acceptance Environment scope", slots)
        self.assertNotIn("tier3-acceptance environment approval", slots)

    def test_ci_slot_label_changes_retrigger_admission_without_rechecking_other_labels(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("labeled, unlabeled", workflow)
        self.assertIn("github.event.label.name == 'ci-slot-1'", workflow)
        self.assertIn("github.event.label.name == 'ci-slot-2'", workflow)
        self.assertIn("github.event.label.name == 'ci-allow'", workflow)
        self.assertIn("github.event.action != 'labeled'", workflow)
        self.assertIn("github.event.action != 'unlabeled'", workflow)
        t1 = workflow.split("\n  t1:", 1)[1]
        self.assertIn("github.event.action != 'labeled'", t1)
        self.assertIn("github.event.action != 'unlabeled'", t1)

    def test_ci_admission_emits_non_secret_queue_and_slot_diagnostics(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("Emit non-secret CI admission and queue diagnostics", workflow)
        for field in (
            "workflow_concurrency_group=ci-%s",
            "t1_queue_order=github-actions-run-id-fifo",
            "ci_mode=%s",
            "t1_slot_label=%s",
            "t1_admission_expected=%s",
            "GITHUB_RUN_ID",
            "GITHUB_RUN_ATTEMPT",
        ):
            with self.subTest(field=field):
                self.assertIn(field, workflow)
        self.assertNotIn("secrets.", workflow)
        diagnostics = workflow.split("Emit non-secret CI admission and queue diagnostics", 1)[1].split("\n  t1:", 1)[0]
        self.assertNotIn("GH_TOKEN:", diagnostics)
        self.assertNotIn("secrets.", diagnostics)


    def test_espup_setup_receives_step_scoped_read_only_github_token(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        check_step = workflow.split("name: 'Supervisor T0: just check'", 1)[1].split(
            "      - name:", 1
        )[0]
        self.assertIn("GITHUB_TOKEN: ${{ github.token }}", check_step)
        self.assertEqual(1, workflow.count("GITHUB_TOKEN: ${{ github.token }}"))
        self.assertIn("contents: read", workflow)
        self.assertIn("checks: read", workflow)
        self.assertIn("pull-requests: read", workflow)
        self.assertNotIn("contents: write", workflow)
        self.assertNotIn("checks: write", workflow)
        self.assertNotIn("pull-requests: write", workflow)


if __name__ == "__main__":
    unittest.main()
