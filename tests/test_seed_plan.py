import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "seed-plan.py"
SPEC = importlib.util.spec_from_file_location("seed_plan", MODULE_PATH)
SEED_PLAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SEED_PLAN)
MARKER = SEED_PLAN.MARKER
SeedError = SEED_PLAN.SeedError
verified_pr_merge_sha = SEED_PLAN.verified_pr_merge_sha
body_for = SEED_PLAN.body_for
labels_for = SEED_PLAN.labels_for
missing_dependencies = SEED_PLAN.missing_dependencies
stale_dependencies = SEED_PLAN.stale_dependencies
blocked_by_numbers = SEED_PLAN.blocked_by_numbers
sub_issue_numbers = SEED_PLAN.sub_issue_numbers
reconcile_labels = SEED_PLAN.reconcile_labels
preserve_epic_body = SEED_PLAN.preserve_epic_body
parent_issue_for = SEED_PLAN.parent_issue_for
validate_parent_issue_snapshot = SEED_PLAN.validate_parent_issue_snapshot
index_issue_markers = SEED_PLAN.index_issue_markers
serialize_plan = SEED_PLAN.serialize_plan
load_plan = SEED_PLAN.load_plan

class SeedPlanTests(unittest.TestCase):
    def test_compact_plan_serialization_round_trips_deterministically(self):
        sample = {
            "repository": "mojtaba-arvin/health-monitoring-helmet",
            "nested": {"persian": "کلاه پایش سلامت", "values": [1, True, None, {"x": "y"}]},
        }
        first = serialize_plan(sample)
        second = serialize_plan(sample)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first), sample)
        self.assertTrue(first.endswith("\n"))
        self.assertFalse(first.endswith("\\n"))
        self.assertNotIn("\n ", first)

    def test_canonical_plan_and_each_fragment_stay_below_github_blob_limit(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        raw_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        serialized = serialize_plan(raw_plan)
        self.assertEqual(json.loads(serialized), raw_plan)
        self.assertLessEqual(plan_path.stat().st_size, 200 * 1024)
        self.assertLessEqual(len(serialized.encode("utf-8")), 200 * 1024)
        for relative_path in raw_plan.get("task_fragments", []):
            fragment_path = plan_path.parent / relative_path
            fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
            self.assertLessEqual(fragment_path.stat().st_size, 200 * 1024)
            self.assertLessEqual(len(serialize_plan(fragment).encode("utf-8")), 200 * 1024)
        self.assertEqual(len(load_plan(plan_path)["tasks"]), 310)

    def test_gh_retries_transient_server_errors_with_bounded_backoff(self):
        failures = [
            SEED_PLAN.subprocess.CompletedProcess(["gh"], 1, "", "HTTP 503: temporarily unavailable"),
            SEED_PLAN.subprocess.CompletedProcess(["gh"], 1, "", "HTTP 502: bad gateway"),
            SEED_PLAN.subprocess.CompletedProcess(["gh"], 0, "label-created\n", ""),
        ]
        with patch.object(SEED_PLAN.subprocess, "run", side_effect=failures) as run, \
             patch.object(SEED_PLAN.time, "sleep") as sleep:
            self.assertEqual(SEED_PLAN.gh(["api", "repos/owner/repo/issues?per_page=1"]), "label-created")
        self.assertEqual(run.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])

    def test_gh_does_not_retry_permanent_errors(self):
        failure = SEED_PLAN.subprocess.CompletedProcess(["gh"], 1, "", "HTTP 404: not found")
        with patch.object(SEED_PLAN.subprocess, "run", return_value=failure) as run, \
             patch.object(SEED_PLAN.time, "sleep") as sleep:
            with self.assertRaisesRegex(SeedError, "HTTP 404"):
                SEED_PLAN.gh(["issue", "view", "1"])
        run.assert_called_once()
        sleep.assert_not_called()

    def test_seed_plan_closes_verified_tasks_only_after_merge(self):
        with patch.object(SEED_PLAN, "gh_json", return_value={"state": "MERGED", "mergeCommit": {"oid": "a" * 40}}):
            self.assertEqual(verified_pr_merge_sha("owner/repo", 31), "a" * 40)
        with patch.object(SEED_PLAN, "gh_json", return_value={"state": "OPEN", "mergeCommit": None}):
            with self.assertRaisesRegex(SeedError, "is not merged"):
                verified_pr_merge_sha("owner/repo", 31)

    def test_existing_epic_body_is_preserved_when_seeding_marker(self):
        legacy = "Existing M0 closeout history and owner notes.\n"
        marker = "<!-- helmet-plan:epic:M0 -->"
        updated = preserve_epic_body(legacy, marker)
        self.assertTrue(updated.startswith(legacy))
        self.assertEqual(updated.count(marker), 1)
        self.assertEqual(preserve_epic_body(updated, marker), updated)

    def test_dependency_addition_is_idempotent(self):
        self.assertEqual(missing_dependencies({10, 11}, [10, 11, 12]), [12])

    def test_stale_dependencies_are_removed_on_reseed(self):
        self.assertEqual(stale_dependencies({10, 11, 12}, [10, 12]), [11])

    def test_blocked_by_accepts_graphql_connection_shape(self):
        self.assertEqual(blocked_by_numbers({"totalCount": 2, "nodes": [
            {"number": 10}, {"number": 12}
        ]}), {10, 12})

    def test_blocked_by_accepts_legacy_list_shape(self):
        self.assertEqual(blocked_by_numbers([{"number": 10}, {"number": 12}]), {10, 12})

    def test_blocked_by_rejects_malformed_connection(self):
        with self.assertRaisesRegex(SeedError, "nodes must be a list"):
            blocked_by_numbers({"nodes": "not-a-list"})

    def test_parent_reconciliation_reads_existing_subissues(self):
        with patch.object(SEED_PLAN, "gh_json", return_value=[
            {"number": 43}, {"number": 44}
        ]) as gh_json:
            self.assertEqual(sub_issue_numbers("owner/repo", 4), {43, 44})
            gh_json.assert_called_once_with([
                "api", "repos/owner/repo/issues/4/sub_issues?per_page=100"
            ])

    def test_closed_duplicate_markers_resolve_to_configured_canonical_issue(self):
        marker = "<!-- helmet-plan:task:M4-HIL-SOFTWARE -->"
        issues = [
            {"number": 384, "body": marker, "state": "CLOSED"},
            {"number": 491, "body": marker, "state": "CLOSED"},
        ]
        self.assertEqual(
            index_issue_markers(issues, {("task", "M4-HIL-SOFTWARE"): 491}),
            {("task", "M4-HIL-SOFTWARE"): 491},
        )

    def test_open_noncanonical_duplicate_marker_fails_closed(self):
        marker = "<!-- helmet-plan:task:M4-HIL-SOFTWARE -->"
        issues = [
            {"number": 384, "body": marker, "state": "OPEN"},
            {"number": 491, "body": marker, "state": "CLOSED"},
        ]
        with self.assertRaisesRegex(SeedError, "ambiguous active duplicate marker"):
            index_issue_markers(issues, {("task", "M4-HIL-SOFTWARE"): 491})

    def test_duplicate_markers_without_configured_canonical_issue_fail_closed(self):
        marker = "<!-- helmet-plan:task:M4-HIL-SOFTWARE -->"
        issues = [
            {"number": 384, "body": marker, "state": "CLOSED"},
            {"number": 491, "body": marker, "state": "CLOSED"},
        ]
        with self.assertRaisesRegex(SeedError, "without a configured canonical Issue"):
            index_issue_markers(issues)

    def test_repeated_marker_on_same_issue_is_not_a_cross_issue_duplicate(self):
        marker = "<!-- helmet-plan:task:M4-HIL-SOFTWARE -->"
        issues = [{"number": 491, "body": marker + "\\n" + marker, "state": "CLOSED"}]
        self.assertEqual(
            index_issue_markers(issues, {("task", "M4-HIL-SOFTWARE"): 491}),
            {("task", "M4-HIL-SOFTWARE"): 491},
        )

    def test_seed_workflow_declares_and_validates_unique_gateway_retry_nonce(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("gateway_reconcile_attempt:", workflow)
        self.assertIn("required: true", workflow[workflow.index("gateway_reconcile_attempt:"):workflow.index("gateway_source_issue_number:")])
        self.assertIn('default: "manual-run"', workflow)
        self.assertIn('run-name: Seed milestone plan · ${{ inputs.gateway_request_id }} · attempt ${{ inputs.gateway_reconcile_attempt }}', workflow)
        self.assertIn("GATEWAY_RECONCILE_ATTEMPT: ${{ inputs.gateway_reconcile_attempt }}", workflow)
        self.assertIn('[[ "$GATEWAY_RECONCILE_ATTEMPT" =~ ^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$ ]]', workflow)
        self.assertIn("GATEWAY_SOURCE_ISSUE_NUMBER: ${{ inputs.gateway_source_issue_number }}", workflow)
        self.assertIn("GATEWAY_ACTOR_ID: ${{ inputs.gateway_actor_id }}", workflow)
        self.assertIn("GATEWAY_ACTOR_LOGIN: ${{ inputs.gateway_actor_login }}", workflow)
        self.assertRegex("manual-run", r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
        permissions = workflow.split("permissions:", 1)[1].split("concurrency:", 1)[0]
        self.assertNotIn("GATEWAY_RECONCILE_ATTEMPT", permissions)
        self.assertNotIn("GH_TOKEN: ${{ inputs.gateway_reconcile_attempt }}", workflow)

    def test_explicit_parent_issue_overrides_milestone_epic(self):
        self.assertEqual(parent_issue_for(
            {"id": "M4-PROFILE-SCHEMA", "milestone": "M4", "parent_issue": 580},
            {"M4": 41},
        ), 580)
        self.assertEqual(parent_issue_for(
            {"id": "M4-SECOND-MCU-BSP", "milestone": "M4", "parent_issue": 611},
            {"M4": 41},
        ), 611)

    def test_tasks_without_parent_issue_keep_milestone_epic(self):
        self.assertEqual(parent_issue_for(
            {"id": "M4-HIL", "milestone": "M4"},
            {"M4": 41},
        ), 41)

    def test_custom_parent_must_be_open_and_labeled_epic(self):
        validate_parent_issue_snapshot(
            {"state": "OPEN", "labels": [{"name": "epic"}]}, 580
        )
        with self.assertRaisesRegex(SeedError, "must exist and be open"):
            validate_parent_issue_snapshot({"state": "CLOSED", "labels": [{"name": "epic"}]}, 580)
        with self.assertRaisesRegex(SeedError, "must carry the epic label"):
            validate_parent_issue_snapshot({"state": "OPEN", "labels": [{"name": "task"}]}, 580)

    def test_plan_labels_reconcile_without_removing_manual_labels(self):
        existing = {"task", "area:old", "tier:T0", "parallel-group:A", "human-gate", "ci-allow"}
        desired = ["task", "area:tools", "tier:T1", "parallel-group:B"]
        add, remove = reconcile_labels(existing, desired)
        self.assertEqual(add, ["area:tools", "parallel-group:B", "tier:T1"])
        self.assertEqual(remove, ["area:old", "human-gate", "parallel-group:A", "tier:T0"])
        self.assertNotIn("ci-allow", remove)

    def test_marker_is_stable(self):
        match = MARKER.search("<!-- helmet-plan:task:M1-CORE -->")
        self.assertEqual(match.groups(), ("task", "M1-CORE"))

    def test_task_body_contains_acceptance_paths_and_dependencies(self):
        task = {"id":"M1-CORE","title":"Core","description":"Core task",
                "acceptance":["core_contract_tests"],"paths":["crates/helmet-core/"],
                "milestone":"M1","area":"core","tier":"T1","parallel_group":"A",
                "evidence_required":True,"human_gate":False,"research":False,
                "depends_on":["M1-ENTRY"]}
        body = body_for(task, "task")
        self.assertIn("core_contract_tests", body)
        self.assertIn("crates/helmet-core/", body)
        self.assertIn("M1-ENTRY", body)


    def test_blocked_external_gate_is_not_labeled_as_active_task(self):
        task = {"id":"M4-HIL","title":"Physical HIL","area":"hil","tier":"T2",
                "parallel_group":"B","research":False,"evidence_required":True,
                "agent_executable":False}
        self.assertNotIn("task", labels_for(task, "task"))
        self.assertIn("area:hil", labels_for(task, "task"))

    def test_actionability_classification_is_rendered_and_preserved_by_seeder(self):
        task = {"id":"M5-ETHICS","title":"Ethics research","description":"Prepare requirements record",
                "acceptance":["ethics_requirements_record"],"paths":["docs/adr/0027-ethics-and-data-rights.md"],
                "milestone":"M5","area":"evidence","tier":"T0","parallel_group":"A",
                "evidence_required":False,"human_gate":False,"research":True,
                "depends_on":["M5-ENTRY"],"work_class":"AGENT_SOLVABLE_INVESTIGATION",
                "responsible_actor":"Repository agent","agent_executable":False,
                "execution_readiness":"WAITING_DEPENDENCY","lifecycle_boundary":"M5_RESEARCH_PREPARATION",
                "mandatory_gate":True,"next_action":"Wait for accepted M5 entry",
                "external_prerequisites":["Accepted M5-ENTRY"]}
        body = body_for(task, "task")
        self.assertIn("Agent executable now: false", body)
        self.assertIn("Execution readiness: WAITING_DEPENDENCY", body)
        self.assertIn("External prerequisite: Accepted M5-ENTRY", body)
        preserved = SEED_PLAN.preserve_task_body(body + "\n\n## Historical notes\nKeep this history.\n",
                                                  body, "<!-- helmet-plan:task:M5-ETHICS -->")
        self.assertIn("## Historical notes", preserved)
        self.assertIn("Keep this history.", preserved)

    def test_phase_independent_task_body_discloses_runtime_gate(self):
        task = {"id":"M5-RELEASE-WORKFLOW","title":"Release workflow","description":"Safe infrastructure",
                "acceptance":["release_tests"],"paths":[".github/workflows/evidence.yml"],
                "milestone":"M5","area":"evidence","tier":"T1","parallel_group":"C",
                "evidence_required":False,"human_gate":False,"research":False,
                "depends_on":["M1-PHASE-INDEPENDENT-INFRA"],
                "phase_independent":True,"runtime_gate":"M5-ENTRY"}
        body = body_for(task, "task")
        self.assertIn("Phase-independent infrastructure", body)
        self.assertIn("runtime gate for publication is M5-ENTRY", body)
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", body)

    def test_seed_plan_runs_only_for_relevant_push_or_manual_dispatch(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("push:", workflow)
        self.assertIn("paths:", workflow)
        self.assertNotIn("workflow_run:", workflow)
        self.assertIn("docs/plan/plan.yaml", workflow)
        self.assertIn("tools/seed-plan.py", workflow)

    def test_release_runtime_gate_is_not_seeded_as_a_native_dependency(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        release = next(task for task in plan["tasks"] if task["id"] == "M5-RELEASE-WORKFLOW")
        self.assertTrue(release["phase_independent"])
        self.assertEqual(release["runtime_gate"], "M5-ENTRY")
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", release["depends_on"])
        self.assertNotIn(release["runtime_gate"], release["depends_on"])
    def test_evidence_required_tasks_receive_manifest_gate_label(self):
        task = {"id":"M5-EXPERIMENT","title":"Experiment","area":"eval","tier":"T4",
                "parallel_group":"C","research":False,"human_gate":False,
                "evidence_required":True}
        self.assertIn("evidence-required", labels_for(task, "task"))
        self.assertNotIn("evidence-required", labels_for(task, "epic"))

    def test_plan_assigns_justfile_to_one_recipe_task(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        owners = [task["id"] for task in plan["tasks"] if "justfile" in task["paths"]]
        self.assertEqual(owners, ["M0-RECIPES"])

    def test_superseded_budget_and_private_backup_tasks_are_absent(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        self.assertGreaterEqual(len(plan["tasks"]), 144)
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", {task["id"] for task in plan["tasks"]})
        self.assertIn("M1-METRICS", {task["id"] for task in plan["tasks"]})
        self.assertIn("M1-EVAL-GUARD", {task["id"] for task in plan["tasks"]})
        by_id = {task["id"]: task for task in plan["tasks"]}
        self.assertEqual(by_id["M1-SIM"]["status"], "verified")
        self.assertEqual(by_id["M1-SIM"]["completed_by_pr"], 128)
        self.assertEqual(by_id["M1-PY"]["status"], "verified")
        self.assertEqual(by_id["M1-PY"]["completed_by_pr"], 127)
        self.assertEqual(by_id["M1-METRICS"]["status"], "verified")
        self.assertEqual(by_id["M1-METRICS"]["completed_by_pr"], 130)
        self.assertEqual(by_id["M1-EVAL"]["status"], "verified")
        self.assertEqual(by_id["M1-EVAL"]["completed_by_pr"], 296)
        self.assertEqual(by_id["M1-GATE"]["status"], "verified")
        self.assertEqual(by_id["M1-GATE"]["completed_by_pr"], 296)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertFalse({"M0-BUDGET-RESEARCH", "M0-BUDGET", "M0-BUDGET-OWNER", "M0-ARCHIVE"} & tasks.keys())
        self.assertEqual(set(tasks["M0-CLOSEOUT"]["depends_on"]), {"M0-ENTRY", "M0-BOOTSTRAP", "M0-ONBOARDING"})
        self.assertFalse(tasks["M0-BOOTSTRAP"]["human_gate"])
        self.assertFalse(tasks["M0-ONBOARDING"]["human_gate"])
        self.assertEqual(tasks["M0-ONBOARDING"]["acceptance"], [
            "test_onboarding_protocol_is_read_only_and_checkout_optional",
            "test_m0_onboarding_waits_for_seeded_plan_and_bootstrap",
        ])
        self.assertTrue(tasks["M0-PLAN"]["close_after_seed"])
        self.assertEqual(tasks["M0-MERGE"]["completed_by_pr"], 31)
        self.assertEqual(tasks["M0-CI"]["completed_by_pr"], 31)
        self.assertEqual(tasks["M0-EVIDENCE"]["completed_by_pr"], 31)
        self.assertEqual(tasks["M0-RECIPES"]["completed_by_pr"], 31)

    def test_t4_evidence_workflow_is_phase_gated(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertNotIn(".github/workflows/evidence.yml", tasks["M0-EVIDENCE"]["paths"])
        self.assertIn(".github/workflows/evidence.yml", tasks["M5-RELEASE-WORKFLOW"]["paths"])
        self.assertNotIn(".github/workflows/evidence.yml", tasks["M5-EXPERIMENT"]["paths"])
        self.assertEqual(tasks["M5-EXPERIMENT"]["tier"], "T4")
        self.assertNotIn("M0-ARCHIVE", tasks["M5-EXPERIMENT"]["depends_on"]) 
        self.assertIn("M5-RELEASE-WORKFLOW", {task["id"] for task in plan["tasks"]})
        release = tasks["M5-RELEASE-WORKFLOW"]
        experiment = tasks["M5-EXPERIMENT"]
        self.assertEqual(release["tier"], "T1")
        self.assertFalse(release["human_gate"])
        self.assertIn("test_release_asset_allowlist_and_metadata", release["acceptance"])
        self.assertIn("M5-RELEASE-WORKFLOW", experiment["depends_on"])
        self.assertEqual(experiment["tier"], "T4")
        self.assertFalse(experiment["human_gate"])
        self.assertNotIn(".github/workflows/evidence.yml", experiment["paths"])

    def test_core_algorithms_depend_on_researched_sensor_and_algorithm_decisions(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertTrue(tasks["M1-ALGORITHM-DECISIONS"]["research"])
        self.assertFalse(tasks["M1-ALGORITHM-DECISIONS"]["human_gate"])
        self.assertFalse(tasks["M1-SENSOR"]["human_gate"])
        self.assertFalse(tasks["M1-ALERT-THRESHOLDS"]["human_gate"])
        self.assertIn("M1-APPROVAL", tasks["M1-DATASETS"]["depends_on"])
        self.assertIn("M1-APPROVAL", tasks["M1-SENSOR"]["depends_on"])
        self.assertIn("M1-APPROVAL", tasks["M1-ALERT-THRESHOLDS"]["depends_on"])
        self.assertIn("M1-SENSOR", tasks["M1-ALGORITHM-DECISIONS"]["depends_on"])
        self.assertNotIn("M1-ALGORITHM-DECISIONS", tasks["M1-CORE"]["depends_on"])
        self.assertIn("M1-ALGORITHM-DECISIONS", tasks["M1-GATE"]["depends_on"])

    def test_research_requires_sources_and_uncertainty_not_owner_approval(self):
        task = {"id":"M2-MCU","title":"MCU","description":"Research",
                "acceptance":["mcu_sources_verified"],"paths":["docs/adr/0006-mcu-selection.md"],
                "milestone":"M2","area":"firmware","tier":"T0","parallel_group":"A",
                "evidence_required":False,"human_gate":True,"research":True,"depends_on":[]}
        body = body_for(task, "task")
        self.assertIn("official sources only", body)
        self.assertIn("UNVERIFIED", body)
        self.assertNotIn("HUMAN DECISION GATE", body)
        self.assertIn("UNVERIFIED", body)


    def test_m1_status_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}

        self.assertEqual(tasks["M1-SIM"]["status"], "verified")
        self.assertEqual(tasks["M1-SIM"]["completed_by_pr"], 128)
        self.assertEqual(tasks["M1-PY"]["status"], "verified")
        self.assertEqual(tasks["M1-PY"]["completed_by_pr"], 127)
        self.assertEqual(tasks["M1-METRICS"]["status"], "verified")
        self.assertEqual(tasks["M1-METRICS"]["completed_by_pr"], 130)
        self.assertEqual(tasks["M1-EVAL"]["status"], "verified")
        self.assertEqual(tasks["M1-EVAL"]["completed_by_pr"], 296)
        self.assertEqual(tasks["M1-GATE"]["status"], "verified")
        self.assertEqual(tasks["M1-GATE"]["completed_by_pr"], 296)


    def test_task_issue_body_preserves_additional_acceptance_and_current_status_sections(self):
        marker = "<!-- helmet-plan:task:M1-EVAL -->"
        current = (
            "Owner note outside headings.\n\n" + marker + "\n## Goal\nOld goal\n## Acceptance criteria\n"
            "- [x] test_one\n## Additional acceptance evidence\nKeep this acceptance note."
            "\n## Current status\nDeferred pending the upstream gate."
            "\n## Manual notes\nKeep this operator note."
        )
        managed = (
            marker + "\n## Goal\nNew goal\n## Acceptance criteria\n"
            "- [ ] test_one\n- [ ] test_two\n## Paths owned\n- tools/example.py"
        )
        refreshed = SEED_PLAN.preserve_task_body(current, managed, marker)
        self.assertIn("- [x] test_one", refreshed)
        self.assertIn("Owner note outside headings.", refreshed)
        self.assertIn("- [ ] test_two", refreshed)
        self.assertIn("## Additional acceptance evidence", refreshed)
        self.assertIn("Keep this acceptance note.", refreshed)
        self.assertIn("## Current status", refreshed)
        self.assertIn("Deferred pending the upstream gate.", refreshed)
        self.assertIn("## Manual notes", refreshed)
        self.assertIn("Keep this operator note.", refreshed)

    def test_task_issue_body_preserves_original_context_on_first_marker_adoption(self):
        task = {"id": "M1-WORKER-EXECUTION", "title": "Worker execution", "issue_title": "chore(governance): resume worker execution", "issue": 140}
        original = "Original work-package requirements and path ownership must remain visible."
        with patch.object(SEED_PLAN, "labels_for", return_value=[]), \
             patch.object(SEED_PLAN, "body_for", return_value="<!-- helmet-plan:task:M1-WORKER-EXECUTION -->\nmanaged task body"), \
             patch.object(SEED_PLAN, "ensure_label"), \
             patch.object(SEED_PLAN, "gh_json", return_value={"body": original, "labels": []}), \
             patch.object(SEED_PLAN, "gh") as gh:
            SEED_PLAN.upsert_issue("owner/repo", task, "task", "M1", {}, False)
        command = gh.call_args.args[0]
        body = command[command.index("--body") + 1]
        self.assertIn("<!-- helmet-plan:task:M1-WORKER-EXECUTION -->", body)
        self.assertIn(original, body)
        self.assertNotIn("managed task body", body)

    def test_task_issue_mapping_reuses_configured_existing_issue(self):
        task = {"id": "M1-EVAL", "title": "M1 evaluation", "issue_title": "test(evaluation): run implementation verification", "issue": 64}
        with patch.object(SEED_PLAN, "labels_for", return_value=[]), \
             patch.object(SEED_PLAN, "body_for", return_value="managed body"), \
             patch.object(SEED_PLAN, "ensure_label"), \
             patch.object(SEED_PLAN, "gh_json", return_value={"body": "old", "labels": []}), \
             patch.object(SEED_PLAN, "gh") as gh:
            number = SEED_PLAN.upsert_issue("owner/repo", task, "task", "M1", {}, False)
        self.assertEqual(number, 64)
        self.assertEqual(gh.call_args.args[0][:3], ["issue", "edit", "64"])
        command = gh.call_args.args[0]
        self.assertEqual(command[command.index("--title") + 1], task["issue_title"])
        self.assertNotIn("[M1-EVAL]", command)


    def test_epic_issue_upsert_updates_title_without_replacing_body(self):
        epic = {
            "id": "M2",
            "title": "Milestone M2",
            "issue_title": "chore(milestone): coordinate m2 protocol and firmware",
            "existing_issue": 39,
        }
        original = "<!-- helmet-plan:epic:M2 -->\n## Current status\nM2 remains open.\n## Historical record\nKeep prior decisions."
        with patch.object(SEED_PLAN, "labels_for", return_value=[]), \
             patch.object(SEED_PLAN, "ensure_label"), \
             patch.object(SEED_PLAN, "gh_json", return_value={"body": original, "labels": []}), \
             patch.object(SEED_PLAN, "gh") as gh:
            number = SEED_PLAN.upsert_issue("owner/repo", epic, "epic", "M2", {}, False)
        self.assertEqual(number, 39)
        command = gh.call_args.args[0]
        self.assertEqual(command[command.index("--title") + 1], epic["issue_title"])
        updated_body = command[command.index("--body") + 1]
        self.assertEqual(updated_body, original)

    def test_reseed_preserves_task_body_idempotently(self):
        marker = "<!-- helmet-plan:task:M1-EVAL -->"
        current = (
            marker + "\n## Goal\nOld goal\n## Acceptance criteria\n"
            "- [x] test_one\n## Additional acceptance evidence\nPreserve evidence."
            "\n## Current status\nWaiting on M1 gate."
        )
        managed = (
            marker + "\n## Goal\nNew goal\n## Acceptance criteria\n"
            "- [ ] test_one\n- [ ] test_two\n## Paths owned\n- tools/example.py"
        )
        first = SEED_PLAN.preserve_task_body(current, managed, marker)
        second = SEED_PLAN.preserve_task_body(first, managed, marker)
        self.assertEqual(first, second)
        self.assertIn("- [x] test_one", second)
        self.assertIn("Preserve evidence.", second)
        self.assertIn("Waiting on M1 gate.", second)

    def test_task_issue_upsert_uses_issue_title(self):
        task = {
            "id": "M1-EVAL",
            "title": "M1 evaluation",
            "issue_title": "test(evaluation): run implementation verification",
            "issue": 64,
        }
        with patch.object(SEED_PLAN, "labels_for", return_value=[]), \
             patch.object(SEED_PLAN, "body_for", return_value="managed body"), \
             patch.object(SEED_PLAN, "ensure_label"), \
             patch.object(SEED_PLAN, "gh_json", return_value={"body": "old", "labels": []}), \
             patch.object(SEED_PLAN, "gh") as gh:
            SEED_PLAN.upsert_issue("owner/repo", task, "task", "M1", {}, False)
        command = gh.call_args.args[0]
        self.assertEqual(command[command.index("--title") + 1], task["issue_title"])
        self.assertFalse(command[command.index("--title") + 1].startswith("["))

    def test_task_without_issue_reason_is_skipped_without_creating_duplicate(self):
        task = {"id": "M0-PLAN", "title": "Internal plan task", "issue": None,
                "issue_reason": "Internal coordination task; no separate Issue."}
        with patch.object(SEED_PLAN, "gh") as gh, \
             patch.object(SEED_PLAN, "ensure_label") as ensure_label:
            number = SEED_PLAN.upsert_issue("owner/repo", task, "task", "M0", {}, False)
        self.assertIsNone(number)
        gh.assert_not_called()
        ensure_label.assert_not_called()

    def test_task_without_configured_issue_reuses_existing_plan_marker(self):
        task = {"id": "M1-DATASETS", "title": "Dataset approval", "issue_title": "research(data): verify dataset rights", "issue": None,
                "issue_reason": "Legacy mapping pending migration."}
        indexed = {("task", "M1-DATASETS"): 54}
        with patch.object(SEED_PLAN, "labels_for", return_value=[]), \
             patch.object(SEED_PLAN, "body_for", return_value="managed body"), \
             patch.object(SEED_PLAN, "ensure_label"), \
             patch.object(SEED_PLAN, "gh_json", return_value={"body": "old", "labels": []}), \
             patch.object(SEED_PLAN, "gh") as gh:
            number = SEED_PLAN.upsert_issue("owner/repo", task, "task", "M1", indexed, False)
        self.assertEqual(number, 54)
        self.assertEqual(gh.call_args.args[0][:3], ["issue", "edit", "54"])

    def test_seed_plan_task_count_matches_canonical_plan(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        self.assertEqual(len(plan["tasks"]), 310)
        self.assertIn("M1-PLAN-RECONCILIATION", {task["id"] for task in plan["tasks"]})
        self.assertTrue({"M4-S13-KICAD-CI", "M4-SENSOR-TELEMETRY-INGEST", "M4-CENTRAL-SERVICE", "M4-LIVE-TELEMETRY-STREAMING", "M4-INCIDENT-ROUTING", "M4-RESPONDER-APPLICATION", "M4-PRODUCT-PLAN-REGISTRATION", "M4-PULL-AND-RUN"}.issubset({task["id"] for task in plan["tasks"]}))
        self.assertTrue({
            "M4-SIM-SIGNAL-MODELS",
            "M4-SIM-BME280",
            "M4-RENODE-SENSOR-CHANNEL",
        }.issubset({task["id"] for task in plan["tasks"]}))

    def test_seed_job_is_restricted_to_main_push_and_manual_dispatch(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        seed_job = workflow.split("jobs:\n  seed:\n", 1)[1]
        condition = seed_job.split("    runs-on:", 1)[0]
        self.assertIn("github.ref == 'refs/heads/main'", condition)
        self.assertIn("github.event_name == 'push'", condition)
        self.assertIn("github.event_name == 'workflow_dispatch'", condition)
        self.assertNotIn("workflow_run", condition)
        self.assertIn("ref: main", seed_job)
        self.assertIn("persist-credentials: false", seed_job)


    def test_seed_workflow_summary_uses_live_plan_counts(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn('len(p["epics"])', workflow)
        self.assertIn('len(p["tasks"])', workflow)
        self.assertNotIn("46 task Issues", workflow)
        self.assertNotIn("M0-ONBOARDING remains OPEN", workflow)


    def test_task_issue_upsert_rejects_invalid_title_before_github_write(self):
        task = {
            "id": "M1-EVAL",
            "title": "M1 evaluation",
            "issue_title": "[M1-EVAL] run implementation verification",
            "issue": 64,
        }
        with patch.object(SEED_PLAN, "gh") as gh:
            with self.assertRaises(SeedError):
                SEED_PLAN.upsert_issue("owner/repo", task, "task", "M1", {}, False)
        gh.assert_not_called()


    def test_recently_verified_m4_tasks_are_excluded_from_pending_agent_work(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        pending = {
            task["issue"]
            for task in plan["tasks"]
            if task.get("issue") is not None
            and task.get("agent_executable") is True
            and task.get("execution_readiness") == "READY"
            and task.get("status") != "verified"
        }
        self.assertTrue({915, 921, 981}.isdisjoint(pending))
        self.assertEqual(tasks[1099]["status"], "verified")
        self.assertEqual(tasks[1099]["completed_by_pr"], 1216)

    def test_seed_workflow_declares_gateway_dispatch_correlation_inputs(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("run-name: Seed milestone plan", workflow)
        self.assertIn("${{ inputs.gateway_request_id }}", workflow)
        for name in ("gateway_request_id", "gateway_source_issue_number", "gateway_actor_id", "gateway_actor_login"):
            self.assertRegex(workflow, rf"(?m)^\s+{name}:$")
