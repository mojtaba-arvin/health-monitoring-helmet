from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from central.dead_letter import CentralDeadLetterQueue
from central.outbox import (
    FakeNotificationAdapter,
    NotificationOutboxDispatcher,
    OutboxConflictError,
    OutboxError,
    OutboxAuthorizationError,
    OutboxPolicy,
    OutboxPrincipal,
    OutboxRepository,
)
from gateway.http import create_app
from gateway.service import GatewayService, Principal
from gateway.store import (
    ConflictError,
    DeliveryPolicy,
    Event,
    GatewayError,
    QueueFullError,
    SQLiteStore,
)

TENANT = "synthetic-lab"
DEVICE = "bench-device-01"
OPERATOR_TOKEN = "operator-token-" + "o" * 40
DEVICE_TOKEN = "device-token-" + "d" * 40


def gateway_policy(**overrides):
    values = {
        "max_events": 2,
        "max_bytes": 8192,
        "reserved_priority_events": 1,
        "reserved_priority_bytes": 1024,
        "batch_max_events": 2,
        "retry_base_seconds": 2.0,
        "retry_max_seconds": 8.0,
        "jitter_ratio": 0.25,
    }
    values.update(overrides)
    return DeliveryPolicy(**values)


def gateway_event(sequence: int = 1) -> Event:
    return Event(
        event_id=f"event-{sequence}",
        device_id=DEVICE,
        sequence=sequence,
        device_timestamp_ms=sequence * 10,
        state="fault",
        fault_code="storage_fault",
        source_class="synthetic",
        human_data=False,
    )


class GatewayDeadLetterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = [1000.0]
        self.store = SQLiteStore(
            Path(self.temp.name) / "gateway.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
            delivery_policy=gateway_policy(),
        )
        self.service = GatewayService(self.store, {
            OPERATOR_TOKEN: Principal(
                TENANT, "operator",
                frozenset({"inspect_dead_letters", "replay_dead_letters"}),
                frozenset({DEVICE}),
                user_id="operator-1",
            ),
            DEVICE_TOKEN: Principal(
                TENANT, "device", frozenset({"operational_telemetry"}),
                frozenset({DEVICE}),
            ),
        })
        self.store.append(TENANT, gateway_event(), actor_role="device")
        self.store.apply_delivery_outcome(TENANT, set(), {}, {"event-1": "schema_rejected"})

    def tearDown(self):
        self.temp.cleanup()

    def test_invalid_messages_are_quarantined_without_losing_provenance(self):
        items = self.service.inspect_dead_letters(OPERATOR_TOKEN)["items"]
        self.assertEqual(items[0]["event_id"], "event-1")
        self.assertEqual(items[0]["sequence"], 1)
        original = self.store.replay(TENANT, DEVICE)
        self.assertEqual([(row["event_id"], row["sequence"]) for row in original], [("event-1", 1)])

    def test_dlq_payload_redaction_excludes_sensitive_fields(self):
        result = self.service.inspect_dead_letters(OPERATOR_TOKEN)
        serialized = json.dumps(result, sort_keys=True)
        for forbidden in ("canonical_json", "storage_fault", "fault_code", "physiological", "payload"):
            self.assertNotIn(forbidden, serialized)

    def test_dlq_inspection_and_replay_are_authorized_and_audited(self):
        self.service.inspect_dead_letters(OPERATOR_TOKEN)
        self.service.replay_dead_letter(
            OPERATOR_TOKEN, "event-1", reason_code="operator_review",
            idempotency_key="audit-replay-0001",
        )
        with sqlite3.connect(self.store.path) as db:
            actions = [row[0] for row in db.execute(
                "SELECT action FROM security_audit WHERE tenant_id=? ORDER BY id", (TENANT,)
            ).fetchall()]
        self.assertIn("dead_letter_inspect", actions)
        self.assertIn("dead_letter_replay", actions)
        with self.assertRaises(PermissionError):
            self.service.inspect_dead_letters(DEVICE_TOKEN)

    def test_replay_is_idempotent_and_preserves_original_event_id(self):
        first = self.service.replay_dead_letter(
            OPERATOR_TOKEN, "event-1", reason_code="operator_review",
            idempotency_key="replay-preserve-0001",
        )
        repeated = self.service.replay_dead_letter(
            OPERATOR_TOKEN, "event-1", reason_code="operator_review",
            idempotency_key="replay-preserve-0001",
        )
        self.assertTrue(first["replayed"])
        self.assertTrue(repeated["idempotent_replay"])
        batch = self.store.claim_delivery_batch(TENANT, jitter_value=0.5)
        self.assertEqual([row["event_id"] for row in batch], ["event-1"])

    def test_dlq_retention_and_capacity_are_bounded(self):
        self.assertEqual(self.store.delivery_metrics(TENANT)["quarantined"]["priority"]["events"], 1)
        self.store.append(TENANT, gateway_event(2), actor_role="device")
        with self.assertRaises(QueueFullError):
            self.store.append(TENANT, gateway_event(3), actor_role="device")
        self.now[0] += 61
        purged = self.store.purge_expired()
        self.assertGreaterEqual(purged["dead_letters"], 1)
        self.assertEqual(self.store.list_quarantined_delivery(TENANT, {DEVICE}), [])

    def test_gateway_dlq_inspection_is_scoped_audited_and_payload_free(self):
        result = self.service.inspect_dead_letters(OPERATOR_TOKEN)
        self.assertEqual(result["count"], 1)
        item = result["items"][0]
        self.assertEqual(item["event_id"], "event-1")
        self.assertEqual(item["device_id"], DEVICE)
        self.assertEqual(item["sequence"], 1)
        self.assertEqual(item["reason_code"], "schema_rejected")
        serialized = json.dumps(result, sort_keys=True)
        for forbidden in ("canonical_json", "storage_fault", "human_data", "fault_code"):
            self.assertNotIn(forbidden, serialized)

        with self.assertRaises(PermissionError):
            self.service.inspect_dead_letters(DEVICE_TOKEN)

        other = GatewayService(self.store, {
            OPERATOR_TOKEN: Principal(
                TENANT, "operator",
                frozenset({"inspect_dead_letters", "replay_dead_letters"}),
                frozenset({"other-device"}),
                user_id="operator-2",
            )
        })
        self.assertEqual(other.inspect_dead_letters(OPERATOR_TOKEN)["count"], 0)
        with self.assertRaises(GatewayError):
            other.replay_dead_letter(
                OPERATOR_TOKEN, "event-1", reason_code="operator_review",
                idempotency_key="replay-scope-0001",
            )

    def test_gateway_dlq_replay_preserves_event_identity_and_is_idempotent(self):
        first = self.service.replay_dead_letter(
            OPERATOR_TOKEN, "event-1", reason_code="operator_review",
            idempotency_key="replay-event-0001",
        )
        repeated = self.service.replay_dead_letter(
            OPERATOR_TOKEN, "event-1", reason_code="operator_review",
            idempotency_key="replay-event-0001",
        )
        self.assertTrue(first["replayed"])
        self.assertFalse(first["idempotent_replay"])
        self.assertTrue(repeated["idempotent_replay"])
        batch = self.store.claim_delivery_batch(TENANT, jitter_value=0.5)
        self.assertEqual([row["event_id"] for row in batch], ["event-1"])

    def test_gateway_dlq_manual_replays_are_bounded(self):
        for index in range(1, 4):
            result = self.service.replay_dead_letter(
                OPERATOR_TOKEN, "event-1", reason_code="operator_review",
                idempotency_key=f"replay-event-{index:04d}",
            )
            self.assertTrue(result["replayed"])
            self.store.apply_delivery_outcome(TENANT, set(), {}, {"event-1": "schema_rejected"})
        with self.assertRaises(ConflictError):
            self.service.replay_dead_letter(
                OPERATOR_TOKEN, "event-1", reason_code="operator_review",
                idempotency_key="replay-event-0004",
            )

    def test_gateway_dlq_retention_is_bounded_and_quarantine_uses_queue_capacity(self):
        self.assertEqual(self.store.delivery_metrics(TENANT)["quarantined"]["priority"]["events"], 1)
        self.store.append(TENANT, gateway_event(2), actor_role="device")
        with self.assertRaises(QueueFullError):
            self.store.append(TENANT, gateway_event(3), actor_role="device")
        self.now[0] += 61
        purged = self.store.purge_expired()
        self.assertGreaterEqual(purged["dead_letters"], 1)
        self.assertEqual(self.store.list_quarantined_delivery(TENANT, {DEVICE}), [])


class CentralDeadLetterTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE incidents (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, site_id TEXT NOT NULL)"
        )
        self.now = 1000.0
        self.repo = OutboxRepository(OutboxPolicy(
            max_delivery_attempts=1, max_manual_replays=1,
            max_entries=1, retention_seconds=10,
        ))
        self.repo.initialize(self.db)
        self.db.execute("INSERT INTO incidents VALUES (?, ?, ?)", ("incident-1", TENANT, "site-a"))
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        self.notification_id = self.repo.enqueue(
            self.db, incident_id="incident-1", tenant_id=TENANT, site_id="site-a",
            notification_type="incident.created", recipient_role="operator",
            recipient_subject_id="operator-1", dedupe_key="event-1", now=self.now,
        )
        self.db.commit()
        self.dispatcher = NotificationOutboxDispatcher(self.repo)
        self.operator = OutboxPrincipal(TENANT, frozenset({"site-a"}), frozenset({"operator"}), "operator-1")

    def tearDown(self):
        self.db.close()

    def test_central_dlq_inspection_is_metadata_only_and_audited(self):
        result = self.dispatcher.dispatch_once(
            self.db, FakeNotificationAdapter(("failed",)), now=self.now
        )
        self.assertEqual(result["dead_letter"], 1)
        rows = self.repo.history(self.db, "incident-1", self.operator, now=self.now)
        self.assertEqual(rows[0]["status"], "dead_letter")
        self.repo.record_dead_letter_inspection(self.db, rows, self.operator, now=self.now)
        actions = [row["action"] for row in self.repo.audit_history(self.db, "incident-1", self.operator)]
        self.assertIn("dead_lettered", actions)
        self.assertIn("inspected", actions)
        self.assertNotIn("payload", json.dumps(rows).lower())

    def test_central_dlq_replay_is_operator_scoped_idempotent_and_bounded(self):
        self.dispatcher.dispatch_once(self.db, FakeNotificationAdapter(("failed",)), now=self.now)
        replay = self.repo.replay(
            self.db, self.notification_id, self.operator,
            reason_code="operator_review", idempotency_key="central-replay-0001", now=self.now,
        )
        repeated = self.repo.replay(
            self.db, self.notification_id, self.operator,
            reason_code="operator_review", idempotency_key="central-replay-0001", now=self.now,
        )
        self.assertTrue(replay["replayed"])
        self.assertTrue(repeated["idempotent_replay"])
        with self.assertRaises(OutboxError):
            self.repo.replay(
                self.db, self.notification_id,
                OutboxPrincipal(TENANT, frozenset({"site-a"}), frozenset({"responder"}), "responder-1"),
                reason_code="operator_review", idempotency_key="central-replay-0002", now=self.now,
            )
        self.dispatcher.dispatch_once(self.db, FakeNotificationAdapter(("failed",)), now=self.now)
        with self.assertRaises(OutboxConflictError):
            self.repo.replay(
                self.db, self.notification_id, self.operator,
                reason_code="operator_review", idempotency_key="central-replay-0002", now=self.now,
            )

    def test_central_dlq_capacity_and_retention_are_bounded(self):
        self.db.execute("INSERT INTO incidents VALUES (?, ?, ?)", ("incident-2", TENANT, "site-a"))
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        with self.assertRaises(OutboxError):
            self.repo.enqueue(
                self.db, incident_id="incident-2", tenant_id=TENANT, site_id="site-a",
                notification_type="incident.created", recipient_role="operator",
                recipient_subject_id="operator-1", dedupe_key="event-2", now=self.now,
            )
        self.db.rollback()
        self.dispatcher.dispatch_once(self.db, FakeNotificationAdapter(("failed",)), now=self.now)
        expired = self.repo.history(self.db, "incident-1", self.operator, now=self.now + 11)
        self.assertEqual(expired, [])
        # Retention hides the outbox tombstone but never deletes append-only audit history.
        self.assertTrue(self.repo.audit_history(self.db, "incident-1", self.operator))
        responder = OutboxPrincipal(TENANT, frozenset({"site-a"}), frozenset({"responder"}), "responder-1")
        with self.assertRaises(OutboxAuthorizationError):
            self.repo.audit_history(self.db, "incident-1", responder)
        self.db.execute("BEGIN IMMEDIATE")
        self.repo.enqueue(
            self.db, incident_id="incident-2", tenant_id=TENANT, site_id="site-a",
            notification_type="incident.created", recipient_role="operator",
            recipient_subject_id="operator-1", dedupe_key="event-2", now=self.now + 11,
        )
        self.db.commit()

    def test_central_dead_letter_facade_filters_and_delegates(self):
        class Manager:
            class Principal:
                roles = frozenset({"operator"})

            def _principal(self, token):
                return self.Principal()

            def notification_history(self, token, incident_id):
                return [
                    {"id": 1, "status": "delivered"},
                    {"id": 2, "status": "dead_letter"},
                ]

            def replay_notification(self, token, incident_id, notification_id, **kwargs):
                return {"notification_id": notification_id, **kwargs}

        queue = CentralDeadLetterQueue(Manager())
        self.assertEqual(queue.inspect("operator-token", "incident-1"), [{"id": 2, "status": "dead_letter"}])
        result = queue.replay(
            "operator-token", "incident-1", 2,
            reason_code="operator_review", idempotency_key="central-replay-0001",
        )
        self.assertEqual(result["notification_id"], 2)


class GatewayDeadLetterHttpTests(unittest.TestCase):
    def test_canonical_gateway_dead_letter_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(
                Path(temp) / "gateway.sqlite3", retention_seconds=60,
                tombstone_retention_seconds=120, delivery_policy=gateway_policy(),
            )
            store.append(TENANT, gateway_event(), actor_role="device")
            store.apply_delivery_outcome(TENANT, set(), {}, {"event-1": "schema_rejected"})
            service = GatewayService(store, {
                OPERATOR_TOKEN: Principal(
                    TENANT, "operator",
                    frozenset({"inspect_dead_letters", "replay_dead_letters"}),
                    frozenset({DEVICE}), user_id="operator-1",
                )
            })
            app = create_app(service)

            def invoke(method, path, body=None, idempotency_key=None):
                raw = json.dumps(body or {}).encode("utf-8") if method == "POST" else b""
                environ = {
                    "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
                    "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)),
                    "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "127.0.0.1",
                    "HTTP_AUTHORIZATION": "Bearer " + OPERATOR_TOKEN,
                }
                if idempotency_key:
                    environ["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
                response = {}
                def start_response(status, headers):
                    response["status"] = int(status.split(" ", 1)[0])
                response["body"] = json.loads(b"".join(app(environ, start_response)))
                return response

            inspected = invoke("GET", "/api/v1/dead-letters")
            self.assertEqual(inspected["status"], 200)
            self.assertEqual(inspected["body"]["count"], 1)
            replayed = invoke(
                "POST", "/api/v1/dead-letters/event-1/replay",
                {"reason_code": "operator_review"}, "http-replay-0001",
            )
            self.assertEqual(replayed["status"], 202)
            self.assertTrue(replayed["body"]["replayed"])


if __name__ == "__main__":
    unittest.main()
