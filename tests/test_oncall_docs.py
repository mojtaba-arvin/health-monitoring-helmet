from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from central.incidents import IncidentPrincipal
from central.notification_outbox import FakeNotificationAdapter

try:
    from e2e.support.simulated_helmet import (
        OPERATOR_TOKEN,
        RESPONDER_ID,
        RESPONDER_TOKEN,
        SITE_ID,
        TENANT_ID,
        SimulatedHelmetScenario,
    )
except ModuleNotFoundError as error:
    if error.name not in {"e2e", "e2e.support"}:
        raise
    from support.simulated_helmet import (
        OPERATOR_TOKEN,
        RESPONDER_ID,
        RESPONDER_TOKEN,
        SITE_ID,
        TENANT_ID,
        SimulatedHelmetScenario,
    )


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/operations/on-call"
SCHEMA_PATH = ROOT / "schemas/operations/handoff.schema.json"
ROLES = (
    "incident_commander",
    "gateway_service_owner",
    "central_service_owner",
    "telemetry_operations_responder",
    "data_storage_owner",
    "platform_pki_owner",
    "operations_coordinator",
)
SERVICE_RUNBOOKS = {
    "Gateway": ("gateway_service_owner", "gateway-central-partition.md"),
    "Central": ("central_service_owner", "database-failure.md"),
    "Telemetry ingest": ("telemetry_operations_responder", "mqtt-broker.md"),
    "Alerting": ("incident_commander", "notification-failure.md"),
    "Storage": ("data_storage_owner", "disk-saturation.md"),
    "Deployment / PKI": ("platform_pki_owner", "certificate-loss.md"),
}


class OnCallDocumentationTests(unittest.TestCase):
    def test_each_critical_service_has_a_named_role_not_a_personal_contact(self) -> None:
        content = (DOCS / "README.md").read_text(encoding="utf-8")
        for service, (role, runbook) in SERVICE_RUNBOOKS.items():
            with self.subTest(service=service):
                self.assertIn(service, content)
                self.assertIn(f"`{role}`", content)
                self.assertIn(runbook, content)
        self.assertIn("responsibility labels, not personal contacts", content)
        self.assertNotRegex(content, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
        self.assertNotRegex(content, r"\+?\d[\d ()-]{8,}\d")

    def test_severity_and_escalation_paths_link_to_runbooks(self) -> None:
        content = (DOCS / "README.md").read_text(encoding="utf-8")
        for severity in ("SEV-1", "SEV-2", "SEV-3", "SEV-4"):
            with self.subTest(severity=severity):
                self.assertIn(severity, content)
        for filename in (
            "gateway-central-partition.md",
            "database-failure.md",
            "notification-failure.md",
            "certificate-loss.md",
            "disk-saturation.md",
            "mqtt-broker.md",
        ):
            with self.subTest(runbook=filename):
                self.assertTrue((ROOT / "docs/operations/runbooks" / filename).is_file())
                self.assertIn(filename, content)
        self.assertTrue((ROOT / "docs/alerts/incident-routing.md").is_file())
        self.assertIn("not an SLA", content)

    def test_shift_handoff_template_preserves_open_incidents_and_actions(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        handoff = json.loads((DOCS / "handoff-template.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(schema["properties"]))
        self.assertEqual(set(handoff), set(schema["properties"]))
        self.assertIs(schema["properties"]["external_paging_used"]["const"], False)
        self.assertIs(schema["properties"]["contact_data_included"]["const"], False)
        self.assertFalse(handoff["external_paging_used"])
        self.assertFalse(handoff["contact_data_included"])
        self.assertIn(handoff["from_role"], ROLES)
        self.assertIn(handoff["to_role"], ROLES)
        self.assertIn(
            handoff["incident_state"],
            {
                "open", "acknowledged", "assigned", "accepted",
                "escalated", "handoff", "resolved", "false_alarm",
            },
        )
        self.assertGreaterEqual(len(handoff["open_actions"]), 1)
        self.assertGreaterEqual(len(handoff["open_incidents"]), 1)
        for action in handoff["open_actions"]:
            with self.subTest(action=action["action_ref"]):
                self.assertEqual(
                    set(action), {"action_ref", "owner_role", "due_condition", "status"}
                )
                self.assertIn(action["owner_role"], ROLES)
                self.assertIn(action["status"], {"open", "in_progress", "blocked", "done"})
        for incident in handoff["open_incidents"]:
            with self.subTest(incident=incident["incident_ref"]):
                self.assertEqual(set(incident), {"incident_ref", "service", "severity", "state"})
                self.assertIn(
                    incident["service"],
                    {"gateway", "central", "ingest", "alerting", "storage", "deployment"},
                )
                self.assertIn(incident["severity"], {"SEV-1", "SEV-2", "SEV-3", "SEV-4"})
        self.assertIn("open_actions", schema["required"])
        self.assertIn("open_incidents", schema["required"])
        self.assertTrue(
            all(ref.startswith(("docs/", "tests/")) for ref in handoff["evidence_refs"])
        )

    def test_rotation_schedule_template_has_coverage_and_conflict_checks(self) -> None:
        rotation = json.loads((DOCS / "rotation-template.json").read_text(encoding="utf-8"))
        self.assertEqual(rotation["coverage_window_minutes"], 1440)
        self.assertEqual(rotation["timezone"], "UTC")
        self.assertEqual(rotation["staffing_status"], "unassigned")
        self.assertTrue(rotation["owner_attestation_required"])
        self.assertFalse(rotation["owner_attested"])
        self.assertFalse(rotation["external_paging_provider_configured"])
        self.assertEqual(rotation["handoff_window_minutes"], 15)
        self.assertTrue(
            {
                "continuous_coverage",
                "no_overlapping_role_assignments",
                "unique_slot_ids",
                "distinct_primary_secondary_roles",
            }.issubset(set(rotation["conflict_checks"]))
        )
        self.assertEqual(rotation["coverage_pattern"], "24x7_template_only")
        slots = sorted(rotation["slots"], key=lambda item: item["start_minute"])
        self.assertEqual(len(slots), 3)
        self.assertEqual(slots[0]["start_minute"], 0)
        self.assertEqual(slots[-1]["end_minute"], 1440)
        self.assertEqual(len({slot["slot_id"] for slot in slots}), len(slots))
        for previous, current in zip(slots, slots[1:]):
            with self.subTest(previous=previous["slot_id"], current=current["slot_id"]):
                self.assertEqual(previous["end_minute"], current["start_minute"])
        role_intervals: dict[str, list[tuple[int, int]]] = {}
        for slot in slots:
            with self.subTest(slot=slot["slot_id"]):
                self.assertGreater(slot["end_minute"], slot["start_minute"])
                self.assertNotEqual(slot["primary_role"], slot["secondary_role"])
                self.assertEqual(slot["assignment_status"], "unassigned")
                self.assertNotIn("assigned_to", slot)
                self.assertNotIn("email", slot)
                self.assertNotIn("phone", slot)
                for role in (slot["primary_role"], slot["secondary_role"]):
                    role_intervals.setdefault(role, []).append(
                        (slot["start_minute"], slot["end_minute"])
                    )
        for role, intervals in role_intervals.items():
            ordered = sorted(intervals)
            for previous, current in zip(ordered, ordered[1:]):
                with self.subTest(role=role):
                    self.assertLessEqual(previous[1], current[0])

    def test_docs_do_not_claim_staffed_on_call_without_owner_attestation(self) -> None:
        content = (DOCS / "README.md").read_text(encoding="utf-8").lower()
        rotation = json.loads((DOCS / "rotation-template.json").read_text(encoding="utf-8"))
        self.assertIn("not a staffed service", content)
        self.assertIn("owner attestation", content)
        self.assertIn("must not be represented as staffed coverage", content)
        self.assertFalse(rotation["owner_attested"])
        self.assertEqual(rotation["staffing_status"], "unassigned")
        forbidden_claims = (
            "staffed 24/7 on-call coverage is provided",
            "guaranteed emergency dispatch",
            "guaranteed responder availability",
        )
        for phrase in forbidden_claims:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, content)

    def test_local_drill_exercises_escalation_without_external_paging_provider(self) -> None:
        second_token = "simulated-responder-token-" + ("s" * 36)
        second_responder_id = "responder-simulated-e2e-next"
        with SimulatedHelmetScenario() as scenario:
            drill_clock = [1000.0]

            def drill_now() -> float:
                return drill_clock[0]

            scenario.incidents._clock = drill_now
            event = scenario.make_worker_signal(event_id="synthetic-oncall-drill-001")
            status, _headers, response = scenario.post_gateway_event(event)
            self.assertIn(status, {200, 201, 202})
            self.assertIsInstance(response, dict)
            self.assertEqual(scenario.deliver_once()["status"], "completed")
            initial = scenario.incident_for_event(event["event_id"])
            self.assertEqual(initial["state"], "open")
            incident_id = initial["id"]
            drill_clock[0] += scenario.incidents.acknowledgement_deadline_seconds + 1
            self.assertEqual(scenario.incidents.escalate_due(), 1)
            escalated = scenario.incident_for_event(event["event_id"])
            self.assertEqual(escalated["state"], "escalated")

            assigned = scenario.incidents.transition(
                OPERATOR_TOKEN,
                incident_id,
                action="assign",
                expected_version=escalated["version"],
                reason="Local drill assigns the provisioned primary responder.",
                assignee_id=RESPONDER_ID,
            )
            accepted = scenario.incidents.transition(
                RESPONDER_TOKEN,
                incident_id,
                action="accept",
                expected_version=assigned["version"],
                reason="Primary responder accepts the local drill.",
            )

            digest = hashlib.sha256(second_token.encode("utf-8")).hexdigest()
            scenario.incidents._principals[digest] = IncidentPrincipal(
                TENANT_ID,
                frozenset({SITE_ID}),
                frozenset({"responder"}),
                frozenset({"safety_response"}),
                subject_id=second_responder_id,
            )
            handed_off = scenario.incidents.transition(
                RESPONDER_TOKEN,
                incident_id,
                action="handoff",
                expected_version=accepted["version"],
                reason="Transfer the open drill actions to the next provisioned responder.",
                assignee_id=second_responder_id,
            )
            self.assertEqual(handed_off["state"], "handoff")
            old_responder_incidents = scenario.incidents.list_incidents(RESPONDER_TOKEN)
            next_responder_incidents = scenario.incidents.list_incidents(second_token)
            self.assertFalse(any(item["id"] == incident_id for item in old_responder_incidents))
            self.assertTrue(any(item["id"] == incident_id for item in next_responder_incidents))
            next_accepted = scenario.incidents.transition(
                second_token,
                incident_id,
                action="accept",
                expected_version=handed_off["version"],
                reason="Next responder accepts the handoff.",
            )
            self.assertEqual(next_accepted["state"], "accepted")

            delivery = scenario.dispatch_notifications()
            self.assertGreaterEqual(delivery["delivered"], 3)
            self.assertEqual(delivery["failed"], 0)
            self.assertEqual(scenario.external_dependencies, ())
            self.assertFalse(scenario.hardware_required)
            self.assertIsInstance(scenario.notification_adapter, FakeNotificationAdapter)


if __name__ == "__main__":
    unittest.main()
