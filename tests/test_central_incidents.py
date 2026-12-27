from __future__ import annotations

import io
import json
import sqlite3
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
RESPONDER_OTHER_SITE = "responder-token-" + "t" * 40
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
                RESPONDER_OTHER_SITE: IncidentPrincipal(TENANT, frozenset({"site-b"}), frozenset({"responder"}),
                                                        frozenset({"safety_response"}), subject_id="responder-site-b"),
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
        self.assertEqual(created["source_class"], "synthetic")
        self.assertIs(created["human_data"], False)
        self.assertTrue(created["reason"].startswith("SIMULATED · Gateway event"))
        self.assertIsNone(created["location"])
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

    def test_responder_roster_is_scoped_to_the_assigned_incident_site(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to responder", assignee_id="responder-1",
        )
        self.assertEqual(
            self.manager.list_responders(RESPONDER, incident["id"]),
            [{"subject_id": "responder-2"}],
        )
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.list_responders(RESPONDER2, incident["id"])

    def test_responder_handoff_atomically_reassigns_and_binds_notification_and_audit(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to first responder", assignee_id="responder-1",
        )
        self.manager.transition(
            RESPONDER, incident["id"], action="accept", expected_version=2,
            reason="First responder accepted",
        )
        handoff_payload = {
            "action": "handoff", "expected_version": 3,
            "reason": "Second responder takes over",
            "assignee_id": "responder-2", "idempotency_key": "handoff-incident-1",
        }
        handed_off = self.manager.transition(RESPONDER, incident["id"], **handoff_payload)
        self.assertEqual(handed_off["state"], "handoff")
        self.assertEqual(handed_off["assigned_to"], "responder-2")
        self.assertEqual(handed_off["history"][-1]["actor_subject_id"], "responder-1")
        self.assertEqual(handed_off["history"][-1]["assignee_id"], "responder-2")
        self.assertEqual(self.manager.list_incidents(RESPONDER), [])
        self.assertEqual(self.manager.list_incidents(RESPONDER2)[0]["id"], incident["id"])
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.notification_history(RESPONDER, incident["id"])
        recipient_history = self.manager.notification_history(RESPONDER2, incident["id"])
        self.assertTrue(recipient_history)
        self.assertTrue(all(item["recipient_subject_id"] == "responder-2" for item in recipient_history))
        audit = self.manager.audit_history(incident["id"])
        self.assertEqual(audit[-1]["actor_subject_id"], "responder-1")
        self.assertEqual(audit[-1]["assignee_id"], "responder-2")
        replayed = self.manager.transition(RESPONDER, incident["id"], **handoff_payload)
        self.assertEqual(replayed, handed_off)
        accepted = self.manager.transition(
            RESPONDER2, incident["id"], action="accept", expected_version=4,
            reason="Second responder accepted handoff",
        )
        self.assertEqual(accepted["state"], "accepted")
        self.assertEqual(accepted["history"][-1]["actor_subject_id"], "responder-2")

    def test_handoff_rejects_self_and_unprovisioned_recipients(self):
        incident = self.manager.create_incident(OPERATOR, payload())
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assigned to first responder", assignee_id="responder-1",
        )
        self.manager.transition(
            RESPONDER, incident["id"], action="accept", expected_version=2,
            reason="First responder accepted",
        )
        for target in ("responder-1", "unknown-responder", "responder-site-b"):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    self.manager.transition(
                        RESPONDER, incident["id"], action="handoff",
                        expected_version=3, reason="Invalid handoff recipient",
                        assignee_id=target,
                    )

    def test_audit_and_notification_schema_migrates_existing_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "legacy-incidents.sqlite3"
            connection = sqlite3.connect(database)
            connection.executescript("""
                CREATE TABLE incidents (
                    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, site_id TEXT NOT NULL,
                    device_id TEXT NOT NULL, source_event_id TEXT NOT NULL, category TEXT NOT NULL,
                    severity TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL,
                    assigned_to TEXT, version INTEGER NOT NULL, created_at REAL NOT NULL,
                    updated_at REAL NOT NULL, history_json TEXT NOT NULL
                );
                CREATE TABLE incident_audit (
                    incident_id TEXT NOT NULL, version INTEGER NOT NULL, action TEXT NOT NULL,
                    actor_role TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL,
                    occurred_at REAL NOT NULL, location_json TEXT,
                    PRIMARY KEY (incident_id, version)
                );
                CREATE TABLE notification_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
                    channel TEXT NOT NULL, recipient_role TEXT NOT NULL, status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at REAL NOT NULL,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL, last_error TEXT
                );
                INSERT INTO incidents VALUES
                    ('legacy-incident', 'synthetic-lab', 'site-a', 'device', 'event',
                     'configured_safety_event', 'P1', 'legacy', 'assigned', 'responder-1',
                     2, 1, 2, '[]');
                INSERT INTO incident_audit VALUES
                    ('legacy-incident', 1, 'created', 'operator', 'legacy', 'open', 1, NULL);
                INSERT INTO notification_outbox
                    (incident_id, channel, recipient_role, status, attempts, next_attempt_at, created_at, updated_at)
                    VALUES ('legacy-incident', 'in_app', 'responder', 'pending', 0, 2, 1, 2);
            """)
            connection.commit()
            connection.close()
            manager = IncidentManager(database, {
                OPERATOR: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"operator"}),
                                            frozenset({"safety_response"})),
                RESPONDER: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                             frozenset({"safety_response"}), subject_id="responder-1"),
            })
            audit = manager.audit_history("legacy-incident")
            self.assertEqual(audit[0]["actor_subject_id"], "legacy")
            self.assertIsNone(audit[0]["assignee_id"])
            notifications = manager.notification_history(RESPONDER, "legacy-incident")
            self.assertEqual(notifications[0]["recipient_subject_id"], "responder-1")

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
        created = self.manager.create_incident(OPERATOR, payload())
        outbox = NotificationOutbox(self.manager)
        adapter = FakeNotificationAdapter(("failed", "delivered"))
        first = outbox.dispatch_once(adapter)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(self.manager.notification_history(OPERATOR, created["id"])[0]["status"], "pending")
        self.now[0] += 2
        second = outbox.dispatch_once(adapter)
        self.assertEqual(second["delivered"], 1)
        self.assertEqual(len(adapter.delivered), 1)
        self.assertEqual(self.manager.notification_history(OPERATOR, created["id"])[0]["status"], "delivered")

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
        history = reopened.notification_history(OPERATOR, created["id"])
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["status"], "pending")

    def test_adapter_acceptance_is_not_delivery_and_acknowledgement_is_distinct(self):
        import sqlite3
        self.manager.create_incident(OPERATOR, payload("accepted-event"))
        self.manager.create_incident(OPERATOR, payload("acknowledged-event"))
        outbox = NotificationOutbox(self.manager)
        adapter = FakeNotificationAdapter(("accepted", "acknowledged"))
        first = outbox.dispatch_once(adapter)
        second = outbox.dispatch_once(adapter)
        self.assertEqual(first["accepted"], 1)
        self.assertEqual(first["acknowledged"], 0)
        self.assertEqual(second["accepted"], 0)
        self.assertEqual(second["acknowledged"], 1)
        with sqlite3.connect(self.manager.path) as db:
            statuses = db.execute("SELECT status FROM notification_outbox ORDER BY id").fetchall()
        self.assertEqual([row[0] for row in statuses], ["accepted", "acknowledged"])
        self.assertNotEqual(statuses[0][0], "delivered")

    def test_canonical_incident_list_cursor_is_stable_under_inserts(self):
        first_incident = self.manager.create_incident(OPERATOR, payload("page-event-1"))
        second_incident = self.manager.create_incident(OPERATOR, payload("page-event-2"))
        app = create_app(
            CentralService(CentralStore(
                Path(self.temp.name) / "central-api.sqlite3",
                retention_seconds=60,
                tombstone_retention_seconds=120,
            )),
            incident_manager=self.manager,
        )

        def invoke(path):
            route, _, query = path.partition("?")
            captured = {}
            def start_response(status, headers):
                captured["status"] = status
            environ = {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": route,
                "QUERY_STRING": query,
                "CONTENT_LENGTH": "0",
                "HTTP_AUTHORIZATION": "Bearer " + OPERATOR,
                "wsgi.input": io.BytesIO(b""),
            }
            body = b"".join(app(environ, start_response))
            return captured["status"], json.loads(body.decode("utf-8"))

        status, first = invoke("/api/v1/incidents?limit=1")
        self.assertEqual(status, "200 OK")
        self.assertEqual([item["id"] for item in first["incidents"]], [second_incident["id"]])
        self.assertIsInstance(first["next_cursor"], str)

        third_incident = self.manager.create_incident(OPERATOR, payload("page-event-3"))
        status, second = invoke(
            f"/api/v1/incidents?cursor={first['next_cursor']}&limit=1"
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual([item["id"] for item in second["incidents"]], [first_incident["id"]])
        self.assertIsNone(second["next_cursor"])
        self.assertEqual(second["snapshot"], first["snapshot"])

        status, fresh = invoke("/api/v1/incidents?limit=10")
        self.assertEqual(status, "200 OK")
        self.assertEqual(
            [item["id"] for item in fresh["incidents"]],
            [third_incident["id"], second_incident["id"], first_incident["id"]],
        )

    def test_wsgi_incident_api_requires_bearer_and_applies_role_scope(self):
        gateway_store = CentralStore(
            Path(self.temp.name) / "gateway.sqlite3", retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        gateway_service = CentralService(gateway_store)
        app = create_app(gateway_service, incident_manager=self.manager)

        def invoke(method, path, token, body=None, idempotency_key=None):
            raw = json.dumps(body).encode() if body is not None else b""
            captured = {}

            def start_response(status, headers):
                captured["status"] = status

            environ = {
                "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
                "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
                "HTTP_AUTHORIZATION": "Bearer " + token, "wsgi.input": io.BytesIO(raw),
            }
            if idempotency_key is not None:
                environ["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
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
            "reason": "Responder accepted",
        }
        status, missing_key = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, transition_payload,
        )
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(missing_key["error"], "idempotency_key_required")
        status, accepted = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, transition_payload, idempotency_key="api-accept-1",
        )
        self.assertEqual(status, "200 OK")
        status, replayed = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, transition_payload, idempotency_key="api-accept-1",
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(replayed, accepted)
        status, roster = invoke(
            "GET", "/v1/incidents/" + created["id"] + "/responders", RESPONDER,
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(roster["responders"], [{"subject_id": "responder-2"}])
        handoff_payload = {
            "action": "handoff", "expected_version": 3,
            "reason": "API handoff to second responder",
            "assignee_id": "responder-2",
        }
        status, handoff = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, handoff_payload, idempotency_key="api-handoff-1",
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(handoff["assigned_to"], "responder-2")
        status, replayed_handoff = invoke(
            "POST", "/v1/incidents/" + created["id"] + "/transitions",
            RESPONDER, handoff_payload, idempotency_key="api-handoff-1",
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(replayed_handoff, handoff)
        status, old_assignments = invoke("GET", "/v1/incidents", RESPONDER)
        self.assertEqual(old_assignments["incidents"], [])
        status, new_assignments = invoke("GET", "/v1/incidents", RESPONDER2)
        self.assertEqual(status, "200 OK")
        self.assertEqual(new_assignments["incidents"][0]["id"], created["id"])


if __name__ == "__main__":
    unittest.main()
