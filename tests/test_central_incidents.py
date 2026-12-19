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
                                             frozenset({"safety_response"})),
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
        status, listed = invoke("GET", "/v1/incidents", RESPONDER)
        self.assertEqual(status, "200 OK")
        self.assertEqual(listed["incidents"][0]["id"], created["id"])
        status, denied = invoke("POST", "/v1/incidents", RESPONDER, payload("wrong-role"))
        self.assertEqual(status, "403 Forbidden")
        self.assertEqual(denied["error"], "incident_scope_denied")


if __name__ == "__main__":
    unittest.main()
