import json
import unittest
from pathlib import Path

from tools.task_graph import validate_plan


class ProductWorkPackagePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.plan = json.loads((root / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))
        cls.tasks = {task["id"]: task for task in cls.plan["tasks"]}

    def ancestors(self, task_id):
        pending = list(self.tasks[task_id]["depends_on"])
        found = set()
        while pending:
            dependency = pending.pop()
            if dependency in found:
                continue
            found.add(dependency)
            pending.extend(self.tasks[dependency]["depends_on"])
        return found

    def test_product_work_packages_are_registered_once(self):
        self.assertEqual(len(self.plan["tasks"]), 141)
        expected = {
            802: "M4-SENSOR-TELEMETRY-INGEST",
            803: "M4-CENTRAL-SERVICE",
            804: "M4-LIVE-TELEMETRY-STREAMING",
            805: "M4-INCIDENT-ROUTING",
            806: "M4-RESPONDER-APPLICATION",
            807: "M4-PRODUCT-PLAN-REGISTRATION",
            769: "M4-PULL-AND-RUN",
        }
        mapped = {task.get("issue"): task["id"] for task in self.plan["tasks"]}
        for issue, task_id in expected.items():
            with self.subTest(issue=issue):
                self.assertEqual(mapped.get(issue), task_id)
        self.assertEqual(len([task for task in self.plan["tasks"] if task.get("issue") in expected]), len(expected))

    def test_completed_central_service_status_matches_merged_acceptance(self):
        task = self.tasks["M4-CENTRAL-SERVICE"]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 828)

    def test_product_plan_reconciles_live_stream_and_incident_completion(self):
        registration = self.tasks["M4-PRODUCT-PLAN-REGISTRATION"]
        self.assertEqual(
            (registration["status"], registration["execution_readiness"], registration["completed_by_pr"]),
            ("verified", "COMPLETE", 824),
        )
        stream = self.tasks["M4-LIVE-TELEMETRY-STREAMING"]
        incidents = self.tasks["M4-INCIDENT-ROUTING"]
        responder = self.tasks["M4-RESPONDER-APPLICATION"]
        product = self.tasks["M4-PULL-AND-RUN"]
        self.assertEqual(
            (stream["status"], stream["execution_readiness"], stream["completed_by_pr"]),
            ("verified", "COMPLETE", 850),
        )
        self.assertEqual(
            (incidents["status"], incidents["execution_readiness"], incidents["completed_by_pr"]),
            ("verified", "COMPLETE", 852),
        )
        self.assertIn("tests/e2e/test_responder_pwa.py", incidents["paths"])
        for name in (
            "test_responder_roster_is_scoped_to_the_assigned_incident_site",
            "test_responder_handoff_atomically_reassigns_and_binds_notification_and_audit",
            "test_handoff_rejects_self_and_unprovisioned_recipients",
            "test_audit_and_notification_schema_migrates_existing_rows",
        ):
            self.assertIn(name, incidents["acceptance"])
        self.assertEqual(
            (responder["status"], responder["execution_readiness"], responder["completed_by_pr"]),
            ("verified", "COMPLETE", 853),
        )
        self.assertIn("merged PR #853", responder["next_action"])
        self.assertIn("tests/e2e/test_responder_pwa.py", responder["paths"])
        self.assertIn("test_team_activity_history_is_accessible_and_handoff_scope_is_explicit", responder["acceptance"])
        self.assertIn("test_handoff_requires_authorized_roster_and_persists_recipient_for_retry", responder["acceptance"])
        self.assertEqual(
            (product["status"], product["execution_readiness"], product["completed_by_pr"]),
            ("verified", "COMPLETE", 856),
        )
        self.assertIn("v0.1.3", product["next_action"])
        self.assertIn("b633b80a9c184594863cb5450e4aedf00e81fafb", product["next_action"])
        self.assertIn("sha256:51f305c352c2767c4f90542d769f00248c7da5d6ceba69117eb506b8badb1af1", product["next_action"])
        self.assertIn("release-manifest.json", product["next_action"])
        self.assertIn("release-manifest.sha256", product["next_action"])
        self.assertIn("50478018528", product["next_action"])
        self.assertIn("offline pull-and-run", product["next_action"])

    def test_product_work_package_dependencies_are_acyclic(self):
        validate_plan(self.plan, require_issue_mapping=True)
        self.assertIn("M4-ENV-BME280", self.tasks["M4-PRODUCT-PLAN-REGISTRATION"]["depends_on"])
        self.assertIn("M4-SENSOR-TELEMETRY-INGEST", self.tasks["M4-CENTRAL-SERVICE"]["depends_on"])
        self.assertIn("M4-CENTRAL-SERVICE", self.tasks["M4-LIVE-TELEMETRY-STREAMING"]["depends_on"])
        self.assertIn("M4-CENTRAL-SERVICE", self.tasks["M4-INCIDENT-ROUTING"]["depends_on"])
        self.assertIn("M4-LIVE-TELEMETRY-STREAMING", self.tasks["M4-INCIDENT-ROUTING"]["depends_on"])
        self.assertTrue({
            "M4-CENTRAL-SERVICE",
            "M4-LIVE-TELEMETRY-STREAMING",
            "M4-INCIDENT-ROUTING",
        }.issubset(set(self.tasks["M4-RESPONDER-APPLICATION"]["depends_on"])))

    def test_product_plan_registration_status_matches_merged_issue(self):
        task = self.tasks["M4-PRODUCT-PLAN-REGISTRATION"]
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertFalse(task["agent_executable"])
        self.assertEqual(task["completed_by_pr"], 824)

    def test_product_work_packages_preserve_milestone_boundaries(self):
        forbidden = {"M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL", "M4-GATE", "M5-ENTRY", "M5-ETHICS", "M5-PREREG", "M5-EXPERIMENT", "M5-PAPER", "M5-GATE"}
        product_ids = (
            "M4-SENSOR-TELEMETRY-INGEST",
            "M4-CENTRAL-SERVICE",
            "M4-LIVE-TELEMETRY-STREAMING",
            "M4-INCIDENT-ROUTING",
            "M4-RESPONDER-APPLICATION",
            "M4-PULL-AND-RUN",
        )
        for task_id in product_ids:
            with self.subTest(task=task_id):
                self.assertEqual(self.tasks[task_id]["milestone"], "M4")
                self.assertTrue(forbidden.isdisjoint(self.ancestors(task_id)))

    def test_live_stream_paths_are_registered(self):
        task = self.tasks["M4-LIVE-TELEMETRY-STREAMING"]
        self.assertIn("central/streaming.py", task["paths"])
        self.assertIn("central/streaming_http.py", task["paths"])
        self.assertIn("central/app.py", task["paths"])
        self.assertIn("central/service.py", task["paths"])
        self.assertIn("dashboard/server.py", task["paths"])
        self.assertIn("dashboard/templates/telemetry_view.html", task["paths"])
        self.assertIn("dashboard/live_stream.js", task["paths"])
        self.assertIn("tests/test_central_streaming.py", task["paths"])
        self.assertIn("tests/test_dashboard_live_streaming.py", task["paths"])

    def test_incident_routing_paths_are_registered(self):
        task = self.tasks["M4-INCIDENT-ROUTING"]
        self.assertIn("central/incidents.py", task["paths"])
        self.assertIn("central/notification_outbox.py", task["paths"])
        self.assertIn("central/app.py", task["paths"])
        self.assertIn("central/server.py", task["paths"])
        self.assertIn("central/streaming_http.py", task["paths"])
        self.assertIn("tests/test_central_streaming.py", task["paths"])
        self.assertIn("tests/test_central_incidents.py", task["paths"])
        self.assertIn("tests/e2e/test_responder_pwa.py", task["paths"])

    def test_responder_pwa_serving_path_is_registered(self):
        task = self.tasks["M4-RESPONDER-APPLICATION"]
        self.assertIn("dashboard/responder/", task["paths"])
        self.assertIn("dashboard/server.py", task["paths"])
        self.assertIn("tests/test_responder_app.py", task["paths"])
        self.assertIn("tests/e2e/test_responder_pwa.py", task["paths"])
        self.assertIn("test_team_activity_history_is_accessible_and_handoff_scope_is_explicit", task["acceptance"])
        self.assertIn("test_handoff_requires_authorized_roster_and_persists_recipient_for_retry", task["acceptance"])

    def test_pull_and_run_task_depends_on_product_components(self):
        task = self.tasks["M4-PULL-AND-RUN"]
        self.assertEqual(task["issue"], 769)
        self.assertEqual(task["milestone"], "M4")
        self.assertTrue({
            "M4-CENTRAL-SERVICE",
            "M4-LIVE-TELEMETRY-STREAMING",
            "M4-INCIDENT-ROUTING",
            "M4-RESPONDER-APPLICATION",
            "M4-ENV-BME280",
        }.issubset(set(task["depends_on"])))
        self.assertIn("docs/deployment/pull-and-run.md", task["paths"])
        self.assertIn("tests/test_pull_and_run_product.py", task["paths"])
        self.assertIn("container/entrypoint.sh", task["paths"])
        self.assertIn("container/demo_uplink.py", task["paths"])
        self.assertIn("container/volume.py", task["paths"])
        stream_task = self.tasks["M4-LIVE-TELEMETRY-STREAMING"]
        self.assertIn("central/store.py", stream_task["paths"])
        self.assertIn("tests/test_central_service.py", stream_task["paths"])
        self.assertNotIn("central/store.py", task["paths"])
        self.assertNotIn("tests/test_central_service.py", task["paths"])
        self.assertIn("tests/test_container_volume.py", task["paths"])

    def test_shared_implementation_paths_are_ordered_by_transitive_dependencies(self):
        product_ids = (
            "M4-CENTRAL-SERVICE",
            "M4-LIVE-TELEMETRY-STREAMING",
            "M4-INCIDENT-ROUTING",
            "M4-RESPONDER-APPLICATION",
            "M4-PULL-AND-RUN",
        )
        for index, left_id in enumerate(product_ids):
            left_paths = set(self.tasks[left_id]["paths"])
            for right_id in product_ids[index + 1:]:
                shared = left_paths.intersection(self.tasks[right_id]["paths"])
                if not shared:
                    continue
                with self.subTest(left=left_id, right=right_id, shared=sorted(shared)):
                    self.assertTrue(
                        left_id in self.ancestors(right_id) or right_id in self.ancestors(left_id),
                        "shared paths lack a dependency ordering: " + ", ".join(sorted(shared)),
                    )


if __name__ == "__main__":
    unittest.main()
