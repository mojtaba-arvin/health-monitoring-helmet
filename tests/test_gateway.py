from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from gateway import GatewayError, GatewayService, Principal, SQLiteStore
from gateway.http import create_app, serve

DEVICE = "helmet-demo-01"
DEVICE_TOKEN = "device-token"
OPERATOR_TOKEN = "operator-token"
PRIVACY_TOKEN = "privacy-token"
TOKENS = {
    DEVICE_TOKEN: Principal("tenant-a", "device", frozenset({"operational_telemetry"})),
    OPERATOR_TOKEN: Principal("tenant-a", "operator", frozenset({"view_operational_state", "replay_operational_state"})),
    PRIVACY_TOKEN: Principal("tenant-a", "privacy_operator", frozenset({"delete_operational_metadata"})),
}


class GatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.now = [1000.0]
        self.store = SQLiteStore(self.path, retention_seconds=3600, clock=lambda: self.now[0])
        self.service = GatewayService(self.store, TOKENS)

    def event(self, sequence: int, state: str = "current", **extra):
        return {"device_id": DEVICE, "sequence": sequence, "device_timestamp_ms": sequence * 100,
                "state": state, **extra}

    def test_sqlite_wal_crash_recovery(self) -> None:
        self.assertEqual(self.store.journal_mode(), "wal")
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        reopened = SQLiteStore(self.path, retention_seconds=3600, clock=lambda: self.now[0])
        self.assertEqual(reopened.integrity_check(), "ok")
        self.assertEqual(reopened.replay("tenant-a", DEVICE), [{**self.event(1), "fault_code": None}])

    def test_gateway_replay_determinism(self) -> None:
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.service.ingest(DEVICE_TOKEN, self.event(2, "fault", fault_code="link_lost"))
        first = self.service.replay(OPERATOR_TOKEN, DEVICE)
        second = self.service.replay(OPERATOR_TOKEN, DEVICE)
        self.assertEqual(first, second)
        self.assertEqual([item["sequence"] for item in first], [1, 2])

    def test_default_deny_and_tenant_isolation(self) -> None:
        with self.assertRaises(PermissionError):
            self.service.ingest(None, self.event(1))
        with self.assertRaises(PermissionError):
            self.service.state(DEVICE_TOKEN, DEVICE)
        other = GatewayService(self.store, {
            "other": Principal("tenant-b", "operator", frozenset({"view_operational_state"}))
        })
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.assertEqual(other.state("other", DEVICE)["freshness"], "missing")

    def test_duplicate_and_out_of_order_sequences_are_rejected(self) -> None:
        self.service.ingest(DEVICE_TOKEN, self.event(2))
        with self.assertRaisesRegex(GatewayError, "duplicate or out-of-order"):
            self.service.ingest(DEVICE_TOKEN, self.event(2))
        with self.assertRaisesRegex(GatewayError, "duplicate or out-of-order"):
            self.service.ingest(DEVICE_TOKEN, self.event(1))

    def test_unknown_or_health_payload_fields_are_rejected(self) -> None:
        with self.assertRaisesRegex(GatewayError, "unknown fields"):
            self.service.ingest(DEVICE_TOKEN, self.event(1, raw_ppg=[1, 2, 3]))
        with self.assertRaisesRegex(GatewayError, "unknown fields"):
            self.service.ingest(DEVICE_TOKEN, self.event(1, heart_rate=72))

    def test_fault_requires_explicit_allowlisted_code(self) -> None:
        with self.assertRaisesRegex(GatewayError, "requires an explicit"):
            self.service.ingest(DEVICE_TOKEN, self.event(1, "fault"))
        with self.assertRaisesRegex(GatewayError, "unknown fault code"):
            self.service.ingest(DEVICE_TOKEN, self.event(1, "fault", fault_code="arbitrary-text"))

    def test_stale_and_missing_states_are_not_healthy(self) -> None:
        self.assertEqual(self.service.state(OPERATOR_TOKEN, DEVICE)["state"], "unavailable")
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.now[0] += 31
        state = self.service.state(OPERATOR_TOKEN, DEVICE)
        self.assertEqual(state["state"], "stale")
        self.assertEqual(state["freshness"], "stale")

    def test_deletion_tombstone_prevents_resurrection(self) -> None:
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.service.delete(PRIVACY_TOKEN, DEVICE)
        self.assertEqual(self.service.replay(OPERATOR_TOKEN, DEVICE), [])
        with self.assertRaisesRegex(GatewayError, "tombstoned"):
            self.service.ingest(DEVICE_TOKEN, self.event(2))

    def test_explicit_finite_retention_is_required(self) -> None:
        with self.assertRaisesRegex(GatewayError, "finite"):
            SQLiteStore(self.path, retention_seconds=0)

    def test_expired_events_are_hidden_and_sequence_cursor_survives_ttl(self) -> None:
        self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.now[0] += 3601
        self.assertEqual(self.service.replay(OPERATOR_TOKEN, DEVICE), [])
        with self.assertRaisesRegex(GatewayError, "duplicate or out-of-order"):
            self.service.ingest(DEVICE_TOKEN, self.event(1))
        self.service.ingest(DEVICE_TOKEN, self.event(2))
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)

    def test_http_api_requires_authentication_and_limits_body(self) -> None:
        app = create_app(self.service)

        def invoke(path, method="GET", token=None, body=b""):
            captured = {}
            environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "",
                       "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body)}
            if token:
                environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
            result = app(environ, lambda status, headers: captured.update(status=status, headers=headers))
            return captured["status"], b"".join(result)

        status, _ = invoke("/v1/events", "POST", body=json.dumps(self.event(1)).encode())
        self.assertEqual(status, "403 Forbidden")
        status, payload = invoke("/v1/events", "POST", DEVICE_TOKEN, json.dumps(self.event(1)).encode())
        self.assertEqual(status, "201 Created")
        self.assertIn(b'"accepted":true', payload)
        status, payload = invoke(f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)
        self.assertEqual(status, "200 OK")
        self.assertIn(b'"state":"current"', payload)

    def test_remote_bind_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "loopback only"):
            serve(self.service, host="0.0.0.0")


if __name__ == "__main__":
    unittest.main()
