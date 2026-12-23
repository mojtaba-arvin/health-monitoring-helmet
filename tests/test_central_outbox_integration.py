from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from central.app import create_app
from central.incidents import (
    IncidentAuthorizationError, IncidentError, IncidentManager, IncidentPrincipal,
)
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox
from central.outbox import OutboxError
from central.service import CentralService
from central.store import CentralStore

OPERATOR = "operator-token-" + "o" * 40
RESPONDER = "responder-token-" + "r" * 40
RESPONDER_2 = "responder-token-" + "s" * 40
OPERATOR_RESPONDER = "operator-responder-token-" + "m" * 40
TENANT = "synthetic-lab"
SITE = "site-a"


def principals():
    return {
        OPERATOR: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"operator"}),
                                    frozenset({"safety_response"}), subject_id="operator-1"),
        RESPONDER: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                     frozenset({"safety_response"}), subject_id="responder-1"),
        RESPONDER_2: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}),
                                       frozenset({"safety_response"}), subject_id="responder-2"),
        OPERATOR_RESPONDER: IncidentPrincipal(TENANT, frozenset({SITE}), frozenset({"operator", "responder"}),
                                              frozenset({"safety_response"}), subject_id="operator-1"),
    }


def incident_payload(event_id="source-event-1"):
    return {
        "tenant_id": TENANT, "site_id": SITE, "device_id": "bench-device-01",
        "source_event_id": event_id, "category": "configured_safety_event",
        "severity": "P1", "reason": "Synthetic integration scenario",
        "source_class": "synthetic", "human_data": False,
    }


class CentralOutboxIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = [1000.0]
        self.path = Path(self.temp.name) / "incidents.sqlite3"
        self.manager = IncidentManager(
            self.path, principals(), acknowledgement_deadline_seconds=10,
            max_delivery_attempts=2, clock=lambda: self.now[0],
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_incident_mutation_and_outbox_enqueue_share_one_transaction(self):
        created = self.manager.create_incident(OPERATOR, incident_payload())
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT incident_id, tenant_id, site_id, notification_type, recipient_role, "
                "dedupe_key, provider_idempotency_key FROM notification_outbox"
            ).fetchone()
        self.assertEqual(row[:5], (created["id"], TENANT, SITE, "incident.created", "operator"))
        self.assertTrue(row[5].startswith("incident:"))
        self.assertTrue(row[6])

        original = self.manager._outbox.enqueue
        def fail_enqueue(*args, **kwargs):
            raise OutboxError("injected enqueue failure")
        self.manager._outbox.enqueue = fail_enqueue
        try:
            with self.assertRaises(IncidentError):
                self.manager.create_incident(OPERATOR, incident_payload("rollback-event"))
        finally:
            self.manager._outbox.enqueue = original
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0], 1)

    def test_assignment_handoff_and_deadline_escalation_enqueue_scoped_intents(self):
        first = self.manager.create_incident(OPERATOR, incident_payload("assignment-event"))
        assigned = self.manager.transition(
            OPERATOR, first["id"], action="assign", expected_version=1,
            reason="Assign responder", assignee_id="responder-1",
        )
        self.assertEqual(assigned["state"], "assigned")
        accepted = self.manager.transition(
            RESPONDER, first["id"], action="accept", expected_version=2,
            reason="Accept assignment",
        )
        handed_off = self.manager.transition(
            RESPONDER, first["id"], action="handoff", expected_version=3,
            reason="Transfer responsibility", assignee_id="responder-2",
        )
        self.assertEqual(handed_off["state"], "handoff")

        second = self.manager.create_incident(OPERATOR, incident_payload("escalation-event"))
        self.now[0] += 11
        self.assertEqual(self.manager.escalate_due(), 1)
        with sqlite3.connect(self.path) as db:
            rows = db.execute(
                "SELECT incident_id, notification_type, recipient_role, recipient_subject_id "
                "FROM notification_outbox ORDER BY id"
            ).fetchall()
        self.assertIn((first["id"], "incident.assigned", "responder", "responder-1"), rows)
        self.assertIn((first["id"], "incident.handoff", "responder", "responder-2"), rows)
        self.assertIn((second["id"], "incident.escalated", "operator", None), rows)
        self.assertEqual(accepted["state"], "accepted")

    def test_legacy_outbox_migration_is_safe_idempotent_and_drops_raw_errors(self):
        legacy_path = Path(self.temp.name) / "legacy.sqlite3"
        with sqlite3.connect(legacy_path) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute(
                "CREATE TABLE incidents (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, site_id TEXT NOT NULL, "
                "device_id TEXT NOT NULL, source_event_id TEXT NOT NULL, category TEXT NOT NULL, "
                "severity TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL, assigned_to TEXT, "
                "version INTEGER NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL, "
                "history_json TEXT NOT NULL, UNIQUE(tenant_id, site_id, source_event_id))"
            )
            db.execute(
                "CREATE TABLE notification_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "incident_id TEXT NOT NULL REFERENCES incidents(id), channel TEXT NOT NULL, "
                "recipient_role TEXT NOT NULL, recipient_subject_id TEXT, status TEXT NOT NULL, "
                "attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at REAL NOT NULL, "
                "created_at REAL NOT NULL, updated_at REAL NOT NULL, last_error TEXT)"
            )
            db.executemany(
                "INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("legacy-incident", TENANT, SITE, "device-1", "legacy-event", "device_fault", "P2",
                     "Legacy synthetic incident", "open", "responder-1", 1, 900.0, 950.0, "[]"),
                    ("legacy-unassigned", TENANT, SITE, "device-2", "legacy-event-2", "device_fault", "P2",
                     "Legacy unassigned incident", "open", None, 1, 901.0, 951.0, "[]"),
                ],
            )
            db.execute(
                "INSERT INTO notification_outbox "
                "(id, incident_id, channel, recipient_role, recipient_subject_id, status, attempts, "
                "next_attempt_at, created_at, updated_at, last_error) "
                "VALUES (7, 'legacy-incident', 'in_app', 'responder', NULL, 'failed', 2, 960, 900, 950, ?)",
                ("raw provider payload must not survive",),
            )
            db.execute(
                "INSERT INTO notification_outbox "
                "(id, incident_id, channel, recipient_role, recipient_subject_id, status, attempts, "
                "next_attempt_at, created_at, updated_at, last_error) "
                "VALUES (8, 'legacy-unassigned', 'sms', 'responder', NULL, 'pending', 0, 960, 901, 951, NULL)"
            )
        migrated = IncidentManager(
            legacy_path, principals(), max_delivery_attempts=2, clock=lambda: self.now[0],
        )
        migrated = IncidentManager(
            legacy_path, principals(), max_delivery_attempts=2, clock=lambda: self.now[0],
        )
        with sqlite3.connect(legacy_path) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(notification_outbox)")}
            rows = db.execute(
                "SELECT id, tenant_id, site_id, notification_type, recipient_role, "
                "recipient_subject_id, status, attempts, last_error_code "
                "FROM notification_outbox ORDER BY id"
            ).fetchall()
            self.assertIsNone(db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='legacy_notification_outbox'"
            ).fetchone())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notification_delivery_audit").fetchone()[0], 2)
        self.assertNotIn("last_error", columns)
        self.assertEqual(rows[0], (7, TENANT, SITE, "legacy.in_app", "responder",
                                   "responder-1", "dead_letter", 2, "legacy_delivery_error"))
        self.assertEqual(rows[1], (8, TENANT, SITE, "legacy.sms", "responder",
                                   "legacy-unbound", "dead_letter", 0, "legacy_recipient_unassigned"))
        self.assertEqual(migrated.notification_history(OPERATOR, "legacy-incident")[0]["channel"], "in_app")
        self.assertEqual(migrated.notification_history(OPERATOR, "legacy-unassigned")[0]["channel"], "sms")

    def test_legacy_migration_fails_closed_and_keeps_orphaned_source_rows(self):
        legacy_path = Path(self.temp.name) / "orphan.sqlite3"
        with sqlite3.connect(legacy_path) as db:
            db.execute(
                "CREATE TABLE incidents (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, site_id TEXT NOT NULL, "
                "device_id TEXT NOT NULL, source_event_id TEXT NOT NULL, category TEXT NOT NULL, "
                "severity TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL, assigned_to TEXT, "
                "version INTEGER NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL, "
                "history_json TEXT NOT NULL, UNIQUE(tenant_id, site_id, source_event_id))"
            )
            db.execute(
                "CREATE TABLE notification_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "incident_id TEXT NOT NULL, channel TEXT NOT NULL, recipient_role TEXT NOT NULL, "
                "recipient_subject_id TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, "
                "next_attempt_at REAL NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL, last_error TEXT)"
            )
            db.execute(
                "INSERT INTO notification_outbox "
                "(id, incident_id, channel, recipient_role, status, attempts, next_attempt_at, created_at, updated_at) "
                "VALUES (9, 'missing-incident', 'in_app', 'operator', 'pending', 0, 960, 900, 950)"
            )
        with self.assertRaises(IncidentError):
            IncidentManager(legacy_path, principals(), max_delivery_attempts=2, clock=lambda: self.now[0])
        with sqlite3.connect(legacy_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM legacy_notification_outbox").fetchone()[0], 1)
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='legacy_notification_outbox'"
            ).fetchone())

    def test_assignment_enqueue_failure_rolls_back_state_change(self):
        created = self.manager.create_incident(OPERATOR, incident_payload("assignment-rollback"))
        original = self.manager._outbox.enqueue

        def fail_enqueue(*args, **kwargs):
            raise OutboxError("injected assignment enqueue failure")

        self.manager._outbox.enqueue = fail_enqueue
        try:
            with self.assertRaises(IncidentError):
                self.manager.transition(
                    OPERATOR, created["id"], action="assign", expected_version=1,
                    reason="Assignment must roll back", assignee_id="responder-1",
                )
        finally:
            self.manager._outbox.enqueue = original
        incident = self.manager.list_incidents(OPERATOR)[0]
        self.assertEqual((incident["state"], incident["version"]), ("open", 1))
        history = self.manager.notification_history(OPERATOR, created["id"])
        self.assertEqual([row["notification_type"] for row in history], ["incident.created"])

    def test_dispatch_dead_letter_replay_is_operator_only_bounded_and_idempotent(self):
        created = self.manager.create_incident(OPERATOR, incident_payload())
        outbox = NotificationOutbox(self.manager)
        first = outbox.dispatch_once(FakeNotificationAdapter(("failed",)))
        self.assertEqual(first["failed"], 1)
        self.now[0] += 2
        second = outbox.dispatch_once(FakeNotificationAdapter(("failed",)))
        self.assertEqual(second["dead_letter"], 1)
        with sqlite3.connect(self.path) as db:
            notification_id = db.execute(
                "SELECT id FROM notification_outbox WHERE incident_id=?", (created["id"],),
            ).fetchone()[0]
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.replay_notification(
                RESPONDER, created["id"], notification_id,
                reason_code="operator_requested", idempotency_key="replay-key-0001",
            )
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.replay_notification(
                OPERATOR, "different-incident", notification_id,
                reason_code="operator_requested", idempotency_key="replay-key-0004",
            )
        replay = self.manager.replay_notification(
            OPERATOR, created["id"], notification_id,
            reason_code="operator_requested", idempotency_key="replay-key-0001",
        )
        repeated = self.manager.replay_notification(
            OPERATOR, created["id"], notification_id,
            reason_code="operator_requested", idempotency_key="replay-key-0001",
        )
        self.assertEqual(replay, {"notification_id": notification_id, "replayed": True, "idempotent_replay": False})
        self.assertEqual(repeated, {"notification_id": notification_id, "replayed": False, "idempotent_replay": True})
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT status, replay_count FROM notification_outbox WHERE id=?", (notification_id,),
            ).fetchone()
            audit_count = db.execute(
                "SELECT COUNT(*) FROM notification_delivery_audit WHERE notification_id=? AND action='replayed'",
                (notification_id,),
            ).fetchone()[0]
        self.assertEqual(row, ("pending", 1))
        self.assertEqual(audit_count, 1)

    def test_versioned_http_replay_route_requires_operator_and_idempotency(self):
        manager = IncidentManager(
            Path(self.temp.name) / "api-incidents.sqlite3", principals(),
            max_delivery_attempts=1, clock=lambda: self.now[0],
        )
        created = manager.create_incident(OPERATOR, incident_payload("api-replay-event"))
        NotificationOutbox(manager).dispatch_once(FakeNotificationAdapter(("failed",)))
        with sqlite3.connect(manager.path) as db:
            notification_id = db.execute(
                "SELECT id FROM notification_outbox WHERE incident_id=?", (created["id"],),
            ).fetchone()[0]
        service = CentralService(CentralStore(
            Path(self.temp.name) / "api-central.sqlite3",
            retention_seconds=60, tombstone_retention_seconds=120,
        ))
        app = create_app(service, incident_manager=manager)

        def invoke(token, key, content_type="application/json"):
            body = json.dumps({"reason_code": "operator_requested"}).encode("utf-8")
            environ = {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": f"/api/v1/incidents/{created['id']}/notifications/{notification_id}/replay",
                "QUERY_STRING": "",
                "CONTENT_TYPE": content_type,
                "CONTENT_LENGTH": str(len(body)),
                "HTTP_AUTHORIZATION": "Bearer " + token,
                "wsgi.input": io.BytesIO(body),
            }
            if key is not None:
                environ["HTTP_IDEMPOTENCY_KEY"] = key
            captured = {}
            def start_response(status, headers):
                captured["status"] = status
            result = b"".join(app(environ, start_response))
            return captured["status"], json.loads(result.decode("utf-8"))

        status, missing_key = invoke(OPERATOR, None)
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(missing_key["error"], "idempotency_key_required")
        status, invalid_type = invoke(OPERATOR, "replay-key-0005", content_type="text/plain")
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(invalid_type["error"], "invalid_notification_replay")
        status, denied = invoke(RESPONDER, "replay-key-0002")
        self.assertEqual(status, "403 Forbidden")
        self.assertEqual(denied["error"], "incident_scope_denied")
        status, replay = invoke(OPERATOR, "replay-key-0003")
        self.assertEqual(status, "200 OK")
        self.assertTrue(replay["replayed"])
        self.assertEqual(set(replay), {"notification_id", "replayed", "idempotent_replay"})
        status, repeated = invoke(OPERATOR, "replay-key-0003")
        self.assertEqual(status, "200 OK")
        self.assertTrue(repeated["idempotent_replay"])


    def test_operator_with_responder_role_keeps_operator_notification_scope(self):
        created = self.manager.create_incident(OPERATOR, incident_payload("dual-role-event"))
        self.manager.transition(
            OPERATOR, created["id"], action="assign", expected_version=1,
            reason="Assign responder", assignee_id="responder-1",
        )
        history = self.manager.notification_history(OPERATOR_RESPONDER, created["id"])
        self.assertEqual(
            [row["notification_type"] for row in history],
            ["incident.created", "incident.assigned"],
        )


if __name__ == "__main__":
    unittest.main()
