from __future__ import annotations

import sqlite3
import unittest

from central.outbox import (
    FakeNotificationAdapter,
    NotificationOutboxDispatcher,
    OutboxAuthorizationError,
    OutboxConflictError,
    OutboxPolicy,
    OutboxPrincipal,
    OutboxRepository,
)

TENANT = "synthetic-lab"
SITE = "site-a"
OPERATOR = OutboxPrincipal(TENANT, frozenset({SITE}), frozenset({"operator"}), "operator-1")
RESPONDER = OutboxPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}), "responder-1")
OTHER_RESPONDER = OutboxPrincipal(TENANT, frozenset({SITE}), frozenset({"responder"}), "responder-2")
OTHER_SITE = OutboxPrincipal(TENANT, frozenset({"site-b"}), frozenset({"operator"}), "operator-site-b")


class CentralOutboxTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE incidents (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, site_id TEXT NOT NULL)"
        )
        self.repo = OutboxRepository(OutboxPolicy(max_delivery_attempts=2, max_manual_replays=1))
        self.repo.initialize(self.db)
        self.now = 1000.0
        self.dispatcher = NotificationOutboxDispatcher(self.repo)
        self.sequence = 0

    def tearDown(self):
        self.db.close()

    def create_notification(self, *, role="operator", subject="operator-1", dedupe=None):
        self.sequence += 1
        incident_id = f"incident-{self.sequence}"
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO incidents VALUES (?, ?, ?)", (incident_id, TENANT, SITE))
        notification_id = self.repo.enqueue(
            self.db,
            incident_id=incident_id,
            tenant_id=TENANT,
            site_id=SITE,
            notification_type="incident.created",
            recipient_role=role,
            recipient_subject_id=subject,
            dedupe_key=dedupe or f"event-{self.sequence}",
            now=self.now,
        )
        self.db.commit()
        return incident_id, notification_id

    def test_central_outbox_commit_precedes_delivery(self):
        incident_id = "incident-atomic"
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO incidents VALUES (?, ?, ?)", (incident_id, TENANT, SITE))
        notification_id = self.repo.enqueue(
            self.db, incident_id=incident_id, tenant_id=TENANT, site_id=SITE,
            notification_type="incident.created", recipient_role="operator",
            recipient_subject_id="operator-1", dedupe_key="event-atomic-0001", now=self.now,
        )
        adapter = FakeNotificationAdapter()
        self.assertEqual(adapter.delivered, [])
        self.db.commit()
        result = self.dispatcher.dispatch_once(self.db, adapter, now=self.now)
        self.assertEqual(result["delivered"], 1)
        self.assertEqual(adapter.delivered, [notification_id])
        self.assertEqual(self.repo.history(self.db, incident_id, OPERATOR)[0]["status"], "delivered")

    def test_notification_retries_are_idempotent_and_ordered(self):
        first_incident, first_id = self.create_notification()
        second_incident, second_id = self.create_notification()
        # Duplicate enqueue keys return the original row rather than creating a second notification.
        self.db.execute("BEGIN IMMEDIATE")
        duplicate = self.repo.enqueue(
            self.db, incident_id=first_incident, tenant_id=TENANT, site_id=SITE,
            notification_type="incident.created", recipient_role="operator",
            recipient_subject_id="operator-1", dedupe_key="event-1", now=self.now,
        )
        self.db.commit()
        self.assertEqual(duplicate, first_id)
        claimed = self.repo.claim_due(self.db, now=self.now, limit=1)
        self.assertEqual([row["id"] for row in claimed], [first_id])
        stable_provider_key = claimed[0]["provider_idempotency_key"]
        self.assertEqual(self.repo.claim_due(self.db, now=self.now, limit=1), [])
        with self.assertRaises(OutboxConflictError):
            self.repo.record_result(
                self.db, first_id, claim_token="stale-claim", outcome="delivered", now=self.now,
            )
        self.repo.record_result(
            self.db, first_id, claim_token=claimed[0]["claim_token"], outcome="failed", now=self.now,
            error_code="provider_unavailable",
        )
        self.now += 2
        retry = self.repo.claim_due(self.db, now=self.now, limit=1)
        self.assertEqual([row["id"] for row in retry], [first_id])
        self.assertEqual(retry[0]["provider_idempotency_key"], stable_provider_key)
        self.repo.record_result(
            self.db, first_id, claim_token=retry[0]["claim_token"], outcome="delivered", now=self.now,
        )
        next_item = self.repo.claim_due(self.db, now=self.now, limit=1)
        self.assertEqual([row["id"] for row in next_item], [second_id])
        self.repo.record_result(
            self.db, second_id, claim_token=next_item[0]["claim_token"], outcome="delivered", now=self.now,
        )
        self.assertEqual(self.repo.history(self.db, second_incident, OPERATOR)[0]["status"], "delivered")

    def test_responder_delivery_is_role_and_site_scoped(self):
        incident_id, _ = self.create_notification(role="responder", subject="responder-1")
        self.assertEqual(len(self.repo.history(self.db, incident_id, RESPONDER)), 1)
        self.assertEqual(self.repo.history(self.db, incident_id, OTHER_RESPONDER), [])
        with self.assertRaises(OutboxAuthorizationError):
            self.repo.history(self.db, incident_id, OTHER_SITE)
        with self.assertRaises(OutboxAuthorizationError):
            self.repo.replay(
                self.db, 1, RESPONDER, reason_code="operator_review",
                idempotency_key="replay-scope-0001", now=self.now,
            )

    def test_dead_letter_and_replay_are_audited_and_bounded(self):
        repo = OutboxRepository(OutboxPolicy(max_delivery_attempts=1, max_manual_replays=1))
        repo.initialize(self.db)
        incident_id, notification_id = self.create_notification()
        adapter = FakeNotificationAdapter(("failed",))
        dispatcher = NotificationOutboxDispatcher(repo)
        result = dispatcher.dispatch_once(self.db, adapter, now=self.now)
        self.assertEqual(result["dead_letter"], 1)
        self.assertEqual(repo.history(self.db, incident_id, OPERATOR)[0]["status"], "dead_letter")
        replay = repo.replay(
            self.db, notification_id, OPERATOR, reason_code="provider_outage",
            idempotency_key="replay-outbox-0001", now=self.now,
        )
        self.assertTrue(replay["replayed"])
        repeated = repo.replay(
            self.db, notification_id, OPERATOR, reason_code="provider_outage",
            idempotency_key="replay-outbox-0001", now=self.now,
        )
        self.assertTrue(repeated["idempotent_replay"])
        dispatcher.dispatch_once(self.db, adapter, now=self.now)
        self.assertEqual(repo.history(self.db, incident_id, OPERATOR)[0]["status"], "dead_letter")
        with self.assertRaises(OutboxConflictError):
            repo.replay(
                self.db, notification_id, OPERATOR, reason_code="replay_limit_reached",
                idempotency_key="replay-outbox-0002", now=self.now,
            )
        actions = [row["action"] for row in repo.audit_history(self.db, incident_id, OPERATOR)]
        self.assertIn("enqueued", actions)
        self.assertIn("dead_lettered", actions)
        self.assertIn("replayed", actions)
        self.assertEqual(actions.count("replayed"), 1)


    def test_expired_claim_is_recovered_after_worker_crash(self):
        repo = OutboxRepository(OutboxPolicy(max_delivery_attempts=2, max_manual_replays=1, claim_lease_seconds=5))
        repo.initialize(self.db)
        _, notification_id = self.create_notification()
        first = repo.claim_due(self.db, now=self.now)
        self.now += 5
        second = repo.claim_due(self.db, now=self.now)
        self.assertEqual(second[0]["id"], notification_id)
        with self.assertRaises(OutboxConflictError):
            repo.record_result(
                self.db, notification_id, claim_token=first[0]["claim_token"],
                outcome="delivered", now=self.now,
            )
        repo.record_result(
            self.db, notification_id, claim_token=second[0]["claim_token"],
            outcome="delivered", now=self.now,
        )

    def test_outbox_rejects_cross_site_incident_metadata_and_dedupe_aliases(self):
        first_incident, _ = self.create_notification()
        second_incident = "incident-cross-site"
        self.db.execute("INSERT INTO incidents VALUES (?, ?, ?)", (second_incident, TENANT, "site-b"))
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        with self.assertRaises(OutboxAuthorizationError):
            self.repo.enqueue(
                self.db, incident_id=second_incident, tenant_id=TENANT, site_id=SITE,
                notification_type="incident.created", recipient_role="operator",
                recipient_subject_id="operator-1", dedupe_key="cross-site-key", now=self.now,
            )
        self.db.rollback()
        self.db.execute("BEGIN IMMEDIATE")
        with self.assertRaises(OutboxConflictError):
            self.repo.enqueue(
                self.db, incident_id=second_incident, tenant_id=TENANT, site_id="site-b",
                notification_type="incident.created", recipient_role="operator",
                recipient_subject_id="operator-1", dedupe_key="event-1", now=self.now,
            )
        self.db.rollback()
        self.assertEqual(self.repo.history(self.db, first_incident, OPERATOR)[0]["incident_id"], first_incident)

    def test_provider_failure_never_erases_incident_or_outbox_record(self):
        incident_id, notification_id = self.create_notification()

        class BrokenAdapter:
            def send(self, notification):
                raise RuntimeError("synthetic adapter outage")

        result = self.dispatcher.dispatch_once(self.db, BrokenAdapter(), now=self.now)
        self.assertEqual(result["unknown"], 1)
        self.assertIsNotNone(self.db.execute("SELECT id FROM incidents WHERE id=?", (incident_id,)).fetchone())
        row = self.db.execute(
            "SELECT id, status, last_error_code FROM notification_outbox WHERE id=?",
            (notification_id,),
        ).fetchone()
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["last_error_code"], "adapter_exception")


if __name__ == "__main__":
    unittest.main()
