from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gateway.http import create_app
from api.cursors import CursorExpiredError
from gateway.service import GatewayService, Principal
from gateway.store import ConflictError, DeviceDeletedError, GatewayError, SQLiteStore

DEVICE = "bench-device-01"
OTHER_DEVICE = "bench-device-02"
OTHER_TENANT_TOKEN = "other-tenant-secret-" + "x" * 40
TENANT = "local-lab"
DEVICE_TOKEN = "device-secret-" + "d" * 40
OPERATOR_TOKEN = "operator-secret-" + "o" * 40
DELETE_TOKEN = "privacy-secret-" + "p" * 40


def event(sequence: int, *, event_id: str | None = None, state: str = "current",
          fault_code: str | None = None) -> dict:
    return {
        "event_id": event_id or f"event-{sequence}",
        "device_id": DEVICE,
        "sequence": sequence,
        "device_timestamp_ms": sequence * 10,
        "state": state,
        "fault_code": fault_code,
        "source_class": "synthetic",
        "human_data": False,
    }


def make_service(path: Path, now: list[float], *, stale_after_seconds: int | None = None):
    store = SQLiteStore(
        path, retention_seconds=60, tombstone_retention_seconds=120,
        clock=lambda: now[0],
    )
    tokens = {
        DEVICE_TOKEN: Principal(TENANT, "device", frozenset({"operational_telemetry"}),
                               frozenset({DEVICE})),
        OPERATOR_TOKEN: Principal(TENANT, "operator",
                                  frozenset({"view_operational_state", "replay_operational_state"}),
                                  frozenset({DEVICE})),
        DELETE_TOKEN: Principal(TENANT, "privacy_operator",
                                frozenset({"delete_operational_metadata"}), frozenset({DEVICE})),
        OTHER_TENANT_TOKEN: Principal("other-tenant", "operator",
                                      frozenset({"view_operational_state", "replay_operational_state"}),
                                      frozenset({DEVICE})),
    }
    return store, GatewayService(store, tokens, stale_after_seconds=stale_after_seconds)


def request(app, method: str, path: str, *, token: str | None = None, body: dict | None = None,
            raw_body: bytes | None = None, content_type: str = "application/json",
            client_ip: str = "127.0.0.1"):
    raw = raw_body if raw_body is not None else (b"" if body is None else json.dumps(body).encode("utf-8"))
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path.split("?", 1)[0],
        "QUERY_STRING": path.split("?", 1)[1] if "?" in path else "",
        "CONTENT_TYPE": content_type,
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
        "REMOTE_ADDR": client_ip,
    }
    if token:
        environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    response = {}

    def start_response(status, headers):
        response["status"] = int(status.split(" ", 1)[0])
        response["headers"] = dict(headers)

    payload = b"".join(app(environ, start_response))
    response["body"] = json.loads(payload)
    return response["status"], response["body"]


class GatewayStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.now = [1000.0]
        self.store, self.service = make_service(self.path, self.now)

    def tearDown(self):
        self.temp.cleanup()

    def test_sqlite_wal_crash_recovery(self):
        crash_path = self.path.parent / "abrupt-exit.sqlite3"
        script = "\n".join([
            "import os, sys",
            "from gateway.store import Event, SQLiteStore",
            "store = SQLiteStore(sys.argv[1], retention_seconds=60, tombstone_retention_seconds=120)",
            "event = Event('event-1', 'bench-device-01', 1, 10, 'current', None, 'synthetic', False)",
            "store.append('local-lab', event, actor_role='device')",
            "os._exit(0)",
        ])
        subprocess.run(
            [sys.executable, "-c", script, str(crash_path)],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
        )
        reopened = SQLiteStore(
            crash_path, retention_seconds=60, tombstone_retention_seconds=120,
        )
        self.assertEqual(reopened.journal_mode(), "wal")
        self.assertEqual(reopened.integrity_check(), "ok")
        replay = reopened.replay("local-lab", DEVICE)
        self.assertEqual(len(replay), 1)
        self.assertEqual(replay[0]["event_id"], "event-1")
        self.assertEqual(replay[0]["sequence"], 1)
        self.assertEqual(replay[0]["source_class"], "synthetic")
        self.assertIs(replay[0]["human_data"], False)

    def test_event_integers_fit_sqlite_signed_range(self):
        maximum = (1 << 63) - 1
        with self.assertRaises(GatewayError):
            self.service.validate_event({**event(1), "sequence": maximum + 1})
        with self.assertRaises(GatewayError):
            self.service.validate_event({**event(1), "device_timestamp_ms": maximum + 1})

    def test_canonical_replay_cursor_is_snapshot_stable_under_new_events(self):
        self.service.ingest(DEVICE_TOKEN, event(1))
        self.service.ingest(DEVICE_TOKEN, event(2))
        app = create_app(self.service)

        status, first = request(
            app, "GET", f"/api/v1/devices/{DEVICE}/replay?limit=1", token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([row["sequence"] for row in first["events"]], [1])
        self.assertIsInstance(first["next_cursor"], str)

        self.service.ingest(DEVICE_TOKEN, event(3))
        status, second = request(
            app, "GET",
            f"/api/v1/devices/{DEVICE}/replay?cursor={first['next_cursor']}&limit=1",
            token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([row["sequence"] for row in second["events"]], [2])
        self.assertIsNone(second["next_cursor"])

        status, fresh = request(
            app, "GET", f"/api/v1/devices/{DEVICE}/replay?limit=10", token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([row["sequence"] for row in fresh["events"]], [1, 2, 3])

    def test_replay_cursor_expires_when_retention_prunes_required_events(self):
        self.service.ingest(DEVICE_TOKEN, event(1))
        self.service.ingest(DEVICE_TOKEN, event(2))
        short_retention_store = SQLiteStore(
            self.path,
            retention_seconds=10,
            tombstone_retention_seconds=20,
            clock=lambda: self.now[0],
        )
        snapshot = short_retention_store.latest_event_sequence(TENANT, DEVICE)
        page, has_more = short_retention_store.replay_page(
            TENANT, DEVICE, after_sequence=0, snapshot_sequence=snapshot, limit=1,
        )
        self.assertEqual([item["sequence"] for item in page], [1])
        self.assertTrue(has_more)

        self.now[0] += 11
        self.assertEqual(short_retention_store.latest_event_sequence(TENANT, DEVICE), 2)
        with self.assertRaises(CursorExpiredError):
            short_retention_store.replay_page(
                TENANT, DEVICE, after_sequence=1, snapshot_sequence=2, limit=1,
            )

    def test_gateway_replay_determinism(self):
        first = self.service.validate_event(event(1))
        second = self.service.validate_event(event(2))
        self.store.append(TENANT, first, actor_role="device")
        self.store.append(TENANT, second, actor_role="device")
        before = self.store.replay(TENANT, DEVICE)
        self.assertEqual([row["sequence"] for row in before], [1, 2])
        self.assertEqual(before, self.store.replay(TENANT, DEVICE))

    def test_identical_event_retry_is_idempotent_and_conflicting_reuse_fails(self):
        item = self.service.validate_event(event(1))
        first, duplicate = self.store.append(TENANT, item, actor_role="device")
        second, replayed = self.store.append(TENANT, item, actor_role="device")
        self.assertFalse(duplicate)
        self.assertTrue(replayed)
        self.assertEqual(first["received_at"], second["received_at"])
        conflict = self.service.validate_event(event(1, state="fault", fault_code="link_lost"))
        with self.assertRaises(ConflictError):
            self.store.append(TENANT, conflict, actor_role="device")

    def test_non_increasing_device_sequence_is_rejected(self):
        self.store.append(TENANT, self.service.validate_event(event(3)), actor_role="device")
        with self.assertRaises(ConflictError):
            self.store.append(TENANT, self.service.validate_event(event(2)), actor_role="device")

    def test_expired_cursor_is_replaced_by_bounded_tombstone(self):
        self.store.append(TENANT, self.service.validate_event(event(1)), actor_role="device")
        self.now[0] += 61
        self.store.purge_expired()
        self.assertIsNone(self.store.latest(TENANT, DEVICE, stale_after_seconds=None))
        with self.assertRaises(DeviceDeletedError):
            self.store.append(TENANT, self.service.validate_event(event(2)), actor_role="device")
        self.now[0] += 121
        self.store.purge_expired()
        _, duplicate = self.store.append(TENANT, self.service.validate_event(event(1)), actor_role="device")
        self.assertFalse(duplicate)

    def test_deletion_is_atomic_idempotent_and_tombstoned(self):
        self.store.append(TENANT, self.service.validate_event(event(1)), actor_role="device")
        result = self.store.delete_device(TENANT, DEVICE, actor_role="privacy_operator")
        self.assertEqual(result["deleted_events"], 1)
        self.assertTrue(self.store.delete_device(TENANT, DEVICE, actor_role="privacy_operator")["already_deleted"])
        with self.assertRaises(DeviceDeletedError):
            self.store.append(TENANT, self.service.validate_event(event(2)), actor_role="device")

    def test_ttl_configuration_is_explicit_and_ordered(self):
        with self.assertRaises(GatewayError):
            SQLiteStore(self.path, retention_seconds=0, tombstone_retention_seconds=1)
        with self.assertRaises(GatewayError):
            SQLiteStore(self.path, retention_seconds=60, tombstone_retention_seconds=30)

    def test_nonempty_legacy_database_fails_closed(self):
        legacy = Path(self.temp.name) / "legacy.sqlite3"
        db = sqlite3.connect(legacy)
        db.execute("""CREATE TABLE events (
            tenant_id TEXT, device_id TEXT, sequence INTEGER,
            device_timestamp_ms INTEGER, received_at REAL, state TEXT, fault_code TEXT
        )""")
        db.execute("INSERT INTO events VALUES ('t','d',1,1,1.0,'current',NULL)")
        db.commit()
        db.close()
        with self.assertRaisesRegex(GatewayError, "legacy gateway database"):
            SQLiteStore(legacy, retention_seconds=60, tombstone_retention_seconds=120)


class GatewayApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = [1000.0]
        self.store, self.service = make_service(
            Path(self.temp.name) / "api.sqlite3", self.now, stale_after_seconds=5
        )
        self.app = create_app(self.service, rate_limit_per_minute=50, clock=lambda: self.now[0])

    def tearDown(self):
        self.temp.cleanup()

    def test_health_is_non_sensitive_and_reports_wal(self):
        status, body = request(self.app, "GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok", "storage": "sqlite-wal"})

    def test_device_rate_limit_is_global_across_source_ips_and_tokens(self):
        second_device_token = "second-device-secret-" + "s" * 40
        self.service._tokens[second_device_token] = self.service._tokens[DEVICE_TOKEN]
        app = create_app(self.service, rate_limit_per_minute=1, clock=lambda: self.now[0])

        status, _ = request(
            app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1),
            client_ip="192.0.2.10",
        )
        self.assertEqual(status, 201)

        status, body = request(
            app, "POST", "/v1/events", token=second_device_token, body=event(2),
            client_ip="198.51.100.20",
        )
        self.assertEqual(status, 429)
        self.assertEqual(body["error"], "rate_limit_exceeded")

    def test_commit_ack_and_idempotent_http_retry(self):
        status, accepted = request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        self.assertEqual(status, 201)
        self.assertEqual(accepted["ack"], "durable-commit")
        self.assertLessEqual(accepted["received_at"], accepted["commit_marker_at"])
        self.assertLessEqual(accepted["commit_marker_at"], accepted["acknowledged_at"])
        status, retry = request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        self.assertEqual(status, 200)
        self.assertTrue(retry["duplicate"])

    def test_read_replay_and_role_resource_scope(self):
        request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        status, replay = request(self.app, "GET", f"/v1/devices/{DEVICE}/replay", token=OPERATOR_TOKEN)
        self.assertEqual(status, 200)
        self.assertEqual([row["sequence"] for row in replay["events"]], [1])
        status, _ = request(self.app, "GET", f"/v1/devices/{OTHER_DEVICE}/state", token=OPERATOR_TOKEN)
        self.assertEqual(status, 403)
        status, isolated = request(self.app, "GET", f"/v1/devices/{DEVICE}/state", token=OTHER_TENANT_TOKEN)
        self.assertEqual(status, 200)
        self.assertEqual(isolated["freshness"], "missing")
        status, _ = request(self.app, "POST", "/v1/events", token=OPERATOR_TOKEN, body=event(2))
        self.assertEqual(status, 403)

    def test_human_data_and_unallowlisted_payloads_fail_closed(self):
        invalid = event(1)
        invalid["human_data"] = True
        self.assertEqual(request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=invalid)[0], 403)
        invalid = event(1)
        invalid["raw_ppg"] = [1, 2, 3]
        self.assertEqual(request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=invalid)[0], 400)

    def test_fault_missing_and_stale_states_are_distinct(self):
        missing = request(self.app, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)[1]
        self.assertEqual(missing["freshness"], "missing")
        invalid = event(1, state="fault")
        self.assertEqual(request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=invalid)[0], 400)
        request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        state = request(self.app, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)[1]
        self.assertEqual((state["state"], state["freshness"]), ("current", "current"))
        self.now[0] += 6
        state = request(self.app, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)[1]
        self.assertEqual((state["state"], state["freshness"]), ("stale", "stale"))

    def test_freshness_is_unknown_without_explicit_threshold(self):
        store, service = make_service(
            Path(self.temp.name) / "unknown-freshness.sqlite3", self.now,
            stale_after_seconds=None,
        )
        app = create_app(service, rate_limit_per_minute=50, clock=lambda: self.now[0])
        request(app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        status, state = request(app, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)
        self.assertEqual(status, 200)
        self.assertEqual(state["state"], "current")
        self.assertEqual(state["freshness"], "unknown")

    def test_delete_is_privacy_role_scoped(self):
        request(self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1))
        self.assertEqual(request(self.app, "DELETE", f"/v1/devices/{DEVICE}", token=OPERATOR_TOKEN)[0], 403)
        status, result = request(self.app, "DELETE", f"/v1/devices/{DEVICE}", token=DELETE_TOKEN)
        self.assertEqual(status, 200)
        self.assertEqual(result["deleted_events"], 1)

    def test_http_rejects_wrong_content_type_duplicate_keys_and_oversized_body(self):
        status, _ = request(
            self.app, "POST", "/v1/events", token=DEVICE_TOKEN,
            body=event(1), content_type="text/plain",
        )
        self.assertEqual(status, 400)
        duplicate_keys = b'{"event_id":"first","event_id":"second"}'
        status, _ = request(
            self.app, "POST", "/v1/events", token=DEVICE_TOKEN, raw_body=duplicate_keys,
        )
        self.assertEqual(status, 400)
        status, _ = request(
            self.app, "POST", "/v1/events", token=DEVICE_TOKEN, raw_body=b"x" * 4097,
        )
        self.assertEqual(status, 400)

    def test_storage_write_failure_never_returns_success_ack(self):
        def fail_append(*args, **kwargs):
            raise sqlite3.OperationalError("simulated disk I/O failure")
        self.store.append = fail_append
        status, body = request(
            self.app, "POST", "/v1/events", token=DEVICE_TOKEN, body=event(1),
        )
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "storage_unavailable")

    def test_rate_limit_windows_are_shared_between_store_instances(self):
        keys = [("global-device", f"{TENANT}:{DEVICE}", 0)]
        self.assertTrue(self.store.consume_rate_limit(keys, 1))
        second_store = SQLiteStore(
            Path(self.store.path),
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
        )
        self.assertFalse(second_store.consume_rate_limit(keys, 1))

    def test_rate_limit_is_bounded(self):
        limited = create_app(self.service, rate_limit_per_minute=1, clock=lambda: self.now[0])
        self.assertEqual(request(limited, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)[0], 200)
        self.assertEqual(request(limited, "GET", f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)[0], 429)


if __name__ == "__main__":
    unittest.main()
