import json
import tempfile
import unittest
from pathlib import Path

from tools.task_graph import (
    GraphError,
    SHARED_REGISTRY_PATHS,
    SHARED_REGISTRY_PREFIXES,
    is_shared_registry_path,
    load_plan,
    validate_plan,
)


def task(task_id, *, milestone="M0", paths=None, depends_on=None, **extra):
    value = {
        "id": task_id, "title": task_id, "issue_title": "feat(tools): implement task placeholder", "milestone": milestone, "area": "tools",
        "tier": "T1", "paths": [] if paths is None else paths,
        "depends_on": [] if depends_on is None else depends_on,
        "acceptance": ["test_placeholder"], "evidence_required": False,
        "human_gate": False, "research": False, "parallel_group": "A",
        "work_class": "CORE_IMPLEMENTATION", "responsible_actor": "Repository agent",
        "agent_executable": True, "execution_readiness": "READY",
        "lifecycle_boundary": "SOFTWARE_COMPLETION", "mandatory_gate": False,
        "next_action": "Implement the repository-owned deliverable", "external_prerequisites": [],
        "issue": None, "status": "planned",
    }
    value.update(extra)
    return value


def valid_plan():
    return {
        "schema_version": 1,
        "epics": [{"id": "M0", "issue_title": "chore(milestone): coordinate m0 delivery"}],
        "tasks": [
            task("M0-ENTRY"),
            task("M0-PLAN", paths=["tools/plan.py"]),
            task("M0-CI", paths=[".github/workflows/ci.yml"], depends_on=["M0-PLAN"]),
            task("M0-CLOSEOUT", depends_on=["M0-ENTRY", "M0-CI"]),
        ],
    }


class TaskGraphTests(unittest.TestCase):
    def test_accepts_complete_plan_with_disjoint_paths(self):
        plan = valid_plan()
        self.assertEqual(validate_plan(plan), ["M0-ENTRY", "M0-PLAN", "M0-CI", "M0-CLOSEOUT"])


    def test_rejects_missing_issue_title(self):
        plan = valid_plan()
        for index, item in enumerate(plan["tasks"], start=100):
            item["issue"] = index
        del plan["tasks"][1]["issue_title"]
        with self.assertRaisesRegex(GraphError, "M0-PLAN: issue_title is required"):
            validate_plan(plan, require_issue_mapping=True)

    def test_rejects_invalid_issue_title(self):
        plan = valid_plan()
        plan["tasks"][1]["issue_title"] = "[M0-PLAN] Build canonical plan"
        with self.assertRaisesRegex(GraphError, "issue_title must match"):
            validate_plan(plan)

    def test_rejects_invalid_epic_issue_title(self):
        plan = valid_plan()
        plan["epics"][0]["issue_title"] = "Milestone M0"
        with self.assertRaisesRegex(GraphError, "issue_title must match"):
            validate_plan(plan)

    def test_repository_plan_has_valid_conventional_issue_titles_and_epic_mappings(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        validate_plan(plan, require_issue_mapping=True)
        expected = {"M0": 4, "M1": 38, "M2": 39, "M3": 40, "M4": 41, "M5": 42}
        self.assertEqual({epic["id"]: epic["existing_issue"] for epic in plan["epics"]}, expected)
        for item in [*plan["epics"], *plan["tasks"]]:
            self.assertLessEqual(len(item["issue_title"]), 100)
            self.assertRegex(item["issue_title"], r"^[a-z][a-z0-9-]*\([a-z0-9]+(?:-[a-z0-9]+)*\): [a-z0-9]")

    def test_repository_plan_has_valid_milestone_entry_dependencies(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        validate_plan(plan, require_issue_mapping=True)



    def test_repository_plan_has_unique_issue_mapping_or_explicit_disposition(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        validate_plan(plan, require_issue_mapping=True)
        owners = {}
        for item in plan["tasks"]:
            issue = item.get("issue")
            if issue is None:
                self.assertTrue(item.get("issue_reason", "").strip(), item["id"])
            else:
                self.assertNotIn(issue, owners, f"Issue #{issue} mapped to both {owners.get(issue)} and {item['id']}")
                owners[issue] = item["id"]

    def test_closed_research_tasks_have_verified_pr_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        expected = {
            "M3-OFFLINE-DELIVERY": 210,
            "M4-IRDA-SIR-CONTROLLER": 212,
            "M4-POWER-LIFECYCLE": 245,
        }
        for task_id, pr_number in expected.items():
            with self.subTest(task=task_id):
                self.assertEqual(tasks[task_id]["status"], "verified")
                self.assertEqual(tasks[task_id]["completed_by_pr"], pr_number)

    def test_closed_m4_task_records_have_exact_merge_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"]}
        expected = {
            925: (1362, "46d32ee54504c1606638a23b36eff453ef9e4c6f"),
            922: (1359, "ac6f8092ab9d764736ef60851e89650b9e70b2fa"),
            1018: (1365, "4b4c941d714790fd21013d73e45fa1cb235ac0b4"),
            933: (1367, "bb4f65450e5ff742997e45e56af282278c9ce102"),
            932: (1368, "38c4e88c622417bd597375d7c30d610b22cdc135"),
            938: (1304, "6284817d7001a53386bfca7f1a51780b665307d7"),
            1378: (1383, "062a1972959a636e461db2122ab61089bdeb1099"),
            939: (1398, "ae5b385df40d06f5b9c95942800bf3a59ff5d8b4"),
            1396: (1398, "ae5b385df40d06f5b9c95942800bf3a59ff5d8b4"),
            1399: (1398, "ae5b385df40d06f5b9c95942800bf3a59ff5d8b4"),
        }
        for issue_number, (pr_number, merge_sha) in expected.items():
            with self.subTest(issue=issue_number):
                task = tasks[issue_number]
                self.assertEqual(task["status"], "verified")
                self.assertEqual(task["execution_readiness"], "COMPLETE")
                self.assertEqual(task["completed_by_pr"], pr_number)
                self.assertEqual(task["completed_by_sha"], merge_sha)
                self.assertRegex(task["completed_by_sha"], r"^[0-9a-f]{40}$")


    def test_location_constant_cleanup_task_tracks_the_shared_contract(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        task = tasks["M4-S5-LOCATION-CONST-CLEANUP"]
        self.assertEqual(1396, task["issue"])
        self.assertEqual("verified", task["status"])
        self.assertEqual("COMPLETE", task["execution_readiness"])
        self.assertEqual(1398, task["completed_by_pr"])
        self.assertEqual("ae5b385df40d06f5b9c95942800bf3a59ff5d8b4", task["completed_by_sha"])
        self.assertIn("crates/helmet-location/src/lib.rs", task["paths"])
        self.assertIn("tests/test_seed_plan.py", task["paths"])
        self.assertIn("M4-S5-LOCATION-CONTRACT", task["depends_on"])
        self.assertIn("M4-S5-UWB-SIM", task["depends_on"])
        self.assertIn("M4-S5-BLE-WIFI-SIM", task["depends_on"])
        self.assertIn("M4-S6-WIZARD-SIM-ACTIVATION", task["depends_on"])
        self.assertIn("M4-PLAN-RESP-READY", task["depends_on"])
        self.assertIn("M4-S4-BSP-NRF-DONGLE", task["depends_on"])
        self.assertIn("M4-S12-GNSS-M10", task["depends_on"])
        self.assertIn("M4-S6-PROFILE-CATALOG", task["depends_on"])


    def test_adaptive_rate_format_cleanup_tracks_existing_policy(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        task = tasks["M4-S8-ADAPTIVE-RATE-FORMAT"]
        self.assertEqual(1399, task["issue"])
        self.assertEqual("verified", task["status"])
        self.assertEqual("COMPLETE", task["execution_readiness"])
        self.assertEqual(1398, task["completed_by_pr"])
        self.assertEqual("ae5b385df40d06f5b9c95942800bf3a59ff5d8b4", task["completed_by_sha"])
        self.assertIn("crates/helmet-telemetry-policy/src/lib.rs", task["paths"])
        self.assertIn("M4-S8-ADAPTIVE-RATE", task["depends_on"])
        self.assertIn("M4-S5-LOCATION-CONST-CLEANUP", task["depends_on"])

    def test_plan_maps_live_roadmap_issues_and_m1_runtime_blocker(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        expected = {
            "M0-PLAN": 43, "M0-MERGE": 44, "M0-CI": 45, "M0-EVIDENCE": 46,
            "M0-BOOTSTRAP": 47, "M0-ONBOARDING": 48, "M0-RECIPES": 49,
            "M0-ENTRY": 50, "M0-CLOSEOUT": 51,
            "M1-ENTRY": 52, "M1-DATASETS": 54, "M1-SENSOR": 55,
            "M1-ALGORITHM-DECISIONS": 56, "M1-CORE": 57, "M1-ALERT-THRESHOLDS": 58,
            "M1-ALERT-FSM": 59, "M1-HAL": 60, "M1-SIM": 61, "M1-PY": 62,
            "M1-PROTOCOL": 63, "M1-EVAL": 64, "M1-GATE": 65,
            "M2-ENTRY": 66, "M2-MCU": 67, "M2-PROTO-DECISION": 68,
            "M2-PROTO": 69, "M2-FIRMWARE": 70, "M2-GATE": 71, "M2-GATE-AUTOMATION": 314,
            "M3-ENTRY": 72, "M3-PRIVACY": 73, "M3-GATEWAY": 74,
            "M3-DASHBOARD": 75, "M3-E2E": 76, "M3-GATE": 77,
            "M4-ENTRY": 78, "M4-HARDWARE": 79, "M4-HIL": 80, "M4-GATE": 81, "M4-S13-KICAD-CI": 1405, "M4-CI-BRANCH-NAME-RESOLVER": 1447,
            "M5-ENTRY": 82, "M5-ETHICS": 83, "M5-PREREG": 84,
            "M5-DATA-FLOW-PREP": 569, "M5-PRIVACY-MATRIX-PREP": 570,
            "M5-PROTOCOL-DRAFT-PREP": 571, "M5-PROTOCOL-INTEGRITY-PREP": 572,
            "M4-PHYSICAL-EVIDENCE-TEMPLATES": 573, "M4-PHYSICAL-COVERAGE-PREP": 574,
            "M4-IRDA-APPLICABILITY-PREP": 575,
            "M5-RELEASE-WORKFLOW": 85, "M5-EXPERIMENT": 86,
            "M5-PAPER": 87, "M5-GATE": 88,
            "M1-METRICS": 129, "M1-EVAL-GUARD": 255, "M1-APPROVAL": 53,
            "M1-PHASE-INDEPENDENT-INFRA": 174, "M1-SYNTHETIC-PIPELINE": 258,
            "M2-SENSOR-DEGRADATION": 187, "M3-OFFLINE-DELIVERY": 188,
            "M4-POWER-LIFECYCLE": 189, "M4-POWER-HIL": 195,
            "M4-IRDA-SIR-CONTROLLER": 256, "M4-IRDA-SIR-SOFTWARE": 528, "M4-IRDA-SIR-HIL": 196, "M4-POWER-RECOVERY-SOFTWARE": 529, "M4-HARDWARE-NEUTRALITY-RECONCILE": 564,
            "M1-EDGE-RESEARCH-SKILL": 257, "M1-PLAN-RECONCILIATION": 259,
            "M1-EVAL-RUNTIME-FIX": 269, "M1-PLAN-ISSUE-RECONCILIATION": 271,
            "M1-WORKER-EXECUTION": 140, "M1-ISSUE-SEEDER-HARDENING": 435,
        }
        for task_id, issue_number in expected.items():
            with self.subTest(task=task_id):
                self.assertEqual(tasks[task_id]["issue"], issue_number)
        self.assertIn("M1-EVAL-RUNTIME-FIX", tasks["M1-EVAL"]["depends_on"])
        self.assertEqual(tasks["M5-RELEASE-WORKFLOW"]["completed_by_pr"], 262)
        self.assertEqual(tasks["M1-WORKER-EXECUTION"]["status"], "verified")
        self.assertEqual(tasks["M1-WORKER-EXECUTION"]["completed_by_pr"], 341)

    def test_plan_mutation_and_scheduling_entrypoints_require_strict_issue_mapping(self):
        repo_root = Path(__file__).resolve().parents[1]
        seed_plan = (repo_root / "tools" / "seed-plan.py").read_text(encoding="utf-8")
        orchestrator = (repo_root / "tools" / "orchestrate.py").read_text(encoding="utf-8")
        self.assertIn("validate_plan(plan, require_issue_mapping=True)", seed_plan)
        self.assertIn("validate_plan(plan, require_issue_mapping=True)", orchestrator)

    def test_plan_parallel_groups_preserve_path_ownership(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        # validate_plan rejects overlapping owned paths unless a transitive
        # dependency orders the tasks; parallel workers therefore cannot own
        # the same path without an explicit DAG edge.
        validate_plan(plan, require_issue_mapping=True)

    def test_irda_controller_and_adapter_tasks_preserve_native_gates(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        controller = tasks["M4-IRDA-SIR-CONTROLLER"]
        software = tasks["M4-IRDA-SIR-SOFTWARE"]
        physical = tasks["M4-IRDA-SIR-HIL"]
        self.assertEqual(controller["issue"], 256)
        self.assertNotIn("M4-HARDWARE", controller["depends_on"])
        self.assertIn("M2-PROTO-DECISION", controller["depends_on"])
        self.assertEqual(controller["paths"], ["docs/adr/0011-irda-sir-controller.md"])
        self.assertEqual(software["issue"], 528)
        self.assertIn("M4-IRDA-SIR-CONTROLLER", software["depends_on"])
        self.assertNotIn("M4-HIL", software["depends_on"])
        self.assertFalse(software["evidence_required"])
        self.assertEqual(software["paths"], ["firmware/irda_sir/", "tests/test_irda_sir.py", "firmware/src/lib.rs"])
        self.assertEqual(physical["issue"], 196)
        self.assertIn("M4-IRDA-SIR-CONTROLLER", physical["depends_on"])
        self.assertIn("M4-HIL", physical["depends_on"])
        self.assertIn("M4-IRDA-SIR-SOFTWARE", physical["depends_on"])
        self.assertTrue(physical["evidence_required"])
        self.assertEqual(physical["paths"], ["hil/irda_sir/"])


    def test_m4_candidate_hardware_research_does_not_gate_software_or_profile_acceptance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        independent = [
            "M4-IRDA-SIR-CONTROLLER",
            "M4-HIL-SOFTWARE",
            "M4-HIL-EVIDENCE",
            "M4-POWER-LIFECYCLE",
            "M4-HIL",
            "M4-POWER-HIL",
            "M4-IRDA-SIR-HIL",
        ]
        for task_id in independent:
            with self.subTest(task=task_id):
                self.assertNotIn("M4-HARDWARE", tasks[task_id]["depends_on"])
        self.assertNotIn("M4-HIL", tasks["M4-HIL-SOFTWARE"]["depends_on"])
        self.assertNotIn("M4-HIL", tasks["M4-HIL-EVIDENCE"]["depends_on"])
        self.assertIn("M4-HIL-SOFTWARE", tasks["M4-HIL"]["depends_on"])
        self.assertIn("M4-HIL-EVIDENCE", tasks["M4-HIL"]["depends_on"])
        self.assertIn("M4-HIL", tasks["M4-POWER-HIL"]["depends_on"])
        self.assertIn("M4-HIL", tasks["M4-IRDA-SIR-HIL"]["depends_on"])
        self.assertTrue(tasks["M4-POWER-HIL"]["evidence_required"])
        self.assertTrue(tasks["M4-IRDA-SIR-HIL"]["evidence_required"])
        reconciliation = tasks["M4-HARDWARE-NEUTRALITY-RECONCILE"]
        self.assertEqual(reconciliation["issue"], 564)
        self.assertNotIn("M4-HARDWARE", reconciliation["depends_on"])
        self.assertIn("M4-HIL-SOFTWARE", reconciliation["depends_on"])
        self.assertEqual(reconciliation["status"], "verified")
        self.assertEqual(reconciliation["completed_by_pr"], 563)


    def test_m4_hardware_neutrality_task_completion_is_bound_to_merged_pr(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        task = {item["id"]: item for item in plan["tasks"]}["M4-HARDWARE-NEUTRALITY-RECONCILE"]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["completed_by_pr"], 563)
        self.assertNotIn("M4-HARDWARE", task["depends_on"])

    def test_synthetic_event_pipeline_has_independent_ground_truth_and_path_owners(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        task = tasks["M1-SYNTHETIC-PIPELINE"]
        self.assertEqual(task["issue"], 258)
        self.assertIn("M1-CORE", task["depends_on"])
        self.assertIn("M1-ALGORITHM-DECISIONS", task["depends_on"])
        self.assertIn("M1-METRICS", task["depends_on"])
        self.assertIn("M1-EVAL-GUARD", task["depends_on"])
        self.assertIn("M1-EDGE-RESEARCH-SKILL", task["depends_on"])
        self.assertIn("eval/synthetic_events/", task["paths"])
        self.assertIn("tests/test_synthetic_events.py", task["paths"])
        self.assertIn("docs/proposals/M1-SYNTHETIC-EVAL.md", task["paths"])


    def test_m1_core_foundation_is_algorithm_agnostic(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertNotIn("M1-ALGORITHM-DECISIONS", tasks["M1-CORE"]["depends_on"])
        self.assertIn("M1-SENSOR", tasks["M1-CORE"]["depends_on"])
        self.assertFalse(tasks["M1-CORE"]["evidence_required"])
        self.assertIn("M1-ALGORITHM-DECISIONS", tasks["M1-GATE"]["depends_on"])


    def test_m1_core_does_not_require_experiment_manifest(self):
        repo_root = Path(__file__).resolve().parents[1]
        plan = load_plan(repo_root / "docs" / "plan" / "plan.yaml")
        tasks = {task["id"]: task for task in plan["tasks"]}
        core = tasks["M1-CORE"]

        self.assertEqual(plan["schema_version"], 1)
        self.assertEqual(core["tier"], "T1")
        self.assertFalse(core["evidence_required"])
        self.assertFalse(core["human_gate"])
        self.assertEqual(core["depends_on"], ["M1-ENTRY", "M1-SENSOR"])
        self.assertIn("schema-v2 T4 experiment manifest", core["description"])

        # Keep the existing ordinary CI provenance; it is not a T4 experiment manifest.
        manifest = json.loads(
            (repo_root / "evidence" / "runs" / "m1-core-contracts" / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["run"]["workflow"], "ci-pr")
        self.assertEqual(manifest["run"]["conclusion"], "success")

        # M1-SIM remains a T1 software simulator with its existing no-manifest policy;
        # its T1 exact-head CI and acceptance tests remain mandatory. M1-EVAL and all
        # T4 work retain their evidence-manifest requirements.
        self.assertEqual(tasks["M1-SIM"]["tier"], "T1")
        self.assertFalse(tasks["M1-SIM"]["evidence_required"])
        self.assertFalse(tasks["M1-SIM"]["human_gate"])
        self.assertEqual(
            tasks["M1-SIM"]["acceptance"],
            ["test_seeded_simulation_replay", "test_sensor_fault_injection"],
        )
        self.assertEqual(tasks["M1-EVAL"]["tier"], "T4")
        self.assertTrue(tasks["M1-EVAL"]["evidence_required"])
        self.assertTrue(tasks["M5-EXPERIMENT"]["evidence_required"])
        for task in plan["tasks"]:
            if task["tier"] == "T4":
                self.assertTrue(task["evidence_required"], task["id"])

        self.assertIn("M1-CORE", tasks["M1-GATE"]["depends_on"])
        self.assertIn("M1-GATE", tasks["M2-ENTRY"]["depends_on"])
        validate_plan(plan)

    def test_t4_experiment_cannot_disable_manifest_requirement(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].extend([
            task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]),
            task("M1-PROTOCOL", milestone="M1", paths=["evidence/protocols/test.md"],
                 depends_on=["M1-ENTRY"]),
            task("M1-EXPERIMENT", milestone="M1", paths=["eval/experiment.py"],
                 depends_on=["M1-PROTOCOL"], tier="T4", evidence_required=False),
        ])
        with self.assertRaisesRegex(GraphError, "experiment tasks must require an evidence manifest"):
            validate_plan(plan)

    def test_m1_eval_guard_is_in_plan_and_t4_depends_on_it(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertIn("M1-PROTOCOL", tasks["M1-EVAL-GUARD"]["depends_on"])
        self.assertIn("M1-METRICS", tasks["M1-EVAL-GUARD"]["depends_on"])
        self.assertIn("M1-EVAL-GUARD", tasks["M1-EVAL"]["depends_on"])
        self.assertEqual(tasks["M1-EVAL-GUARD"]["issue"], 255)
        self.assertEqual(tasks["M1-EVAL"]["issue"], 64)
        self.assertEqual(tasks["M1-EVAL"]["tier"], "T4")
        self.assertFalse(tasks["M1-EVAL"]["human_gate"])
        validate_plan(plan)

    def test_m1_gate_requires_algorithm_decision(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertIn("M1-ALGORITHM-DECISIONS", tasks["M1-GATE"]["depends_on"])

    def test_sequential_tasks_can_reuse_paths_after_dependency(self):
        plan = valid_plan()
        plan["tasks"][2]["paths"] = ["tools/plan.py/subdir"]
        self.assertEqual(validate_plan(plan), ["M0-ENTRY", "M0-PLAN", "M0-CI", "M0-CLOSEOUT"])

    def test_parallel_tasks_cannot_reuse_paths(self):
        plan = valid_plan()
        plan["tasks"][2]["paths"] = ["tools/plan.py/subdir"]
        plan["tasks"][2]["depends_on"] = []
        with self.assertRaisesRegex(GraphError, "overlaps without dependency ordering"):
            validate_plan(plan)

    def test_shared_registry_paths_do_not_require_dependency_edges(self):
        plan = valid_plan()
        shared_paths = [
            "docs/plan/plan.yaml",
            "tests/test_seed_plan.py",
            "tests/test_task_graph.py",
            "tools/task_graph.py",
        ]
        plan["tasks"][1]["paths"] = shared_paths
        plan["tasks"][2]["paths"] = shared_paths
        plan["tasks"][2]["depends_on"] = []
        validate_plan(plan)

    def test_workspace_manifests_are_shared_registry_paths(self):
        plan = valid_plan()
        shared_paths = ["Cargo.toml", "Cargo.lock"]
        plan["tasks"][1]["paths"] = shared_paths
        plan["tasks"][2]["paths"] = shared_paths
        plan["tasks"][2]["depends_on"] = []
        validate_plan(plan)

    def test_shared_path_policy_matches_adr_and_contract_exactly(self):
        expected = frozenset({
            "Cargo.toml",
            "Cargo.lock",
            "docs/plan/plan.yaml",
            "tests/test_seed_plan.py",
            "tests/test_task_graph.py",
            "tools/task_graph.py",
        })
        self.assertEqual(SHARED_REGISTRY_PATHS, expected)
        self.assertEqual(SHARED_REGISTRY_PREFIXES, ("docs/plan/tasks/",))

        repo_root = Path(__file__).resolve().parents[1]
        adr = (repo_root / "docs" / "adr" / "0025-shared-plan-registry-paths.md").read_text()
        contract = (repo_root / "AGENT-CONTRACT.md").read_text()
        for path in expected:
            with self.subTest(path=path):
                self.assertIn(chr(96) + path + chr(96), adr)
                self.assertIn(chr(96) + path + chr(96), contract)
        self.assertIn("direct-child JSON fragment", adr)
        self.assertIn("direct-child JSON fragment", contract)

    def test_task_fragment_shared_namespace_is_top_level_lowercase_json_only(self):
        self.assertTrue(is_shared_registry_path("docs/plan/tasks/core-tasks-01.json"))
        self.assertTrue(is_shared_registry_path("docs/plan/tasks/m4-plan-maintenance.json"))
        self.assertFalse(is_shared_registry_path("docs/plan/tasks/nested/core-tasks-01.json"))
        self.assertFalse(is_shared_registry_path("docs/plan/tasks/README.md"))
        self.assertFalse(is_shared_registry_path("docs/plan/tasks/.hidden.json"))
        self.assertFalse(is_shared_registry_path("docs/plan/tasks/Core-Tasks.json"))

    def test_parent_directory_cannot_claim_shared_registry_path(self):
        plan = valid_plan()
        plan["tasks"][1]["paths"] = ["docs/plan/"]
        with self.assertRaisesRegex(
            GraphError, "cannot claim parent directory of shared registry path"
        ):
            validate_plan(plan)

    def test_task_fragment_paths_are_shared_registry_paths(self):
        plan = valid_plan()
        fragment_path = "docs/plan/tasks/m4-post-1090-firmware.json"
        plan["tasks"][1]["paths"] = [fragment_path]
        plan["tasks"][2]["paths"] = [fragment_path]
        plan["tasks"][2]["depends_on"] = []
        validate_plan(plan)

    def test_parent_directory_cannot_claim_task_fragment_registry(self):
        for parent in ("docs/plan", "docs/plan/tasks"):
            plan = valid_plan()
            plan["tasks"][1]["paths"] = [parent]
            with self.assertRaisesRegex(
                GraphError, "cannot claim parent directory of shared registry path"
            ):
                validate_plan(plan)

    def test_phase_independent_infrastructure_can_be_prepared_before_entry_gate(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].append(task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]))
        plan["tasks"].append(task(
            "M1-RELEASE-INFRA", milestone="M1", paths=[".github/workflows/evidence.yml"],
            depends_on=["M0-PLAN"], phase_independent=True, runtime_gate="M1-ENTRY",
        ))
        validate_plan(plan)

    def test_phase_independent_infrastructure_requires_exact_runtime_gate(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].append(task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]))
        plan["tasks"].append(task(
            "M1-RELEASE-INFRA", milestone="M1", paths=[".github/workflows/evidence.yml"],
            phase_independent=True, runtime_gate="M1-GATE",
        ))
        with self.assertRaisesRegex(GraphError, "exact milestone entry"):
            validate_plan(plan)

    def test_phase_independent_infrastructure_cannot_depend_on_runtime_gate(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].append(task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]))
        plan["tasks"].append(task(
            "M1-RELEASE-INFRA", milestone="M1", paths=[".github/workflows/evidence.yml"],
            depends_on=["M1-ENTRY"], phase_independent=True, runtime_gate="M1-ENTRY",
        ))
        with self.assertRaisesRegex(GraphError, "must not depend on its runtime gate"):
            validate_plan(plan)
    def test_phase_independent_infrastructure_is_limited_to_safe_t1(self):
        for extra in ({"tier": "T2"}, {"research": True}, {"evidence_required": True}, {"human_gate": True}):
            with self.subTest(extra=extra):
                plan = valid_plan()
                plan["epics"].append({"id": "M1"})
                plan["tasks"].append(task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]))
                plan["tasks"].append(task(
                    "M1-RELEASE-INFRA", milestone="M1", paths=[".github/workflows/evidence.yml"],
                    phase_independent=True, runtime_gate="M1-ENTRY", **extra,
                ))
                with self.assertRaisesRegex(GraphError, "phase-independent tasks must be pathful T1"):
                    validate_plan(plan)

    def test_m5_release_infrastructure_is_preparable_but_publication_remains_gated(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        release = tasks["M5-RELEASE-WORKFLOW"]
        self.assertTrue(release["phase_independent"])
        self.assertEqual(release["runtime_gate"], "M5-ENTRY")
        self.assertNotIn("M5-ENTRY", release["depends_on"])
        self.assertIn("M5-RELEASE-WORKFLOW", tasks["M5-EXPERIMENT"]["depends_on"])
        self.assertIn("M5-PREREG", tasks["M5-EXPERIMENT"]["depends_on"])
        self.assertIn("M5-ENTRY", tasks["M5-ETHICS"]["depends_on"])
        self.assertIn("M5-ETHICS", tasks["M5-PREREG"]["depends_on"])
    def test_future_milestone_tasks_must_depend_on_entry_gate(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].append(task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]))
        plan["tasks"].append(task("M1-CORE", milestone="M1", paths=["crates/core/"]))
        with self.assertRaisesRegex(GraphError, "must depend transitively"):
            validate_plan(plan)

    def test_milestone_entry_chain_is_sequential(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].append(task("M1-ENTRY", milestone="M1"))
        with self.assertRaisesRegex(GraphError, "previous milestone exit gate"):
            validate_plan(plan)

    def test_t4_experiment_requires_protocol_ancestor(self):
        plan = valid_plan()
        plan["epics"].append({"id": "M1"})
        plan["tasks"].extend([
            task("M1-ENTRY", milestone="M1", depends_on=["M0-CLOSEOUT"]),
            task("M1-PROTOCOL", milestone="M1", paths=["evidence/protocols/test.md"], depends_on=["M1-ENTRY"]),
            task("M1-EXPERIMENT", milestone="M1", paths=["eval/experiment.py"],
                 depends_on=["M1-ENTRY"], tier="T4", evidence_required=True),
        ])
        with self.assertRaisesRegex(GraphError, "must depend on a protocol task"):
            validate_plan(plan)

    def test_rejects_unknown_dependency(self):
        plan = valid_plan()
        plan["tasks"][1]["depends_on"] = ["M0-MISSING"]
        with self.assertRaisesRegex(GraphError, "unknown dependency"):
            validate_plan(plan)

    def test_rejects_cycle(self):
        plan = valid_plan()
        plan["tasks"][1]["depends_on"] = ["M0-CI"]
        plan["tasks"][2]["depends_on"] = ["M0-PLAN"]
        with self.assertRaisesRegex(GraphError, "cycle"):
            validate_plan(plan)

    def test_rejects_overlapping_path_ownership(self):
        plan = valid_plan()
        plan["tasks"][2]["paths"] = ["tools/plan.py/child.py"]
        plan["tasks"][2]["depends_on"] = []
        with self.assertRaisesRegex(GraphError, "overlaps without dependency ordering"):
            validate_plan(plan)

    def test_rejects_windows_path_traversal(self):
        plan = valid_plan()
        plan["tasks"][1]["paths"] = ["..\\outside"]
        with self.assertRaisesRegex(GraphError, "unsafe"):
            validate_plan(plan)

    def test_rejects_noncanonical_path(self):
        plan = valid_plan()
        plan["tasks"][1]["paths"] = ["tools//runner.py"]
        with self.assertRaisesRegex(GraphError, "noncanonical"):
            validate_plan(plan)

    def test_rejects_non_string_status(self):
        plan = valid_plan()
        plan["tasks"][1]["status"] = []
        with self.assertRaisesRegex(GraphError, "status"):
            validate_plan(plan)

    def test_rejects_boolean_issue_number(self):
        plan = valid_plan()
        plan["tasks"][1]["issue"] = True
        with self.assertRaisesRegex(GraphError, "issue"):
            validate_plan(plan)

    def test_rejects_path_traversal(self):
        plan = valid_plan()
        plan["tasks"][1]["paths"] = ["../secrets"]
        with self.assertRaisesRegex(GraphError, "unsafe"):
            validate_plan(plan)

    def test_rejects_duplicate_ids(self):
        plan = valid_plan()
        plan["tasks"].append(task("M0-PLAN"))
        with self.assertRaisesRegex(GraphError, "duplicate"):
            validate_plan(plan)

    def test_rejects_invalid_schema(self):
        plan = valid_plan()
        plan["schema_version"] = 2
        with self.assertRaisesRegex(GraphError, "schema_version"):
            validate_plan(plan)



    def test_completed_m1_research_tasks_record_merge_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertEqual(tasks["M1-EDGE-RESEARCH-SKILL"]["status"], "verified")
        self.assertEqual(tasks["M1-EDGE-RESEARCH-SKILL"]["completed_by_pr"], 190)
        self.assertEqual(tasks["M1-SYNTHETIC-PIPELINE"]["status"], "verified")
        self.assertEqual(tasks["M1-SYNTHETIC-PIPELINE"]["completed_by_pr"], 218)
        reconciliation = tasks["M1-PLAN-RECONCILIATION"]
        self.assertEqual(reconciliation["issue"], 259)
        self.assertEqual(reconciliation["depends_on"], ["M1-SYNTHETIC-PIPELINE", "M0-PLAN"])
        self.assertEqual(reconciliation["status"], "verified")
        self.assertEqual(reconciliation["completed_by_pr"], 241)


    def test_power_lifecycle_and_hil_tasks_preserve_plan_and_profile_gates(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        lifecycle = tasks["M4-POWER-LIFECYCLE"]
        hil = tasks["M4-POWER-HIL"]
        self.assertEqual(lifecycle["issue"], 189)
        self.assertIn("M0-PLAN", lifecycle["depends_on"])
        self.assertIn("M1-PHASE-INDEPENDENT-INFRA", lifecycle["depends_on"])
        self.assertIn("M1-EDGE-RESEARCH-SKILL", lifecycle["depends_on"])
        self.assertIn("M1-SYNTHETIC-PIPELINE", lifecycle["depends_on"])
        self.assertIn("M1-PLAN-RECONCILIATION", lifecycle["depends_on"])
        self.assertNotIn("M4-HARDWARE", lifecycle["depends_on"])
        self.assertIn("docs/plan/plan.yaml", lifecycle["paths"])
        self.assertEqual(hil["issue"], 195)
        self.assertIn("M4-POWER-LIFECYCLE", hil["depends_on"])
        self.assertIn("M4-HIL", hil["depends_on"])
        self.assertIn("M1-ISSUE-SEEDER-HARDENING", hil["depends_on"])
        self.assertTrue(hil["evidence_required"])
        self.assertEqual(hil["paths"], ["hil/power/", "docs/plan/plan.yaml"])


    def test_closed_research_tasks_record_verified_merge_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        expected = {
            "M3-OFFLINE-DELIVERY": {
                "issue": 188,
                "completed_by_pr": 210,
                "depends_on": ["M3-ENTRY", "M2-PROTO-DECISION", "M3-PRIVACY"],
            },
            "M4-IRDA-SIR-CONTROLLER": {
                "issue": 256,
                "completed_by_pr": 212,
                "depends_on": ["M4-ENTRY", "M2-PROTO-DECISION"],
            },
            "M4-POWER-LIFECYCLE": {
                "issue": 189,
                "completed_by_pr": 245,
                "depends_on": [
                    "M1-EDGE-RESEARCH-SKILL", "M0-PLAN", "M4-ENTRY",
                    "M1-PHASE-INDEPENDENT-INFRA", "M1-SYNTHETIC-PIPELINE",
                    "M1-PLAN-RECONCILIATION",
                ],
            },
            "M5-DATA-FLOW-PREP": {"issue": 569, "completed_by_pr": 576, "depends_on": ["M3-PRIVACY", "M4-ENTRY"]},
            "M5-PRIVACY-MATRIX-PREP": {"issue": 570, "completed_by_pr": 576, "depends_on": ["M5-DATA-FLOW-PREP"]},
            "M5-PROTOCOL-DRAFT-PREP": {"issue": 571, "completed_by_pr": 576, "depends_on": ["M5-DATA-FLOW-PREP", "M5-PRIVACY-MATRIX-PREP"]},
            "M5-PROTOCOL-INTEGRITY-PREP": {"issue": 572, "completed_by_pr": 576, "depends_on": ["M5-PROTOCOL-DRAFT-PREP"]},
        }
        for task_id, fields in expected.items():
            with self.subTest(task=task_id):
                task = tasks[task_id]
                self.assertEqual(task["status"], "verified")
                self.assertTrue(task["research"])
                self.assertFalse(task["evidence_required"])
                self.assertFalse(task["human_gate"])
                for field, value in fields.items():
                    self.assertEqual(task[field], value)
        validate_plan(plan)

    def test_live_closed_task_status_matches_merged_pr_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}

        expected = {
            "M1-EVAL": (64, 296),
            "M1-GATE": (65, 296),
            "M2-MCU": (67, 308),
            "M2-PROTO-DECISION": (68, 310),
            "M2-PROTO": (69, 319),
            "M2-GATE-AUTOMATION": (314, 315),
            "M1-EVAL-RUNTIME-FIX": (269, 274),
            "M1-WORKER-EXECUTION": (140, 341),
            "M3-GATEWAY": (74, 488),
            "M3-E2E": (76, 489),
            "M3-GATE": (77, 489),
            "M4-ENTRY": (78, 489),
            "M4-S4-BSP-RP2040": (925, 1362),
            "M4-CI-ESPUP-TOKEN": (1393, 1403),
            "M4-S4-BSP-ESP32S3": (924, 1411),
            "M4-PROFILE-REGISTRY": (583, 663),
            "M4-PROFILE-ONBOARDING": (584, 666),
            "M4-HARDWARE": (79, 490),
            "M1-PLAN-ISSUE-RECONCILIATION": (271, 273),
            "M4-IRDA-SIR-SOFTWARE": (528, 532),
            "M4-POWER-RECOVERY-SOFTWARE": (529, 533),
            "M5-DATA-FLOW-PREP": (569, 576),
            "M5-PRIVACY-MATRIX-PREP": (570, 576),
            "M5-PROTOCOL-DRAFT-PREP": (571, 576),
            "M5-PROTOCOL-INTEGRITY-PREP": (572, 576),
            "M4-PHYSICAL-EVIDENCE-TEMPLATES": (573, 576),
            "M4-PHYSICAL-COVERAGE-PREP": (574, 576),
            "M4-IRDA-APPLICABILITY-PREP": (575, 576),
        }
        for task_id, (issue_number, pr_number) in expected.items():
            with self.subTest(task=task_id):
                task = tasks[task_id]
                self.assertEqual(task["issue"], issue_number)
                self.assertEqual(task["status"], "verified")
                self.assertEqual(task["completed_by_pr"], pr_number)

        # M2 entry is a pathless gate accepted by the canonical gate workflow,
        # so it has no implementation PR provenance.
        self.assertEqual(tasks["M2-ENTRY"]["issue"], 66)
        self.assertEqual(tasks["M2-ENTRY"]["status"], "verified")
        self.assertNotIn("completed_by_pr", tasks["M2-ENTRY"])

        # Research acceptance is not physical hardware acceptance.
        self.assertTrue(tasks["M4-HARDWARE"]["research"])
        self.assertEqual(tasks["M4-HIL"]["status"], "planned")
        self.assertEqual(tasks["M4-GATE"]["status"], "planned")
        self.assertEqual(tasks["M4-IRDA-SIR-SOFTWARE"]["status"], "verified")
        self.assertEqual(tasks["M4-IRDA-SIR-SOFTWARE"]["completed_by_pr"], 532)
        self.assertEqual(tasks["M4-IRDA-SIR-HIL"]["status"], "planned")
        self.assertEqual(tasks["M4-POWER-RECOVERY-SOFTWARE"]["status"], "verified")
        self.assertEqual(tasks["M4-POWER-RECOVERY-SOFTWARE"]["completed_by_pr"], 533)
        self.assertEqual(tasks["M4-POWER-HIL"]["status"], "planned")
        self.assertTrue(tasks["M4-HIL"]["evidence_required"])
        self.assertEqual(tasks["M5-ENTRY"]["status"], "planned")
        for task_id in ("M5-ETHICS", "M5-PREREG", "M5-EXPERIMENT", "M5-PAPER", "M5-GATE"):
            self.assertEqual(tasks[task_id]["status"], "planned")
        self.assertIn("M4-HIL", tasks["M4-GATE"]["depends_on"])
        self.assertIn("M4-GATE", tasks["M5-ENTRY"]["depends_on"])
        validate_plan(plan)


    def test_profile_dashboard_resolver_is_verified_after_merge(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        onboarding = tasks["M4-PROFILE-ONBOARDING"]
        resolver = tasks["M4-PROFILE-DASHBOARD-RESOLVER"]

        self.assertEqual(onboarding["status"], "verified")
        self.assertEqual(onboarding["completed_by_pr"], 666)
        self.assertEqual(resolver["issue"], 669)
        self.assertEqual(resolver["issue_title"], "feat(dashboard): expose the native hardware profile compatibility resolver")
        self.assertEqual(resolver["status"], "verified")
        self.assertEqual(resolver["completed_by_pr"], 672)
        self.assertEqual(
            resolver["depends_on"],
            [
                "M1-HAL", "M1-PY", "M2-FIRMWARE", "M2-PROTO", "M3-GATEWAY",
                "M3-DASHBOARD", "M4-ENTRY", "M4-PROFILE-SCHEMA",
                "M4-PROFILE-RESOLVER", "M4-PROFILE-REGISTRY", "M4-DRIVER-CATALOG",
                "M4-SECOND-MCU-BSP", "M4-PROFILE-ONBOARDING",
            ],
        )
        self.assertTrue(resolver["agent_executable"])
        self.assertEqual(resolver["execution_readiness"], "COMPLETE")
        self.assertFalse(resolver["human_gate"])
        self.assertFalse(resolver["mandatory_gate"])
        validate_plan(plan)

    def test_driver_trust_and_max86141_workspace_dependencies_are_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        trust = tasks["M4-DRIVER-TRUST"]
        ppg = tasks["M4-PPG-MAX86141"]
        max30102 = tasks["M4-PPG-MAX30102"]
        virtual_hardware = tasks["M4-VIRTUAL-HARDWARE"]

        self.assertEqual(trust["status"], "verified")
        self.assertEqual(trust["completed_by_pr"], 671)
        self.assertEqual(trust["execution_readiness"], "COMPLETE")
        self.assertEqual(ppg["issue"], 588)
        self.assertEqual(ppg["status"], "verified")
        self.assertEqual(ppg["completed_by_pr"], 673)
        self.assertEqual(ppg["execution_readiness"], "COMPLETE")
        self.assertEqual(max30102["issue"], 589)
        self.assertEqual(
            max30102["paths"],
            [
                "Cargo.toml",
                "Cargo.lock",
                "crates/helmet-drivers-ppg-max30102/",
                "tests/support/driver_conformance.py",
                "tests/test_max30102_driver.py",
                "tests/test_universal_hardware_plan.py",
                "tests/test_task_graph.py",
                "tools/ci_check.sh",
            ],
        )
        self.assertEqual(max30102["depends_on"], ["M0-PLAN","M0-PLAN-SEED-BOUNDED-EXECUTION","M1-APPROVAL","M1-EVAL-GUARD","M1-ISSUE-SEEDER-HARDENING","M1-PHASE-INDEPENDENT-INFRA","M1-PLAN-ISSUE-RECONCILIATION","M1-PLAN-RECONCILIATION","M1-PY","M2-PROTO","M4-ALERT-OUTPUTS","M4-BUS-ABSTRACTIONS","M4-DRIVER-CATALOG","M4-DRIVER-CONFORMANCE","M4-ENTRY","M4-GOVERNANCE-RECONCILE","M4-HARDWARE-NEUTRALITY-RECONCILE","M4-PLAN-EXTENSION","M4-PLAN-GRAPH-CI","M4-PROFILE-DASHBOARD-RESOLVER","M4-PROFILE-REGISTRY","M4-PROFILE-RESOLVER","M4-SECOND-MCU-BSP","M4-PPG-MAX86141"])
        icm42686 = tasks["M4-IMU-ICM42686"]
        self.assertEqual(
            icm42686["paths"],
            [
                "Cargo.toml",
                "Cargo.lock",
                "crates/helmet-drivers-imu-icm42686/",
                "tests/test_icm42686_driver.py",
                "tests/test_task_graph.py",
                "tests/test_universal_hardware_plan.py",
                "tools/ci_check.sh",
            ],
        )
        self.assertEqual(icm42686["depends_on"], ["M0-PLAN","M0-PLAN-SEED-BOUNDED-EXECUTION","M1-APPROVAL","M1-EVAL-GUARD","M1-ISSUE-SEEDER-HARDENING","M1-PHASE-INDEPENDENT-INFRA","M1-PLAN-ISSUE-RECONCILIATION","M1-PLAN-RECONCILIATION","M1-PY","M2-PROTO","M4-ALERT-OUTPUTS","M4-BUS-ABSTRACTIONS","M4-DRIVER-CATALOG","M4-DRIVER-CONFORMANCE","M4-ENTRY","M4-GOVERNANCE-RECONCILE","M4-HARDWARE-NEUTRALITY-RECONCILE","M4-PLAN-EXTENSION","M4-PLAN-GRAPH-CI","M4-PROFILE-DASHBOARD-RESOLVER","M4-PROFILE-REGISTRY","M4-PROFILE-RESOLVER","M4-SECOND-MCU-BSP","M4-PPG-MAX86141","M4-PPG-MAX30102"])
        self.assertFalse(icm42686["agent_executable"])
        self.assertEqual(icm42686["execution_readiness"], "COMPLETE")
        self.assertEqual(icm42686["completed_by_pr"], 678)

        self.assertEqual(max30102["status"], "verified")
        self.assertEqual(max30102["completed_by_pr"], 676)
        self.assertFalse(max30102["agent_executable"])
        self.assertEqual(max30102["execution_readiness"], "COMPLETE")
        self.assertEqual(virtual_hardware["issue"], 594)
        self.assertEqual(virtual_hardware["status"], "verified")
        self.assertEqual(virtual_hardware["completed_by_pr"], 674)
        self.assertEqual(virtual_hardware["execution_readiness"], "COMPLETE")
        self.assertEqual(
            ppg["depends_on"],
            ["M0-PLAN","M0-PLAN-SEED-BOUNDED-EXECUTION","M1-APPROVAL","M1-EVAL-GUARD","M1-ISSUE-SEEDER-HARDENING","M1-PHASE-INDEPENDENT-INFRA","M1-PLAN-ISSUE-RECONCILIATION","M1-PLAN-RECONCILIATION","M1-PY","M2-PROTO","M4-ALERT-OUTPUTS","M4-BUS-ABSTRACTIONS","M4-DRIVER-CATALOG","M4-DRIVER-CONFORMANCE","M4-ENTRY","M4-GOVERNANCE-RECONCILE","M4-HARDWARE-NEUTRALITY-RECONCILE","M4-PLAN-EXTENSION","M4-PLAN-GRAPH-CI","M4-PROFILE-DASHBOARD-RESOLVER","M4-PROFILE-REGISTRY","M4-PROFILE-RESOLVER","M4-SECOND-MCU-BSP"],
        )
        self.assertEqual(
            ppg["paths"],
            [
                "Cargo.toml",
                "Cargo.lock",
                "crates/helmet-drivers-ppg-max86141/",
                "tests/test_max86141_driver.py",
                "tests/test_task_graph.py",
                "tools/ci_check.sh",
            ],
        )
        self.assertTrue(ppg["agent_executable"])
        self.assertEqual(ppg["execution_readiness"], "COMPLETE")

    def test_unverified_tasks_follow_issue_creation_decision_classification(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        validate_plan(plan, require_issue_mapping=True)
        acquisition = next(task for task in plan["tasks"] if task["id"] == "M4-ACQUISITION")
        self.assertEqual(acquisition["status"], "verified")
        self.assertEqual(acquisition["completed_by_pr"], 686)
        self.assertFalse(acquisition["mandatory_gate"])
        remaining = {task["id"]: task for task in plan["tasks"] if task.get("status") != "verified"}
        self.assertNotIn("M4-HDOC-COVERAGE-MAP", remaining)
        self.assertNotIn("M4-S2-SELECTOR", remaining)
        self.assertNotIn("M4-FND-ADR-GOVERNANCE", remaining)
        self.assertNotIn("M4-WORKER-API-AUTH", remaining)
        self.assertNotIn("M4-HDOC-DDD-ARCH", remaining)
        self.assertNotIn("M4-HDOC-REQ-TRACE", remaining)
        firmware_update = next(task for task in plan["tasks"] if task["id"] == "M4-FIRMWARE-UPDATE")
        self.assertEqual(firmware_update["status"], "verified")
        self.assertEqual(firmware_update["completed_by_pr"], 725)
        self.assertEqual(firmware_update["execution_readiness"], "COMPLETE")
        firmware_matrix = next(task for task in plan["tasks"] if task["id"] == "M4-FIRMWARE-MATRIX")
        self.assertEqual(firmware_matrix["status"], "verified")
        self.assertEqual(firmware_matrix["completed_by_pr"], 696)
        self.assertEqual(firmware_matrix["execution_readiness"], "COMPLETE")
        accessibility = next(task for task in plan["tasks"] if task["id"] == "M4-DASHBOARD-ACCESSIBILITY")
        self.assertEqual(accessibility["status"], "verified")
        self.assertEqual(accessibility["completed_by_pr"], 736)
        self.assertEqual(accessibility["execution_readiness"], "COMPLETE")
        inventory = next(task for task in plan["tasks"] if task["id"] == "M4-DEVICE-INVENTORY")
        self.assertEqual(inventory["status"], "verified")
        self.assertEqual(inventory["completed_by_pr"], 719)
        self.assertEqual(inventory["execution_readiness"], "COMPLETE")
        telemetry = next(task for task in plan["tasks"] if task["id"] == "M4-TELEMETRY-VIEW")
        self.assertEqual(telemetry["status"], "verified")
        self.assertEqual(telemetry["completed_by_pr"], 732)
        self.assertEqual(telemetry["execution_readiness"], "COMPLETE")
        main_guard = next(task for task in plan["tasks"] if task["id"] == "M4-MAIN-GUARD-RANGE")
        self.assertEqual(main_guard["status"], "verified")
        self.assertEqual(main_guard["completed_by_pr"], 734)
        self.assertEqual(main_guard["execution_readiness"], "COMPLETE")
        gateway_correlation = next(task for task in plan["tasks"] if task["id"] == "M4-MAIN-GUARD-CORRELATION")
        self.assertEqual(gateway_correlation["issue"], 1352)
        self.assertEqual(gateway_correlation["status"], "verified")
        self.assertEqual(gateway_correlation["completed_by_pr"], 1353)
        self.assertEqual(gateway_correlation["execution_readiness"], "COMPLETE")
        self.assertIn("M4-MAIN-GUARD-RANGE", gateway_correlation["depends_on"])
        self.assertIn("M0-PLAN-SEED-BOUNDED-EXECUTION", gateway_correlation["depends_on"])
        self.assertIn("M4-PRODUCT-PLAN-REGISTRATION", gateway_correlation["depends_on"])
        self.assertIn("M4-PLAN-FRAGMENT-REGISTRY", gateway_correlation["depends_on"])
        identity_audit = next(task for task in plan["tasks"] if task["id"] == "M4-IDENTITY-AUDIT")
        self.assertEqual(identity_audit["status"], "verified")
        self.assertEqual(identity_audit["completed_by_pr"], 688)
        self.assertEqual(identity_audit["execution_readiness"], "COMPLETE")
        mechanical = next(task for task in plan["tasks"] if task["id"] == "M4-MECHANICAL-INTEGRATION")
        self.assertEqual(mechanical["status"], "verified")
        self.assertEqual(mechanical["completed_by_pr"], 690)
        self.assertEqual(mechanical["execution_readiness"], "COMPLETE")

        compatibility = next(task for task in plan["tasks"] if task["id"] == "M4-COMPATIBILITY-MATRIX")
        self.assertEqual(compatibility["status"], "verified")
        self.assertEqual(compatibility["completed_by_pr"], 694)
        self.assertEqual(compatibility["execution_readiness"], "COMPLETE")

        expected_external = {
            "M4-GATE",
            "M4-HIL",
            "M4-IRDA-SIR-HIL",
            "M4-POWER-HIL",
            "M5-ENTRY",
            "M5-ETHICS",
            "M5-EXPERIMENT",
            "M5-GATE",
            "M5-PAPER",
            "M5-PREREG",
        }
        expected_agent = {
            "M4-FND-A11Y-APPS",
            "M4-FND-CAPACITY",
            "M4-FND-DATA-CATALOG",
            "M4-FND-DESIGN-SYSTEM",
            "M4-FND-FHIR",            "M4-FND-IEEE11073",
            "M4-FND-IMMUTABLE-AUDIT",
            "M4-FND-LORAWAN",            "M4-FND-SAST-DAST",            "M4-FND-SPARKPLUG",
            "M4-FND-STAGING-CD",            "M4-S10-MOBILE-E2E",            "M4-S10-URGENT-NOTIFY-POLICY",            "M4-S12-BG95",
            "M4-S12-COMPAT-CI",
            "M4-S12-DW3000",
            "M4-S12-NO-CORE-GUARANTEE",
            "M4-S12-SX1262",            "M4-S13-FIDELITY",
            "M4-S14-COMPOSE-PROFILES",
            "M4-S14-EXPERIMENT-MANAGER",
            "M4-S14-MOCK-TOOL",            "M4-S14-README-QUICKSTART",
            "M4-S14-RESEARCH-ENV",
            "M4-S14-RESEARCH-USER-ACCEPT",
            "M4-S4-EXAMPLE-FULL-SIM",
            "M4-S5-DASHBOARD-MAP",
            "M4-S9-DEBUG-PANEL",
            "M4-S9-EMPTY-ONBOARDING",
            "M4-S9-ERROR-RECOVERY",
            "M4-S9-SIMPLE-LIVE",
            "M4-UX-PROGRESSIVE-DISCLOSURE",
        }
        verified_task_ids = {
            "M4-FND-FMEA",
            "M4-FND-METRICS-OPS",
            "M4-S11-RUNBOOKS",
            "M4-FND-ONCALL-GOVERNANCE",
            "M4-FND-SYNTHETIC-MONITOR",
            "M4-S10-SOS",
            "M4-S13-BEHAVIORAL-MODELS",
            "M4-S14-OPS-DOCS",
            "M4-FND-SLO-BUDGET",
            "M4-S10-URGENT-NOTIFY-POLICY",
            "M4-FND-SECURE-BOOT",
            "M4-S11-CHAOS",
            "M4-S8-BENCH",
            "M4-S5-FUSION",
            "M4-UX-USABILITY-PREP",
            "M4-S10-HEALTH-STATUS",
            "M4-S10-PRIVACY",
            "M4-S11-SOAK-LOAD",
            "M4-S12-BME680",
            "M4-S12-MPU6050",
            "M4-S10-WORKER-PRIVACY-API",
            "M4-S10-LOCAL-ALERTS",
        }
        verified_tasks = {
            task_id: next(task for task in plan["tasks"] if task["id"] == task_id)
            for task_id in verified_task_ids
        }
        for task in verified_tasks.values():
            self.assertEqual("verified", task["status"])
            self.assertEqual("COMPLETE", task["execution_readiness"])
        self.assertEqual(1578, verified_tasks["M4-FND-SECURE-BOOT"]["completed_by_pr"])
        self.assertEqual(
            "b36c7b0fe822e7608c39dc52fb940421fc79e89e",
            verified_tasks["M4-FND-SECURE-BOOT"]["completed_by_sha"],
        )
        self.assertEqual(955, verified_tasks["M4-S8-BENCH"]["issue"])
        self.assertEqual(978, verified_tasks["M4-S11-CHAOS"]["issue"])
        expected_completed_prs = {
            "M4-S5-FUSION": 1518,
            "M4-UX-USABILITY-PREP": 1591,
            "M4-S10-HEALTH-STATUS": 1585,
            "M4-S10-PRIVACY": 1563,
            "M4-S11-SOAK-LOAD": 1587,
            "M4-S12-BME680": 1577,
            "M4-S12-MPU6050": 1612,
            "M4-S10-WORKER-PRIVACY-API": 1553,
            "M4-S10-LOCAL-ALERTS": 1602,
            "M4-FND-FMEA": 1605,
            "M4-FND-METRICS-OPS": 1537,
            "M4-S11-RUNBOOKS": 1583,
            "M4-FND-ONCALL-GOVERNANCE": 1598,
            "M4-FND-SYNTHETIC-MONITOR": 1597,
            "M4-S10-SOS": 1603,
            "M4-S13-BEHAVIORAL-MODELS": 1574,
            "M4-S14-OPS-DOCS": 1595,
            "M4-FND-SLO-BUDGET": 1592,
            "M4-S10-URGENT-NOTIFY-POLICY": 1604,
        }
        expected_completed_shas = {
            "M4-S5-FUSION": "108f8d5fcb18f80f5b2a45db7cd66fecb35d52b1",
            "M4-UX-USABILITY-PREP": "75a7ae511f4a764db0f4d8a26d02a94f0eb4e226",
            "M4-S10-HEALTH-STATUS": "0451ff145a6d441175fc21718ecfd6f297f68c76",
            "M4-S10-PRIVACY": "3642c16d4fad4594245ea2be36830519ead90b3b",
            "M4-S11-SOAK-LOAD": "2993d910f9d8cccc6a5b3581d3782ecca4cdbc83",
            "M4-S12-BME680": "c7d5f1b43a20131a61e77719e0dc301e3ca0c059",
            "M4-S12-MPU6050": "d309055313718c633266cac894b43a8688649c99",
            "M4-S10-WORKER-PRIVACY-API": "c5a8546acb5cbabfe0f3e2b4190c416dd9748859",
            "M4-S10-LOCAL-ALERTS": "d39b65f23b1d026ff842320432c0954a2e747a21",
            "M4-FND-FMEA": "2bcad32227122268d26f5c703fb3e4fdc245560a",
            "M4-FND-METRICS-OPS": "7d0f5a38876d74eca368499e0a007f27bfbf0204",
            "M4-S11-RUNBOOKS": "2d303ffa5249fbdeee8dd3b8b7195d9cf63e0a10",
            "M4-FND-ONCALL-GOVERNANCE": "a4a3b15dce5510591baedbd627749ccd27a8b91f",
            "M4-FND-SYNTHETIC-MONITOR": "4f2eb2a6c04d8cdcefdb7530279c7088cad7f765",
            "M4-S10-SOS": "58768e970e576bf545c1a73bbf388f5a0881bbac",
            "M4-S13-BEHAVIORAL-MODELS": "bf7686777fd503fc64bcbf8705b2266db401ed31",
            "M4-S14-OPS-DOCS": "bf6d6f9a0a78697398695950b280a0bf72d685a5",
            "M4-FND-SLO-BUDGET": "37d75fe91da9e0a363db7bd764a9539438a8f4ea",
            "M4-S10-URGENT-NOTIFY-POLICY": "8efbb2e37847bac5e1774acc7aee0831efe07dbd",
        }
        for task_id, pr_number in expected_completed_prs.items():
            self.assertEqual(pr_number, verified_tasks[task_id]["completed_by_pr"])
            self.assertEqual(
                expected_completed_shas[task_id],
                verified_tasks[task_id]["completed_by_sha"],
            )

        expected_plan_waiting = set()
        expected_waiting_dependency = {
            "M4-S13-COMMUNITY",
            "M4-S13-EMC",
            "M4-S13-ESP32-BME680",
            "M4-S13-POWER-BUDGET",
            "M4-S13-REAL-COMPARISON",
            "M4-UX-USABILITY-RUN",
        }
        expected_blocked = {"M4-FND-FEATURE-FLAGS"}
        completed_tasks = {
            "M4-FND-DEVICE-LIFECYCLE": 1545,
            "M4-S4-CI-MATRIX": 1548,
            "M4-FND-MAINTAINABILITY": 1344,
            "M4-S10-WORKER-APP": 1251,
            "M4-S10-BLE-PAIRING": 1428,
            "M4-S7-SIM-GATEWAY-CLIENT": 946,
            "M4-S7-FULL-E2E": 1481,
            "M4-S4-BSP-RP2040": 1362,
            "M4-S4-BSP-STM32H753": 1364,
            "M4-S4-BSP-ESP32S3": 1411,
            "M4-CI-ESPUP-TOKEN": 1403,
            "M4-S13-KICAD-CI": 1409,
            "M4-HW-THREAT-MODEL": 709,
            "M4-BLE-TRANSPORT": 698,
            "M4-IRDA-TRANSPORT": 703,
            "M4-DEVICE-PROVISIONING": 700,
            "M4-PPG-QUALITY": 702,
            "M4-HR-ESTIMATOR": 715,
            "M4-SPO2-ESTIMATOR": 716,
            "M4-IMU-FALL-CANDIDATE": 714,
            "M4-SIM-PPG-PHYSIOLOGY": 1123,
            "M4-SIM-IMU-MOTION-FALL": 1124,
            "M4-S1-GNSS-SIM": 1161,
            "M4-S8-LATENCY-OBS": 1122,
        "M4-S8-SERVER-OPT": 1392,
            "M4-SENSOR-FUSION": 717,
            "M4-PROFILE-BUDGETS": 718,
            "M4-S1-SHIFT-PROFILES": 1308,
            "M4-S2-FAILOVER": 1314,
            "M4-S4-BSP-FOUNDATION": 1315,
            "M4-S7-CENTRAL-OUTBOX": 1271,
            "M4-S7-CENTRAL-OUTBOX-WIRING": 1303,
            "M4-S12-GNSS-M10": 1307,
            "M4-FND-API-EVOLUTION": 1258,
            "M4-S3-DUAL-LAYER-FALL": 1267,
            "M4-S7-EVENT-ENGINE": 1270,
            "M4-S11-GLIBC-RETIRE": 1262,
            "M4-S3-FALL-PROTOCOL": 1325,
            "M4-S6-PROFILE-CATALOG": 1281,
            "M4-S6-WIZARD-SIM-ACTIVATION": 1351,
            "M4-S7-RESPONDER-OFFLINE-E2E": 1335,
            "M4-S2-WIZARD": 1354,
        "M4-FND-CLOCK-WATERMARK": 1356,
            "M4-S4-BOARD-DOCS": 1349,
        }
        plan_dependency = next(item for item in plan["tasks"] if item["id"] == "M4-PLAN-DEPENDENCY")
        self.assertEqual(plan_dependency["status"], "verified")
        self.assertEqual(plan_dependency["completed_by_pr"], 1322)
        self.assertEqual(plan_dependency["execution_readiness"], "COMPLETE")
        self.assertFalse(plan_dependency["agent_executable"])

        for task_id, pr_number in completed_tasks.items():
            task = next(item for item in plan["tasks"] if item["id"] == task_id)
            self.assertEqual(task["status"], "verified")
            self.assertEqual(task["completed_by_pr"], pr_number)
            self.assertEqual(task["execution_readiness"], "COMPLETE")

        simulation_wizard = next(item for item in plan["tasks"] if item["id"] == "M4-S6-WIZARD-SIM-ACTIVATION")
        for owner in ("M4-DEVICE-INVENTORY", "M4-LIVE-TELEMETRY-STREAMING", "M4-PULL-AND-RUN", "M4-S6-DRIVER-COUNT-DOCS", "M4-S4-BSP-FOUNDATION", "M4-S12-GNSS-M10"):
            self.assertIn(owner, simulation_wizard["depends_on"])
        self.assertIn("M4-LIVE-TELEMETRY-STREAMING", simulation_wizard["depends_on"])
        self.assertIn("M4-PULL-AND-RUN", simulation_wizard["depends_on"])
        responder = next(item for item in plan["tasks"] if item["id"] == "M4-S7-RESPONDER-OFFLINE-E2E")
        self.assertEqual(
            set(responder["paths"]),
            {
                "dashboard/responder/",
                "tests/test_responder_app.py",
                "tests/e2e/test_responder_pwa.py",
                "tests/e2e/test_responder_offline_workflow.py",
            },
        )
        self.assertIn("M4-S7-CENTRAL-OUTBOX-WIRING", responder["depends_on"])
        self.assertIn("M4-PLAN-RECONCILE-DEC23", responder["depends_on"])
        self.assertIn("M4-PLAN-DEPENDENCY", responder["depends_on"])
        self.assertEqual("COMPLETE", responder["execution_readiness"])
        self.assertFalse(responder["agent_executable"])
        self.assertEqual("verified", responder["status"])
        self.assertEqual(1335, responder["completed_by_pr"])

        api_evolution = next(item for item in plan["tasks"] if item["id"] == "M4-FND-API-EVOLUTION")
        self.assertNotIn("M4-S7-RESPONDER-OFFLINE-E2E", api_evolution["depends_on"])
        fall_protocol = next(item for item in plan["tasks"] if item["id"] == "M4-S3-FALL-PROTOCOL")
        self.assertTrue(fall_protocol["agent_executable"])
        self.assertEqual("COMPLETE", fall_protocol["execution_readiness"])
        self.assertNotIn("docs/plan/tasks/m4-post-1090-platform-quality.json", fall_protocol["paths"])
        dependency_reconciliation = next(
            item for item in plan["tasks"] if item["id"] == "M4-PLAN-DEPENDENCY"
        )
        self.assertEqual("verified", dependency_reconciliation["status"])
        self.assertEqual(1322, dependency_reconciliation["completed_by_pr"])
        self.assertFalse(dependency_reconciliation["agent_executable"])
        plan_reconciliation = next(item for item in plan["tasks"] if item["id"] == "M4-PLAN-RECONCILE-DEC23")
        self.assertEqual("verified", plan_reconciliation["status"])
        self.assertEqual(1328, plan_reconciliation["completed_by_pr"])
        self.assertEqual("COMPLETE", plan_reconciliation["execution_readiness"])
        self.assertFalse(plan_reconciliation["agent_executable"])
        driver_count = next(item for item in plan["tasks"] if item["id"] == "M4-S6-DRIVER-COUNT-DOCS")
        self.assertEqual("verified", driver_count["status"])
        self.assertEqual(1305, driver_count["completed_by_pr"])
        self.assertEqual("COMPLETE", driver_count["execution_readiness"])
        self.assertFalse(driver_count["agent_executable"])
        self.assertEqual(
            {"docs/hardware/container-support-matrix.md", "docs/hardware/supported-matrix.yaml", "tests/test_profile_catalog.py"},
            set(driver_count["paths"]),
        )
        driver_count_reconcile = next(item for item in plan["tasks"] if item["id"] == "M4-PLAN-DRIVER-COUNT-RECONCILE")
        self.assertEqual("verified", driver_count_reconcile["status"])
        self.assertEqual(1343, driver_count_reconcile["completed_by_pr"])
        self.assertEqual("COMPLETE", driver_count_reconcile["execution_readiness"])
        self.assertFalse(driver_count_reconcile["agent_executable"])
        responder_reconcile = next(item for item in plan["tasks"] if item["id"] == "M4-PLAN-RESP-READY")
        self.assertEqual("verified", responder_reconcile["status"])
        self.assertEqual(1343, responder_reconcile["completed_by_pr"])
        self.assertIn("M4-S12-GNSS-M10", responder_reconcile["depends_on"])
        self.assertIn("profiles/catalog.yaml", responder_reconcile["paths"])
        self.assertEqual("COMPLETE", responder_reconcile["execution_readiness"])
        self.assertFalse(responder_reconcile["agent_executable"])
        gateway_retirement = next(
            item for item in plan["tasks"] if item["id"] == "M4-GATEWAY-BRANCH-RETIREMENT"
        )
        self.assertEqual("verified", gateway_retirement["status"])
        self.assertEqual("COMPLETE", gateway_retirement["execution_readiness"])
        self.assertFalse(gateway_retirement["agent_executable"])
        self.assertFalse(gateway_retirement["mandatory_gate"])
        main_guard_baseline = next(
            item for item in plan["tasks"] if item["id"] == "M4-MAIN-GUARD-BASELINE-PROOF"
        )
        self.assertEqual("verified", main_guard_baseline["status"])
        self.assertEqual(1375, main_guard_baseline["completed_by_pr"])
        self.assertEqual("COMPLETE", main_guard_baseline["execution_readiness"])
        self.assertFalse(main_guard_baseline["agent_executable"])
        self.assertFalse(main_guard_baseline["human_gate"])
        self.assertFalse(main_guard_baseline["mandatory_gate"])
        self.assertIn("tools/resolve_main_guard_range.py", main_guard_baseline["paths"])

        ci_t1_resilience = next(
            item for item in plan["tasks"] if item["id"] == "M4-CI-T1-RESILIENCE"
        )
        self.assertEqual("verified", ci_t1_resilience["status"])
        self.assertEqual("COMPLETE", ci_t1_resilience["execution_readiness"])
        self.assertEqual(1383, ci_t1_resilience["completed_by_pr"])
        self.assertEqual(
            "062a1972959a636e461db2122ab61089bdeb1099",
            ci_t1_resilience["completed_by_sha"],
        )
        self.assertTrue(ci_t1_resilience["agent_executable"])
        self.assertFalse(ci_t1_resilience["human_gate"])
        self.assertFalse(ci_t1_resilience["mandatory_gate"])
        self.assertIn(".github/workflows/ci-pr.yml", ci_t1_resilience["paths"])
        self.assertIn(".github/workflows/ci-docs.yml", ci_t1_resilience["paths"])
        self.assertTrue(
            {
                "M4-MAIN-GUARD-BASELINE-PROOF",
                "M4-CI-T1-API-RATE-LIMIT",
            }.issubset(set(ci_t1_resilience["depends_on"]))
        )

        self.assertEqual(
            {task_id for task_id, task in remaining.items() if not task["agent_executable"] and task["mandatory_gate"]},
            expected_external,
        )
        self.assertEqual(
            {task_id for task_id, task in remaining.items() if task["agent_executable"]},
            expected_agent,
        )
        self.assertEqual(
            {
                task_id
                for task_id, task in remaining.items()
                if not task["agent_executable"]
                and not task["mandatory_gate"]
                and task["execution_readiness"] == "READY"
            },
            expected_plan_waiting,
        )
        self.assertEqual(
            {
                task_id
                for task_id, task in remaining.items()
                if not task["agent_executable"]
                and not task["mandatory_gate"]
                and task["execution_readiness"] == "WAITING_DEPENDENCY"
            },
            expected_waiting_dependency,
        )
        self.assertTrue(
            all(remaining[task_id]["depends_on"] for task_id in expected_waiting_dependency)
        )
        self.assertEqual(
            {
                task_id
                for task_id, task in remaining.items()
                if not task["agent_executable"]
                and not task["mandatory_gate"]
                and task["execution_readiness"] == "BLOCKED"
            },
            expected_blocked,
        )
        feature_flags = remaining["M4-FND-FEATURE-FLAGS"]
        self.assertEqual(feature_flags["issue"], 1019)
        self.assertEqual(feature_flags["status"], "implemented")
        self.assertTrue(feature_flags["external_prerequisites"])
        registration = next(item for item in plan["tasks"] if item["id"] == "M4-PRODUCT-PLAN-REGISTRATION")
        self.assertEqual(registration["status"], "verified")
        self.assertEqual(registration["execution_readiness"], "COMPLETE")
        self.assertFalse(registration["agent_executable"])
        self.assertEqual(remaining["M4-HIL"]["work_class"], "POST_COMPLETION_REAL_WORLD_ACCEPTANCE")
        self.assertEqual(remaining["M4-POWER-HIL"]["work_class"], "POST_COMPLETION_REAL_WORLD_ACCEPTANCE")
        self.assertEqual(remaining["M4-IRDA-SIR-HIL"]["execution_readiness"], "WAITING_DEPENDENCY")
        self.assertIn("only when", remaining["M4-IRDA-SIR-HIL"]["conditional_applicability"])
        self.assertEqual(remaining["M4-HIL"]["execution_readiness"], "BLOCKED")
        self.assertTrue(all(remaining[task_id]["mandatory_gate"] for task_id in expected_external))
        self.assertTrue(all(not remaining[task_id]["agent_executable"] for task_id in expected_external))
        self.assertTrue(all(remaining[task_id]["execution_readiness"] != "READY" for task_id in expected_external))
        self.assertEqual(
            {task_id for task_id in expected_agent if remaining[task_id]["mandatory_gate"]},
            {"M4-FND-STAGING-CD"},
        )
        self.assertTrue(all(remaining[task_id]["agent_executable"] for task_id in expected_agent))
        self.assertTrue(all(not remaining[task_id]["mandatory_gate"] for task_id in expected_plan_waiting))
        self.assertTrue(all(not remaining[task_id]["agent_executable"] for task_id in expected_plan_waiting))
        self.assertTrue(all(remaining[task_id]["execution_readiness"] == "READY" for task_id in expected_agent))
        self.assertTrue(all(task["responsible_actor"].strip() for task in remaining.values()))
        self.assertTrue(all(task["next_action"].strip() for task in remaining.values()))

        # Classification must not weaken the accepted milestone dependency order.
        self.assertEqual(
            remaining["M4-GATE"]["depends_on"],
            ["M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL"],
        )
        self.assertEqual(remaining["M5-ENTRY"]["depends_on"], ["M4-GATE"])
        self.assertEqual(remaining["M5-ETHICS"]["depends_on"], ["M5-ENTRY", "M5-DATA-FLOW-PREP", "M5-PRIVACY-MATRIX-PREP"])
        self.assertEqual(remaining["M5-PREREG"]["depends_on"], ["M5-ETHICS", "M5-PROTOCOL-DRAFT-PREP", "M5-PROTOCOL-INTEGRITY-PREP"])
        self.assertIn("M5-PREREG", remaining["M5-EXPERIMENT"]["depends_on"])
        self.assertEqual(
            remaining["M5-PREREG"]["acceptance"],
            [
                "test_protocol_required_sections",
                "test_protocol_decisions_trace_to_m4_profile_and_ethics_record",
                "test_protocol_integrity_manifest",
            ],
        )
        self.assertEqual(remaining["M5-PAPER"]["depends_on"], ["M5-EXPERIMENT"])
        self.assertEqual(remaining["M5-GATE"]["depends_on"], ["M5-PAPER"])


    def test_preparatory_work_is_ready_without_opening_m5_or_physical_gates(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        ready_ids = [
            "M5-DATA-FLOW-PREP", "M5-PRIVACY-MATRIX-PREP",
            "M5-PROTOCOL-DRAFT-PREP", "M5-PROTOCOL-INTEGRITY-PREP",
            "M4-PHYSICAL-EVIDENCE-TEMPLATES", "M4-PHYSICAL-COVERAGE-PREP",
            "M4-IRDA-APPLICABILITY-PREP",
        ]
        for task_id in ready_ids:
            with self.subTest(task=task_id):
                self.assertTrue(tasks[task_id]["agent_executable"])
                self.assertEqual(tasks[task_id]["execution_readiness"], "READY")
                self.assertFalse(tasks[task_id]["mandatory_gate"])
        self.assertNotIn("M5-ENTRY", tasks["M5-DATA-FLOW-PREP"]["depends_on"])
        self.assertNotIn("M5-ENTRY", tasks["M5-PROTOCOL-DRAFT-PREP"]["depends_on"])
        for task_id in ("M5-DATA-FLOW-PREP", "M5-PRIVACY-MATRIX-PREP", "M5-PROTOCOL-DRAFT-PREP", "M5-PROTOCOL-INTEGRITY-PREP"):
            self.assertEqual(tasks[task_id]["milestone"], "M4")
        self.assertIn("M5-DATA-FLOW-PREP", tasks["M5-ETHICS"]["depends_on"])
        self.assertIn("M5-PROTOCOL-INTEGRITY-PREP", tasks["M5-PREREG"]["depends_on"])
        self.assertEqual(tasks["M5-ENTRY"]["depends_on"], ["M4-GATE"])
        self.assertEqual(tasks["M4-GATE"]["depends_on"], ["M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL"])


    def test_all_m4_task_marker_issues_are_registered_exactly_once(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        expected = {
            910, 911, 912, 913, 914, 915, 916, 917, 918, 919,
            920, 921, 922, 923, 924, 925, 926, 927, 928, 929,
            930, 931, 932, 933, 934, 935, 936, 937, 938, 939,
            940, 941, 942, 943, 944, 945, 946, 947, 948, 949,
            950, 951, 952, 953, 954, 955, 956, 957, 958, 959,
            960, 961, 962, 963, 964, 965, 966, 967, 968, 969,
            970, 971, 972, 973, 974, 975, 976, 977, 978, 979,
            980, 981, 982, 983, 984, 985, 986, 987, 988, 989,
            990, 991, 992, 993, 994, 995, 996, 997, 998, 999,
            1000, 1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009,
            1010, 1011, 1012, 1013, 1014, 1015, 1016, 1017, 1018, 1019,
            1020, 1021, 1022, 1023, 1024, 1025, 1026, 1027, 1028, 1029,
            1030, 1031, 1032, 1033, 1034, 1035, 1036, 1037, 1039, 1040,
            1041, 1042, 1043, 1044, 1045, 1046, 1047, 1048, 1055, 1067, 1099, 1263,
            1167, 1195, 1197, 1198, 1199, 1200, 1274, 1275, 1277, 1296, 1301, 1352, 1447, 1510,
        }
        mapped = [task.get("issue") for task in plan["tasks"]]
        for issue_number in expected:
            with self.subTest(issue=issue_number):
                self.assertEqual(mapped.count(issue_number), 1)
        self.assertEqual(len(plan["tasks"]), 314)

    def test_dependabot_authorized_merge_task_is_registered_with_fail_closed_scope(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        matches = [task for task in plan["tasks"] if task.get("issue") == 1510]
        self.assertEqual(len(matches), 1)
        task = matches[0]
        self.assertEqual(task["id"], "M4-CI-DEPENDABOT-AUTO-MERGE")
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["completed_by_pr"], 1516)
        self.assertEqual(task["execution_readiness"], "READY")
        self.assertTrue({"M0-MERGE", "M0-PLAN", "M1-APPROVAL", "M4-GATEWAY-BRANCH-RETIREMENT"} <= set(task["depends_on"]))
        self.assertIn("tools/merge.sh", task["paths"])
        self.assertIn("docs/spec/AGENT-READINESS.md", task["paths"])
        self.assertIn("tests/test_task_graph.py", task["paths"])
        self.assertFalse(task["human_gate"])
        self.assertFalse(task["mandatory_gate"])

    def test_task_issue_ids_and_stable_task_ids_are_unique(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        task_ids = [task["id"] for task in plan["tasks"]]
        issue_ids = [task["issue"] for task in plan["tasks"] if task.get("issue") is not None]
        self.assertEqual(len(task_ids), len(set(task_ids)))
        self.assertEqual(len(issue_ids), len(set(issue_ids)))

    def test_all_declared_dependencies_resolve_to_registered_tasks(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        task_ids = {task["id"] for task in plan["tasks"]}
        for task in plan["tasks"]:
            with self.subTest(task=task["id"]):
                self.assertTrue(set(task["depends_on"]).issubset(task_ids))
        validate_plan(plan, require_issue_mapping=True)

    def test_stage14_diataxis_and_quickstart_tasks_are_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertEqual(tasks["M4-S14-DIATAXIS"]["issue"], 1000)
        self.assertEqual(tasks["M4-S14-README-QUICKSTART"]["issue"], 1007)
        self.assertEqual(
            tasks["M4-S14-README-QUICKSTART"]["depends_on"],
            [
                "M4-ENTRY",
                "M4-S14-DIATAXIS",
                "M4-S14-COMPOSE-PROFILES",
                "M4-S9-SETUP-WIZARD",
                "M4-S7-FULL-E2E",
            ],
        )


    def test_post_1090_firmware_fragment_is_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        self.assertEqual({issue for issue in tasks if 922 <= issue <= 936}, set(range(922, 937)))

    def test_post_1090_ux_worker_fragment_is_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        expected = {938, 939, 940, 941, 942, 952, 953, 954, 955, 957, 958, 959, 960, 961, 962, 963, 964, 965, 966, 967, 968, 969, 970, 971}
        self.assertEqual({issue for issue in tasks if issue in expected}, expected)

    def test_post_1090_hardware_sim_fragment_is_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        self.assertEqual({issue for issue in tasks if 982 <= issue <= 999}, set(range(982, 1000)))

    def test_post_1090_platform_quality_fragment_is_registered(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        expected = {979, 1008, 1010, 1011, 1012, 1014, 1015, 1016, 1017, 1019, 1020, 1021, 1022, 1023, 1026, 1027, 1028, 1029, 1030, 1031, 1032, 1033, 1036, 1037, 1043, 1055, 913}
        self.assertEqual({issue for issue in tasks if issue in expected}, expected)

    def test_post_1090_closed_task_status_and_pr_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        for issue_number in (913, 961, 962, 963, 1055):
            with self.subTest(issue=issue_number):
                self.assertEqual(tasks[issue_number]["status"], "verified")
                self.assertEqual(tasks[issue_number]["execution_readiness"], "COMPLETE")
                self.assertNotIn("completed_by_pr", tasks[issue_number])
        expected = {926: 1357, 937: 937, 976: 1177, 1183: 1194, 1195: 1208, 1197: 1201, 1198: 1202, 1199: 1203, 1200: 1204, 969: 1603, 980: 1583, 993: 1562, 996: 1574, 1001: 1595, 1013: 1537, 1014: 1597, 1022: 1605, 1034: 1592, 1041: 1598, 1043: 1604, 983: 1612}
        for issue_number, pr_number in expected.items():
            with self.subTest(issue=issue_number):
                self.assertEqual(tasks[issue_number]["status"], "verified")
                self.assertEqual(tasks[issue_number]["completed_by_pr"], pr_number)

    def test_post_1090_human_and_physical_acceptance_boundaries(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["issue"]: task for task in load_plan(plan_path)["tasks"] if task.get("issue") is not None}
        usability = tasks[1037]
        self.assertTrue(usability["human_gate"])
        self.assertTrue(usability["evidence_required"])
        self.assertFalse(usability["agent_executable"])
        self.assertEqual(usability["execution_readiness"], "WAITING_DEPENDENCY")
        self.assertFalse(usability["mandatory_gate"])
        sample = tasks[999]
        self.assertFalse(sample["human_gate"])
        self.assertFalse(sample["agent_executable"])
        self.assertEqual(sample["execution_readiness"], "WAITING_DEPENDENCY")
        self.assertFalse(sample["mandatory_gate"])
        protocol = tasks[1008]
        self.assertTrue(protocol["research"])
        self.assertFalse(protocol["human_gate"])

    def test_post_1090_parent_reconciliation_task_is_verified_and_dependency_closed(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        parent = tasks[1195]
        self.assertEqual(parent["status"], "verified")
        self.assertTrue(parent["agent_executable"])
        self.assertEqual(parent["execution_readiness"], "COMPLETE")
        self.assertEqual(parent["completed_by_pr"], 1208)
        self.assertIn("No further software action remains", parent["next_action"])
        self.assertEqual(
            set(parent["depends_on"]),
            {
                "M4-PLAN-RECONCILE",
                "M4-PLAN-M4-FIRMWARE-REGISTRATION",
                "M4-PLAN-UX-WORKER-REG",
                "M4-PLAN-HW-SIM-REG",
                "M4-PLAN-M4-PLATFORM-REGISTRATION",
            },
        )
        self.assertTrue(set(parent["depends_on"]).issubset({task["id"] for task in plan["tasks"]}))

    def test_task_graph_is_acyclic(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        validate_plan(plan, require_issue_mapping=True)

    def test_verified_task_statuses_are_not_regressed(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        for issue_number in (890, 910, 911, 913, 917, 918, 937, 943, 950, 961, 962, 963, 974, 975, 976, 1011, 1039, 1055, 1099, 1167, 1183, 1195, 1197, 1198, 1199, 1200, 969, 980, 993, 996, 1001, 1013, 1014, 1022, 1034, 1041, 1043, 983):
            with self.subTest(issue=issue_number):
                self.assertEqual(tasks[issue_number]["status"], "verified")

    def test_plan_completion_provenance_remains_consistent(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        expected = {890: 1115, 910: 1134, 911: 1132, 950: 1481, 912: 1151, 917: 1193, 918: 1213, 937: 937, 943: 1211, 974: 1066, 975: 1102, 976: 1177, 1011: 1430, 1039: 1157, 1099: 1216, 1167: 1170, 1183: 1194, 1195: 1208, 1197: 1201, 1198: 1202, 1199: 1203, 1200: 1204, 969: 1603, 980: 1583, 993: 1562, 996: 1574, 1001: 1595, 1013: 1537, 1014: 1597, 1022: 1605, 1034: 1592, 1041: 1598, 1043: 1604, 983: 1612}
        for issue_number, pr_number in expected.items():
            with self.subTest(issue=issue_number):
                self.assertEqual(tasks[issue_number]["status"], "verified")
                self.assertEqual(tasks[issue_number]["completed_by_pr"], pr_number)

    def test_simulated_worker_e2e_task_records_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 950)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertFalse(task["agent_executable"])
        self.assertEqual(task["completed_by_pr"], 1481)
        self.assertEqual(
            task["completed_by_sha"],
            "c06ef35346a6409d499608939b4e4e1f8e4c5ce9",
        )
        self.assertIn(
            "test_full_flow_runs_with_local_service_composition_and_no_hardware_or_external_services",
            task["acceptance"],
        )
        self.assertIn("ci-responder-e2e #52227239016", task["next_action"])
        self.assertIn("T1 #52227239017", task["next_action"])

    def test_requirement_traceability_task_records_verified_completion_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        task = tasks[912]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1151)
        self.assertIn("test_every_requirement_maps_to_component_issue_and_verification", task["acceptance"])

    def test_domain_architecture_task_records_verified_completion_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        task = tasks[911]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1132)
        self.assertIn("test_c4_service_graph_has_no_cycles", task["acceptance"])

    def test_mock_adapter_task_records_verified_completion_provenance(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        task = tasks[943]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1211)
        self.assertIn("test_resolved_profile_contains_exact_versioned_adapter_bindings", task["acceptance"])

    def test_coverage_map_task_records_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 910)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1134)
        self.assertIn("test_helmet_doc_coverage_map_has_all_12_top_level_sections_and_their_actionable_content", task["acceptance"])

    def test_transport_selector_task_records_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 918)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1213)
        self.assertIn("test_selector_policy_priorities_are_configurable_and_versioned", task["acceptance"])

    def test_recently_merged_m4_tasks_record_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        expected_prs = {915: 1238, 921: 1219, 923: 1364, 924: 1411, 925: 1362, 946: 946, 965: 1251, 981: 1221, 1023: 1344, 1099: 1216, 1393: 1403, 1405: 1409, 969: 1603, 980: 1583, 993: 1562, 996: 1574, 1001: 1595, 1013: 1537, 1014: 1597, 1022: 1605, 1034: 1592, 1041: 1598, 1043: 1604, 983: 1612}
        for issue_number, pr_number in expected_prs.items():
            with self.subTest(issue=issue_number):
                task = tasks[issue_number]
                self.assertEqual(task["status"], "verified")
                self.assertEqual(task["execution_readiness"], "COMPLETE")
                self.assertEqual(task["completed_by_pr"], pr_number)
        self.assertIn("settlement", tasks[1099]["next_action"].lower())
        self.assertTrue(any("terminal" in item.lower() for item in tasks[1099]["acceptance"]))

    def test_issue_1475_m4_completion_reconciliation_preserves_provenance_and_external_boundaries(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        expected = {
            1000: (1366, "783a1b576377d0b34e4d8af6bd35c99e235cd086"),
            972: (1417, "d01c33b90bd7c2d3d3a5834080624f13daf603a3"),
            1002: (1257, "81f8b354555863c4a142b38e1b621867dad106af"),
            1419: (1422, "8188a64192bf740d46f88f147d5a6f5baa28758"),
            931: (1369, "3ffbce0a4c035193f55d255402c09515e3d33196"),
            930: (1370, "743d6c9539b32375d27ae7acd11833f06de6f404"),
            929: (1371, "b05a8288165290aea338b15464ca29f4901af95c"),
            928: (1372, "487d3df3234e37f705ac9cfbfdf9dd6f5c07009b"),
            952: (1459, "14228e4b8b23e4162e1fa60ef282786098010397"),
            954: (1451, "02559504afafb954c1ad612da4ede16f39119249"),
            991: (1414, "37da8f63c5912f931844bcc7e1beb4c51bd77217"),
            990: (1416, "eb9ec2e0778e8ba30085f6c06263db1f915e87c6"),
            1010: (1435, "dc8844b8b72eb03f8625dea2bb961f5b492dce1e"),
            1012: (1269, "a642566e4c4d974ca472ef0600e565be79327c9f"),
            1015: (1436, "89d2dd849f0fbb551be0163a6fdcbadc57ace1b4"),
            1017: (1268, "bdc704a3d7c3aa12587212cea7a6376bf10c84fd"),
            1447: (1456, "b807b26eae7cd9c7ec507e1b503d7454c090fe00"),
        }
        for issue_number, (pr_number, merge_sha) in expected.items():
            with self.subTest(issue=issue_number):
                task = tasks[issue_number]
                self.assertEqual(task["status"], "verified")
                self.assertEqual(task["execution_readiness"], "COMPLETE")
                self.assertFalse(task["agent_executable"])
                self.assertEqual(task["completed_by_pr"], pr_number)
                self.assertEqual(task["completed_by_sha"], merge_sha)
                self.assertIn(merge_sha, task["next_action"])

        for issue_number in (928, 929, 930, 931, 990, 991):
            with self.subTest(physical_acceptance_issue=issue_number):
                action = tasks[issue_number]["next_action"].lower()
                self.assertTrue("physical" in action or "hardware" in action or "hil" in action)
        for issue_number in (990, 991):
            action = tasks[issue_number]["next_action"].lower()
            self.assertIn("unverified", action)
            self.assertIn("hil", action)

        feature_flags = tasks[1019]
        self.assertEqual(feature_flags["status"], "implemented")
        self.assertEqual(feature_flags["execution_readiness"], "BLOCKED")
        self.assertFalse(feature_flags["agent_executable"])
        self.assertNotIn("completed_by_pr", feature_flags)
        self.assertIn("no authenticated device rollout", feature_flags["next_action"].lower())

        self.assertEqual(len(validate_plan(plan, require_issue_mapping=True)), 314)

    def test_recently_merged_m4_task_completion_shas_are_exact(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        tasks = {task["issue"]: task for task in plan["tasks"] if task.get("issue") is not None}
        expected = {
            923: (1364, "8113555dc25b5fbcfe6165511cc960d773cb6ccc"),
            924: (1411, "650fe1cf5669c88a157c73ca5d422b11a4c14943"),
            1393: (1403, "1dd5841ade2c72a355f12a3faba28dcfcba47833"),
            925: (1362, "46d32ee54504c1606638a23b36eff453ef9e4c6f"),
            946: (946, "266a5e5a9d283486ce48a56ac52bc5dbd05e0bcf"),
            965: (1251, "60dbfd547fb8981b6c2945452974d2d87270ba57"),
            1023: (1344, "9aecf710b858d78d89981d3665b64a3a61883e37"),
            1011: (1430, "81bead94c1ff8786f2b2a652bc9b1c26f79f64c1"),
            1405: (1409, "ff66cd65496eec166d0b17cb8689776820eb9497"),
            969: (1603, "58768e970e576bf545c1a73bbf388f5a0881bbac"),
            980: (1583, "2d303ffa5249fbdeee8dd3b8b7195d9cf63e0a10"),
            993: (1562, "fea12800d406d125c8fef8b55eeb7d6e8bb8ffb3"),
            996: (1574, "bf7686777fd503fc64bcbf8705b2266db401ed31"),
            1001: (1595, "bf6d6f9a0a78697398695950b280a0bf72d685a5"),
            1013: (1537, "7d0f5a38876d74eca368499e0a007f27bfbf0204"),
            1014: (1597, "4f2eb2a6c04d8cdcefdb7530279c7088cad7f765"),
            1022: (1605, "2bcad32227122268d26f5c703fb3e4fdc245560a"),
            1034: (1592, "37d75fe91da9e0a363db7bd764a9539438a8f4ea"),
            1041: (1598, "a4a3b15dce5510591baedbd627749ccd27a8b91f"),
            1043: (1604, "8efbb2e37847bac5e1774acc7aee0831efe07dbd"),
            983: (1612, "d309055313718c633266cac894b43a8688649c99"),
        }
        for issue_number, (pr_number, merge_sha) in expected.items():
            with self.subTest(issue=issue_number):
                task = tasks[issue_number]
                self.assertEqual(task["status"], "verified")
                self.assertEqual(task["execution_readiness"], "COMPLETE")
                self.assertEqual(task["completed_by_pr"], pr_number)
                self.assertEqual(task["completed_by_sha"], merge_sha)
        self.assertIn("UNKNOWN/UNVERIFIED", tasks[993]["next_action"])
        self.assertIn("3f1797e0fce5ab4490ea61c171a6beacf720e0a8", tasks[983]["next_action"])
        self.assertIn("HIL remain UNVERIFIED", tasks[983]["next_action"])

    def test_adr_governance_task_records_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 1039)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1157)
        self.assertIn("test_all_active_adrs_use_the_canonical_schema", task["acceptance"])

    def test_worker_api_auth_task_records_verified_completion_provenance(self):
        plan = load_plan(Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml")
        task = next(item for item in plan["tasks"] if item["issue"] == 1167)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1170)
        self.assertIn("test_worker_principal_has_only_declared_worker_purposes", task["acceptance"])

    def test_no_duplicate_issue_is_created_for_an_existing_child(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        issue_numbers = [task["issue"] for task in plan["tasks"] if task.get("issue") is not None]
        self.assertEqual(len(issue_numbers), len(set(issue_numbers)))


    def test_task_graph_regression_file_is_a_shared_registry_path(self):
        plan = valid_plan()
        for shared_path in ("tests/test_task_graph.py", "tools/task_graph.py"):
            plan = valid_plan()
            plan["tasks"][1]["paths"] = [shared_path]
            plan["tasks"][2]["paths"] = [shared_path]
            plan["tasks"][2]["depends_on"] = []
            self.assertEqual(
                set(validate_plan(plan)),
                {"M0-ENTRY", "M0-PLAN", "M0-CI", "M0-CLOSEOUT"},
            )

    def test_kicad_ci_gate_unblocks_ready_designs_and_preserves_bme680_dependency(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        tasks = {task["id"]: task for task in load_plan(plan_path)["tasks"]}
        gate = tasks["M4-S13-KICAD-CI"]
        self.assertEqual(gate["issue"], 1405)
        self.assertEqual(gate["work_class"], "AUTOMATED_ACCEPTANCE")
        self.assertEqual(gate["status"], "verified")
        self.assertEqual(gate["completed_by_pr"], 1409)
        self.assertEqual(gate["completed_by_sha"], "ff66cd65496eec166d0b17cb8689776820eb9497")
        self.assertFalse(gate["human_gate"])
        for task_id, pr_number, merge_sha in (
            ("M4-S13-NRF-MAX86141", 1416, "eb9ec2e0778e8ba30085f6c06263db1f915e87c6"),
            ("M4-S13-STM32-ICM", 1414, "37da8f63c5912f931844bcc7e1beb4c51bd77217"),
        ):
            task = tasks[task_id]
            self.assertIn("M4-S13-KICAD-CI", task["depends_on"])
            self.assertEqual(task["status"], "verified")
            self.assertEqual(task["execution_readiness"], "COMPLETE")
            self.assertFalse(task["agent_executable"])
            self.assertEqual(task["completed_by_pr"], pr_number)
            self.assertEqual(task["completed_by_sha"], merge_sha)
        bsp = tasks["M4-S4-BSP-ESP32S3"]
        self.assertEqual(bsp["status"], "verified")
        self.assertEqual(bsp["completed_by_pr"], 1411)
        self.assertEqual(bsp["completed_by_sha"], "650fe1cf5669c88a157c73ca5d422b11a4c14943")
        esp32 = tasks["M4-S13-ESP32-BME680"]
        self.assertIn("M4-S13-KICAD-CI", esp32["depends_on"])
        self.assertIn("M4-S4-BSP-ESP32S3", esp32["depends_on"])
        self.assertIn("M4-S12-BME680", esp32["depends_on"])
        self.assertEqual(esp32["execution_readiness"], "WAITING_DEPENDENCY")
        self.assertFalse(esp32["agent_executable"])

    def test_plan_fragments_load_and_expand_the_canonical_graph(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        # Expand the canonical manifest and its bounded fragments before graph validation.
        plan = load_plan(plan_path)
        self.assertEqual(len(plan["tasks"]), 314)
        self.assertEqual(plan["task_fragments"], [
            "tasks/core-tasks-01.json",
            "tasks/core-tasks-02.json",
            "tasks/core-tasks-03.json",
            "tasks/m4-requirements.json",
            "tasks/m4-worker-api-auth.json",
            "tasks/m4-post-1090-index.json",
            "tasks/m4-post-1090-firmware.json",
            "tasks/m4-post-1090-ux-worker.json",
            "tasks/m4-post-1090-hardware-sim.json",
            "tasks/m4-post-1090-platform-quality.json",
            "tasks/m4-followups-dec23.json",
            "tasks/m4-plan-maintenance.json",
        ])
        self.assertEqual(len(validate_plan(plan, require_issue_mapping=True)), 314)

    def test_plan_fragment_paths_reject_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            plan_path = Path(directory) / "plan.yaml"
            plan_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "epics": [],
                    "tasks": [],
                    "task_fragments": ["../outside.json"],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(GraphError):
                load_plan(plan_path)



    def test_plan_fragment_loader_rejects_duplicate_references(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fragment_path = root / "tasks" / "empty.json"
            fragment_path.parent.mkdir()
            fragment_path.write_text(json.dumps({"tasks": []}), encoding="utf-8")
            plan_path = root / "plan.yaml"
            plan_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "epics": [],
                    "tasks": [],
                    "task_fragments": ["tasks/empty.json", "tasks/empty.json"],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(GraphError):
                load_plan(plan_path)



    def test_nrf52840_dongle_bsp_orders_shared_surface_owners_without_false_cycle(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        dongle = tasks["M4-S4-BSP-NRF-DONGLE"]
        board_docs = tasks["M4-S4-BOARD-DOCS"]
        bsp_matrix = tasks["M4-S4-CI-MATRIX"]

        self.assertEqual(dongle["issue"], 922)
        self.assertTrue({
            "M2-FIRMWARE", "M2-MCU", "M4-ENTRY", "M4-S4-BSP-FOUNDATION",
            "M4-FIRMWARE-MATRIX", "M4-S11-SUPPLY-CHAIN",
            "M4-COMPATIBILITY-MATRIX", "M4-ENV-BME280",
            "M4-S6-PROFILE-CATALOG", "M4-S6-WIZARD-SIM-ACTIVATION",
            "M4-S12-GNSS-M10", "M4-S4-BOARD-DOCS",
        }.issubset(set(dongle["depends_on"])))
        self.assertTrue({
            "crates/helmet-bsp-nrf52840-dongle/",
            "tests/test_bsp_nrf52840_dongle.py",
            "firmware/platforms/nrf52840_dongle/",
            "tools/firmware_matrix.py",
            ".github/workflows/firmware-matrix.yml",
            "tests/test_firmware_matrix.py",
            "docs/hardware/supported-matrix.yaml",
            "docs/hardware/supported-matrix.md",
            "docs/firmware/board-catalog.md",
            "profiles/catalog.yaml",
            "tests/test_container_contract.py",
        }.issubset(set(dongle["paths"])))
        # The board guide is based on the already-existing firmware matrix
        # (#621), not the later BSP matrix (#935), which consumes this BSP.
        self.assertNotIn("M4-S4-CI-MATRIX", board_docs["depends_on"])
        self.assertIn("M4-S4-BSP-NRF-DONGLE", bsp_matrix["depends_on"])
        validate_plan(plan, require_issue_mapping=True)

    def test_ble_wifi_sim_task_records_verified_synthetic_provider_delivery(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        task = tasks["M4-S5-BLE-WIFI-SIM"]
        self.assertEqual(939, task["issue"])
        self.assertEqual("verified", task["status"])
        self.assertEqual("COMPLETE", task["execution_readiness"])
        self.assertEqual(1398, task["completed_by_pr"])
        self.assertEqual("ae5b385df40d06f5b9c95942800bf3a59ff5d8b4", task["completed_by_sha"])
        self.assertIn("crates/helmet-location/src/beacon.rs", task["paths"])
        self.assertIn("crates/helmet-location/src/wifi.rs", task["paths"])
        self.assertIn("test_ble_beacon_rssi_model_is_seeded_and_parameterized", task["acceptance"])
        self.assertIn("test_wifi_fingerprint_model_is_seeded_and_parameterized", task["acceptance"])
        self.assertIn("test_sparse_or_conflicting_beacons_return_low_confidence_or_unavailable", task["acceptance"])
        self.assertIn("test_accuracy_estimate_is_calibrated_against_synthetic_ground_truth", task["acceptance"])


    def test_espup_token_task_is_a_verified_dependency_of_esp32s3_bsp(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = load_plan(plan_path)
        tasks = {item["id"]: item for item in plan["tasks"]}
        token_task = tasks["M4-CI-ESPUP-TOKEN"]
        esp32_task = tasks["M4-S4-BSP-ESP32S3"]
        self.assertEqual(1393, token_task["issue"])
        self.assertEqual("verified", token_task["status"])
        self.assertEqual("COMPLETE", token_task["execution_readiness"])
        self.assertEqual(1403, token_task["completed_by_pr"])
        self.assertEqual("1dd5841ade2c72a355f12a3faba28dcfcba47833", token_task["completed_by_sha"])
        self.assertIn(".github/workflows/ci-pr.yml", token_task["paths"])
        self.assertIn("M4-CI-T1-RESILIENCE", token_task["depends_on"])
        self.assertIn("M4-CI-ESPUP-TOKEN", esp32_task["depends_on"])
        self.assertEqual("verified", esp32_task["status"])
        self.assertEqual("COMPLETE", esp32_task["execution_readiness"])
        self.assertEqual(1411, esp32_task["completed_by_pr"])
        self.assertEqual("650fe1cf5669c88a157c73ca5d422b11a4c14943", esp32_task["completed_by_sha"])

if __name__ == "__main__":
    unittest.main()
