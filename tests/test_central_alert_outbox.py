from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from central.incidents import (
    IncidentAuthorizationError,
    IncidentConflictError,
    IncidentManager,
    IncidentPrincipal,
)
from central.notification_outbox import FakeNotificationAdapter, NotificationOutbox

OPERATOR = "operator-token-" + "o" * 40
RESPONDER = "responder-token-" + "r" * 40
OTHER_RESPONDER = "responder-token-" + "s" * 40
OTHER_SITE = "responder-token-" + "t" * 40
TENANT = "synthetic-lab"
SITE = "site-a"


def payload(event_id: str) -> dict:
    return {
        "tenant_id": TENANT,
        "site_id": SITE,
        "device_id": "bench-device-01",
        "source_event_id": event_id,
        "category": "configured_safety_event",
        "severity": "P1",
        "reason": "Synthetic outbox acceptance fixture",
        "source_class": "synthetic",
        "human_data": False,
    }


class CentralOutboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = [1000.0]
        self.manager = IncidentManager(
            Path(self.temp.name) / "central.sqlite3",
            {
                OPERATOR: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"operator"}),
                    frozenset({"safety_response"}), subject_id="operator-1",
                ),
                RESPONDER: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id="responder-1",
                ),
                OTHER_RESPONDER: IncidentPrincipal(
                    TENANT, frozenset({SITE}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id="responder-2",
                ),
                OTHER_SITE: IncidentPrincipal(
                    TENANT, frozenset({"site-b"}), frozenset({"responder"}),
                    frozenset({"safety_response"}), subject_id="responder-site-b",
                ),
            },
            max_delivery_attempts=2,
            max_notification_replays=1,
            clock=lambda: self.now[0],
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_central_outbox_commit_precedes_delivery(self):
        incident = self.manager.create_incident(OPERATOR, payload("outbox-commit-1"))
        with sqlite3.connect(self.manager.path) as db:
            row = db.execute(
                "SELECT id, status FROM notification_outbox WHERE incident_id=?",
                (incident["id"],),
            ).fetchone()
            audit = db.execute(
                "SELECT action FROM notification_delivery_audit WHERE notification_id=? ORDER BY id",
                (row[0],),
            ).fetchall()
        self.assertEqual(row[1], "pending")
        self.assertEqual([item[0] for item in audit], ["enqueued"])
        adapter = FakeNotificationAdapter()
        self.assertEqual(adapter.delivered, [])
        result = NotificationOutbox(self.manager).dispatch_once(adapter)
        self.assertEqual(result["delivered"], 1)
        self.assertEqual(adapter.delivered, [row[0]])

    def test_notification_retries_are_idempotent_and_ordered(self):
        first = self.manager.create_incident(OPERATOR, payload("outbox-order-1"))
        second = self.manager.create_incident(OPERATOR, payload("outbox-order-2"))
        first_claim = self.manager.claim_notifications(limit=1)
        self.assertEqual(len(first_claim), 1)
        self.assertEqual(first_claim[0]["incident_id"], first["id"])
        self.assertEqual(self.manager.claim_notifications(limit=1), [])
        with self.assertRaises(IncidentConflictError):
            self.manager.record_notification_result(
                int(first_claim[0]["id"]), "delivered", claim_token="stale-claim",
            )
        self.assertEqual(
            self.manager.record_notification_result(
                int(first_claim[0]["id"]), "failed", claim_token=first_claim[0]["claim_token"],
            ),
            "pending",
        )
        self.now[0] += 2
        retry = self.manager.claim_notifications(limit=1)
        self.assertEqual(retry[0]["id"], first_claim[0]["id"])
        self.manager.record_notification_result(
            int(retry[0]["id"]), "delivered", claim_token=retry[0]["claim_token"],
        )
        next_claim = self.manager.claim_notifications(limit=1)
        self.assertEqual(next_claim[0]["incident_id"], second["id"])
        self.manager.record_notification_result(
            int(next_claim[0]["id"]), "delivered", claim_token=next_claim[0]["claim_token"],
        )
        self.assertEqual(self.manager.pending_notifications(), [])

    def test_responder_delivery_is_role_and_site_scoped(self):
        incident = self.manager.create_incident(OPERATOR, payload("outbox-scope-1"))
        self.manager.transition(
            OPERATOR, incident["id"], action="assign", expected_version=1,
            reason="Assign synthetic incident", assignee_id="responder-1",
        )
        history = self.manager.notification_history(RESPONDER, incident["id"])
        self.assertTrue(history)
        self.assertTrue(all(item["recipient_role"] == "responder" for item in history))
        self.assertTrue(all(item["recipient_subject_id"] == "responder-1" for item in history))
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.notification_history(OTHER_RESPONDER, incident["id"])
        with self.assertRaises(IncidentAuthorizationError):
            self.manager.notification_history(OTHER_SITE, incident["id"])

    def test_dead_letter_and_replay_are_audited_and_bounded(self):
        incident = self.manager.create_incident(OPERATOR, payload("outbox-dead-letter-1"))
        adapter = FakeNotificationAdapter(("failed",))
        outbox = NotificationOutbox(self.manager)
        first = outbox.dispatch_once(adapter)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(first["dead_letter"], 0)
        self.now[0] += 2
        result = outbox.dispatch_once(adapter)
        self.assertEqual(result["dead_letter"], 1)
        history = self.manager.notification_history(OPERATOR, incident["id"])
        notification_id = history[0]["id"]
        self.assertEqual(history[0]["status"], "dead_letter")
        replay = self.manager.replay_dead_letter(
            OPERATOR, notification_id, reason="provider_outage",
            idempotency_key="replay-outbox-0001",
        )
        self.assertTrue(replay["replayed"])
        repeated = self.manager.replay_dead_letter(
            OPERATOR, notification_id, reason="provider_outage",
            idempotency_key="replay-outbox-0001",
        )
        self.assertTrue(repeated["idempotent_replay"])
        self.now[0] += 2
        outbox.dispatch_once(adapter)
        self.assertEqual(
            self.manager.notification_history(OPERATOR, incident["id"])[0]["status"],
            "dead_letter",
        )
        with self.assertRaises(IncidentConflictError):
            self.manager.replay_dead_letter(
                OPERATOR, notification_id, reason="replay_limit_reached",
                idempotency_key="replay-outbox-0002",
            )
        audit = self.manager.notification_audit_history(OPERATOR, incident["id"])
        actions = [item["action"] for item in audit]
        self.assertIn("enqueued", actions)
        self.assertIn("dead_lettered", actions)
        self.assertIn("replayed", actions)
        self.assertEqual(sum(action == "replayed" for action in actions), 1)

    def test_provider_failure_never_erases_incident_or_outbox_record(self):
        incident = self.manager.create_incident(OPERATOR, payload("outbox-provider-failure-1"))

        class BrokenAdapter:
            def send(self, notification: dict) -> tuple[str, str | None]:
                raise RuntimeError("synthetic adapter outage")

        result = NotificationOutbox(self.manager).dispatch_once(BrokenAdapter())
        self.assertEqual(result["unknown"], 1)
        current = self.manager.list_incidents(OPERATOR)
        self.assertTrue(any(item["id"] == incident["id"] for item in current))
        history = self.manager.notification_history(OPERATOR, incident["id"])
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["status"], "pending")
        self.assertEqual(history[0]["last_outcome"], "unknown")


if __name__ == "__main__":
    unittest.main()
