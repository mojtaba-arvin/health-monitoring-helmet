from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from central.app import create_app
from central.incidents import (
    IncidentAuthorizationError, IncidentConflictError, IncidentManager, IncidentPrincipal,
)
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox
from central.service import CentralService
from central.store import CentralStore

OPERATOR = "operator-token-" + "o" * 40
RESPONDER = "responder-token-" + "r" * 40
RESPONDER2 = "responder-token-" + "s" * 40
OTHER = "other-token-" + "x" * 40
TENANT = "synthetic-lab"
SITE = "site-a"


def payload(event_id="source-event-1"):
    return {
        "tenant_id": TENANT, "site_id": SITE, "device_id": "bench-device-01",
        "source_event_id": event_id, "category": "configured_safety_event",
        "severity": "P1", "reason": "Synthetic test scenario",
        "source_class": "synthetic", "human_data": False,
    }


class IncidentManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = [1000.0]
        self.manager = IncidentManager(
            Path(self.temp.name) / "incidents.sqlite3",
            {
                OPERATOR: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"operator"}),
                                            frozenset({"safety_response"})),
                RESPONDER: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                             frozenset({"safety_response"}), subject_id="responder-1"),
                RESPONDER2: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                              frozenset({"safety_response"}), subject_id="responder-2"),
                OTHER: IncidentPrincipal("other-tenant", frozenset({"other-site"}),
                                         frozenset({"operator", "responder"}),
                                         frozenset({"safety_response"})),
            },
            acknowledgement_deadline_seconds=10, max_delivery_attempts=2,
            clock=lambda: self.now[0],
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_incident_creation_is_idempotent_and_requires_synthetic_source(self):
        created = self.manager.create_incident(OPERATOR, payload())
        self.assertEqual(created["state"], "open")
        self.assertEqual(created["version"], 1)
        with self.assertRaises(IncidentConflictError):
            self.manager.create_incident(OPERATOR, payload())
        invalid = payload("human-event")
        invalid["source_class"] = "human"
        with self.assertRaises(ValueError):
            self.manager.create_incident(OPERATOR, invalid)

    def test_authenticated_gateway_faults_create_deduplicated_incidents(self):
        fault = {
            "event_id": "gateway-fault-001", "device_id": "bench-device-01",
            "sequence": 1, "device_timestamp_ms": 1000, "state": "fault",
            "fault_code": "sensor_disconnected", "source_class": "synthetic",
            "human_data": False,
        }
        created = self.manager.create_from_gateway_event(TENANT, SITE, fault)
        repeated = self.manager.create_from_gateway_event(TENANT, SITE, fault)
        self.assertEqual(created["id"], repeated["id"])
        self.assertEqual(created["category"], "connectivity_failure")
        self.assertEqual(created["severity"], "P1")
        current = dict(fault, event_id="gateway-current-001", state="current", fault_code=None)
        self.assertIsNone(self.manager.create_from_gateway_event(TENANT, SITE, current))

    def test_incident_location_metadata_is_validated_and_returned(self):
        item = payload("location-event")
        item["location"] = {"source": "simulated", "floor_zone": "B2", "captured_at": 1000}
        created = self.manager.create_incident(OPERATOR, item)
        self.assertEqual(created["location"]["source"], "simulated")
        self.assertEqual(created["location"]["floor_zone"], "B2")
        invalid = payload("invalid-location-event")
        invalid["location"] = {
            "source": "gps", "latitude": 120, "longitude": 20,
            "accuracy_m": 5, "captured_at": 1000,
        }
        with self.assertRaises(ValueError):
            self.manager.create_incident(OPERATOR, invalid)

    def test_role_scoped_versioned_lifecycle_and_audit(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        assigned = self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Responder assigned", assignee_id="responder-1",
        )
        self.assertEqual(assigned["state"], "assigned")
        accepted = self.manager.transition(
            RESPONDER, incident["id"], action="accept", expected_version=2,
            reason="Assignment accepted",
        )
        self.assertEqual(accepted["state"], "accepted")
        moving = self.manager.transition(
            RESPONDER, incident["id"], action="en_route", expected_version=3,
            reason="Responder is travelling",
        )
        self.assertEqual(moving["state"], "en_route")
        self.assertEqual(len(moving["history"]), 4)
        with self.assertRaises(IncidentConflictError):
            self.manager.transition(
                RESPONDER, incident["id"], action="on_scene", expected_version=3,
                reason="Stale version",
            )

    def test_cross_tenant_and_wrong_role_are_denied(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.transition(
                OTHER, incident["id"], action="assign", expected_version=1,
                reason="Out of scope", assignee_id="responder-2",
            )
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.create_incident(RESPONDER, payload("wrong-role"))

    def test_responder_transition_retries_are_idempotent(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        assigned = self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
            idempotency_key="assign-incident-1",
        )
        replayed_assignment = self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
            idempotency_key="assign-incident-1",
        )
        self.assertEqual(replayed_assignment, assigned)
        accepted = self.manager.transition(
            RESPONDER, incident["id"], action="accept", expected_version=2,
            reason="Responder accepted", idempotency_key="accept-incident-1",
        )
        replayed_accept = self.manager.transition(
            RESPONDER, incident["id"], action="accept", expected_version=2,
            reason="Responder accepted", idempotency_key="accept-incident-1",
        )
        self.assertEqual(replayed_accept, accepted)
        self.assertEqual(next(item for item in self.manager.list_incidents(OPERATOR) if item["id"] == incident["id"])["version"], 3)
        with self.assertRaises(IncidentConflictError):
            self.manager.transition(
                RESPONDER, incident["id"], action="accept", expected_version=2,
                reason="Different payload", idempotency_key="accept-incident-1",
            )

    def test_responder_receipt_acknowledgement_is_distinct_from_notification_delivery(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
        )
        before = self.manager.notification_history(RESPONDER, incident["id"])
        acknowledged = self.manager.transition(
            RESPONDER, incident["id"], action="acknowledge_receipt", expected_version=2,
            reason="Responder received the incident notification.",
            idempotency_key="receipt-incident-1",
        )
        self.assertEqual(acknowledged["state"], "assigned")
        self.assertEqual(acknowledged["history"][-1]["action"], "acknowledge_receipt")
        after = self.manager.notification_history(RESPONDER, incident["id"])
        self.assertEqual(len(after), len(before))
        self.assertEqual([item["status"] for item in after], [item["status"] for item in before])
    def test_notification_history_is_separate_and_assignment_scoped(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        operator_history = self.manager.notification_history(OPERATOR, incident["id"])
        self.assertTrue(operator_history)
        self.assertEqual({item["status"] for item in operator_history}, {"pending"})
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.notification_history(RESPONDER, incident["id"])
        assigned = self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
        )
        self.assertEqual(assigned["state"], "assigned")
        responder_history = self.manager.notification_history(RESPONDER, incident["id"])
        self.assertTrue(responder_history)
        self.assertEqual({item["recipient_role"] for item in responder_history}, {"responder"})
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.notification_history(RESPONDER2, incident["id"])
        self.assertEqual(next(item for item in self.manager.list_incidents(OPERATOR) if item["id"] == incident["id"])["state"], "assigned")
    def test_responder_cannot_read_or_transition_another_subjects_assignment(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to another responder", assignee_id="responder-2",
        )
        self.assertEqual(self.manager.list_incidents(RESPONDER), [])
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.transition(
                RESPONDER, incident["id"], action="accept", expected_version=2,
                reason="Not assigned to this subject",
            )

    def test_unacknowledged_incident_escalates_on_controllable_clock(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.now[0] += 11
        self.assertEqual(self.manager.escalate_due(), 1)
        result = self.manager.list_incidents(OPERATOR)[0]
        self.assertEqual(result["id"], incident["id"])
        self.assertEqual(result["state"], "escalated")
        self.assertEqual(result["version"], 2)

    def test_notification_outbox_retries_are_bounded_and_delivery_is_distinct(self):
        self.manager.create_incident(OPERATOR, payload())
        outbox = NotificationOutbox(self.manager)
        adapter = FakeNotificationAdapter(("failed", "delivered"))
        first = outbox.dispatch_once(adapter)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(self.manager.pending_notifications(), [])
        self.now[0] += 2
        second = outbox.dispatch_once(adapter)
        self.assertEqual(second["delivered"], 1)
        self.assertEqual(len(adapter.delivered), 1)
        self.assertEqual(self.manager.pending_notifications(), [])

    def test_central_ingest_projects_fault_events_into_deduplicated_incidents(self):
        import io
        from central.app import create_app

        certificate = "b" * 64
        store = CentralStore(
            Path(self.temp.name) / "ingest-gateway.sqlite3", retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        service = CentralService(store)
        service.register_site_gateway(TENANT, SITE, "gateway-a", certificate)
        app = create_app(service, incident_manager=self.manager)
        envelope = {
            "protocol_version": 1, "tenant_id": TENANT,
            "events": [{
                "event_id": "fault-through-api-001", "device_id": "bench-device-01",
                "sequence": 1, "device_timestamp_ms": 1000, "state": "fault",
                "fault_code": "sensor_disconnected", "source_class": "synthetic",
                "human_data": False,
            }],
        }

        def send():
            raw = json.dumps(envelope).encode()
            captured = {}
            def start_response(status, headers):
                captured["status"] = status
            result = b"".join(app({
                "REQUEST_METHOD": "POST", "PATH_INFO": "/v1/events",
                "QUERY_STRING": "", "CONTENT_TYPE": "application/json",
                "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
                "central.client_cert_sha256": certificate,
            }, start_response))
            return captured["status"], json.loads(result)

        self.assertEqual(send()[0], "200 OK")
        self.assertEqual(send()[0], "200 OK")
        incidents = self.manager.list_incidents(OPERATOR)
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0]["category"], "connectivity_failure")

    def test_incident_cors_preflight_requires_an_exact_allowed_origin(self):
        import io
        gateway_store = CentralStore(
            Path(self.temp.name) / "cors-gateway.sqlite3", retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        app = create_app(
            CentralService(gateway_store), incident_manager=self.manager,
            allowed_browser_origins=frozenset({"http://127.0.0.1:8765"}),
        )
        captured = {}

        def start_response(status, headers):
            captured["status"] = status
            captured["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": "OPTIONS", "PATH_INFO": "/v1/incidents",
            "QUERY_STRING": "", "HTTP_ORIGIN": "http://127.0.0.1:8765",
            "wsgi.input": io.BytesIO(b""), "CONTENT_LENGTH": "0",
        }
        self.assertEqual(app(environ, start_response), [])
        self.assertEqual(captured["status"], "204 No Content")
        self.assertEqual(captured["headers"]["Access-Control-Allow-Origin"], "http://127.0.0.1:8765")

        environ["HTTP_ORIGIN"] = "http://untrusted.example"
        captured.clear()
        app(environ, start_response)
        self.assertEqual(captured["status"], "403 Forbidden")

    def test_incident_audit_is_append_only_and_versioned(self):
        import sqlite3
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
        )
        audit = self.manager.audit_history(incident["id"])
        self.assertEqual([item["version"] for item in audit], [1, 2])
        self.assertEqual([item["action"] for item in audit], ["created", "assign"])
        self.assertEqual(audit[1]["actor_role"], "operator")
        with sqlite3.connect(self.manager.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE incident_audit SET reason='tampered' WHERE incident_id=?", (incident["id"],))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM incident_audit WHERE incident_id=?", (incident["id"],))

    def test_incident_and_pending_outbox_survive_manager_restart(self):
        created = self.manager.create_incident(OPERATOR, payload())
        reopened = IncidentManager(
            self.manager.path,
            {
                OPERATOR: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"operator"}),
                                            frozenset({"safety_response"})),
                RESPONDER: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                             frozenset({"safety_response"}), subject_id="responder-1"),
            },
            acknowledgement_deadline_seconds=10, max_delivery_attempts=2,
            clock=lambda: self.now[0],
        )
        self.assertEqual(reopened.list_incidents(OPERATOR)[0]["id"], created["id"])
        pending = reopened.pending_notifications()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["incident_id"], created["id"])

    def test_adapter_acceptance_is_not_delivery_and_acknowledgement_is_distinct(self):
        import sqlite3
        self.manager.create_incident(OPERATOR, payload())
        outbox = NotificationOutbox(self.manager)
        counts = outbox.dispatch_once(FakeNotificationAdapter(("accepted",)))
        self.assertEqual(counts["accepted"], 1)
        with sqlite3.connect(self.manager.path) as db:
            row = db.execute("SELECT id, status FROM notification_outbox ORDER BY id LIMIT 1").fetchone()
        self.assertEqual(row[1], "accepted")
        self.assertNotEqual(row[1], "delivered")
        self.manager.record_notification_result(row[0], "acknowledged")
        with sqlite3.connect(self.manager.path) as db:
            status = db.execute("SELECT status FROM notification_outbox WHERE id=?", (row[0],)).fetchone()[0]
        self.assertEqual(status, "acknowledged")

    def test_wsgi_incident_api_requires_bearer_and_applies_role_scope(self):
        gateway_store = CentralStore(
            Path(self.temp.name) / "gateway.sqlite3", retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        gateway_service = CentralService(gateway_store)
        app = create_app(gateway_service, incident_manager=self.manager)

        def invoke(method, path, token, body=None):
            raw = json.dumps(body).encode() if body is not None else b""
            captured = {}

            def start_response(status, headers):
                captured["status"] = status

            environ = {
                "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
                "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
                "HTTP_AUTHORIZATION": "Bearer " + token, "wsgi.input": io.BytesIO(raw),
            }
            result = b"".join(app(environ, start_response))
            return captured["status"], json.loads(result)

        status, created = invoke("POST", "/v1/incidents", OPERATOR, payload())
        self.assertEqual(status, "201 Created")
        self.manager.transition(
            OPERATOR, created["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
        )
        status, listed = invoke("GET", "/v1/incidents", RESPONDER)
        self.assertEqual(status, "200 OK")
        self.assertEqual(listed["incidents"][0]["id"], created["id"])
        status, notifications = invoke(
            "GET", "/v1/incidents/" + created["id"] + "/notifications", RESPONDER,
        )
        self.assertEqual(status, "200 OK")
        self.assertTrue(notifications["notifications"])
        self.assertEqual(
            {item["recipient_role"] for item in notifications["notifications"]},
            {"responder"},
        )
        status, denied_notifications = invoke(
            "GET", "/v1/incidents/" + created["id"] + "/notifications", RESPONDER2,
        )
        self.assertEqual(status, "403 Forbidden")
        status, denied = invoke("POST", "/v1/incidents", RESPONDER, payload("wrong-role"))
        self.assertEqual(status, "403 Forbidden")
        self.assertEqual(denied["error"], "incident_scope_denied")
        transition_payload = {
            "action": "accept", "expected_version": 2,
            "reason": "Responder accepted", "idempotency_key": "api-accept-1",
        }
        status, accepted = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, transition_payload,
        )
        self.assertEqual(status, "200 OK")
        status, replayed = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, transition_payload,
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(replayed, accepted)


if __name__ == "__main__":
    unittest.main()
