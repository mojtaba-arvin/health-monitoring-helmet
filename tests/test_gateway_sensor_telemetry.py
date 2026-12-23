from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from api.cursors import CursorExpiredError
from gateway.http import create_app
from gateway.service import GatewayService, Principal
from gateway.store import DeviceDeletedError, SQLiteStore

DEVICE = "bench-device-01"
TENANT = "synthetic-lab"
DEVICE_TOKEN = "device-secret-" + "d" * 40
OPERATOR_TOKEN = "operator-secret-" + "o" * 40
OTHER_DEVICE_TOKEN = "other-device-secret-" + "x" * 40
UNSCOPED_DEVICE_TOKEN = "unscoped-device-secret-" + "u" * 40


def window(sequence: int = 1, *, event_id: str | None = None, value: int = 100,
           source_class: str = "synthetic", method: str = "simulation",
           human_data: bool = False) -> dict:
    return {
        "schema_version": 1,
        "event_id": event_id or f"sensor-window-{sequence}",
        "device_id": DEVICE,
        "boot_id": "boot-session-01",
        "sequence": sequence,
        "captured_at_ms": sequence * 100 + 10,
        "profile": {
            "profile_id": "demo-helmet-profile",
            "revision": 1,
            "sha256": "a" * 64,
        },
        "driver": {"driver_id": "driver.max86141", "version": "1.0.0"},
        "configuration_id": 1,
        "calibration_id": None,
        "modality": "ppg",
        "source_class": source_class,
        "human_data": human_data,
        "quality": {"state": "valid", "reason": None},
        "provenance": {
            "source_id": "generator-v1",
            "source_version": "1.0.0",
            "method": method,
            "artifact_sha256": "b" * 64,
            "reference": "bench:non-human-demo-001" if source_class == "non_human_bench" else "fixture:synthetic-demo-001",
        },
        "channels": [{
            "channel_id": "ppg-ir",
            "unit": "adc_count",
            "samples": [
                {"sequence": sequence * 2 - 1, "timestamp_ms": sequence * 100, "value": value},
                {"sequence": sequence * 2, "timestamp_ms": sequence * 100 + 10, "value": value + 2},
            ],
        }],
    }


def request(app, method: str, path: str, *, token: str | None = None,
            body: dict | None = None, raw_body: bytes | None = None):
    raw = raw_body if raw_body is not None else (b"" if body is None else json.dumps(body).encode("utf-8"))
    route, _, query = path.partition("?")
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": route,
        "QUERY_STRING": query,
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
        "REMOTE_ADDR": "127.0.0.1",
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


class SensorTelemetryGatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway.sqlite3"
        self.now = [1000.0]
        self.store = SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
        )
        tokens = {
            DEVICE_TOKEN: Principal(
                TENANT, "device", frozenset({"operational_telemetry"}), frozenset({DEVICE}),
                frozenset({"demo-helmet-profile"}),
            ),
            OPERATOR_TOKEN: Principal(
                TENANT, "operator",
                frozenset({"view_operational_state", "replay_operational_state"}),
                frozenset({DEVICE}),
            ),
            OTHER_DEVICE_TOKEN: Principal(
                TENANT, "device", frozenset({"operational_telemetry"}), frozenset({"other-device"}),
                frozenset({"demo-helmet-profile"}),
            ),
            UNSCOPED_DEVICE_TOKEN: Principal(
                TENANT, "device", frozenset({"operational_telemetry"}), frozenset({DEVICE})
            ),
        }
        self.service = GatewayService(self.store, tokens)
        self.app = create_app(self.service, rate_limit_per_minute=100, clock=lambda: self.now[0])

    def tearDown(self):
        self.temp.cleanup()

    def test_synthetic_window_is_durably_ingested_and_replayed(self):
        status, accepted = request(
            self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window()
        )
        self.assertEqual(status, 201)
        self.assertEqual(accepted["ack"], "durable-commit")
        self.assertEqual(accepted["sample_count"], 2)
        self.assertLessEqual(accepted["received_at"], accepted["commit_marker_at"])
        self.assertLessEqual(accepted["commit_marker_at"], accepted["acknowledged_at"])
        status, replay = request(
            self.app, "GET",
            "/v1/devices/bench-device-01/sensor-replay?boot_id=boot-session-01&after_sequence=0&limit=10",
            token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual(replay["ordering"], "boot-sequence-ascending")
        self.assertEqual([item["sequence"] for item in replay["windows"]], [1])
        self.assertEqual(replay["windows"][0]["channels"][0]["samples"][1]["value"], 102)

    def test_canonical_sensor_replay_cursor_is_snapshot_stable(self):
        for sequence in (1, 2):
            status, _ = request(
                self.app, "POST", "/v1/sensor-windows",
                token=DEVICE_TOKEN, body=window(sequence),
            )
            self.assertEqual(status, 201)

        status, first = request(
            self.app, "GET",
            "/api/v1/devices/bench-device-01/sensor-replay?boot_id=boot-session-01&limit=1",
            token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([item["sequence"] for item in first["windows"]], [1])
        self.assertIsInstance(first["next_cursor"], str)

        status, _ = request(
            self.app, "POST", "/v1/sensor-windows",
            token=DEVICE_TOKEN, body=window(3),
        )
        self.assertEqual(status, 201)

        status, second = request(
            self.app, "GET",
            f"/api/v1/devices/bench-device-01/sensor-replay?boot_id=boot-session-01&cursor={first['next_cursor']}&limit=1",
            token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([item["sequence"] for item in second["windows"]], [2])
        self.assertIsNone(second["next_cursor"])

        status, fresh = request(
            self.app, "GET",
            "/api/v1/devices/bench-device-01/sensor-replay?boot_id=boot-session-01&limit=10",
            token=OPERATOR_TOKEN,
        )
        self.assertEqual(status, 200)
        self.assertEqual([item["sequence"] for item in fresh["windows"]], [1, 2, 3])

    def test_sensor_replay_cursor_expires_when_retention_prunes_windows(self):
        for sequence in (1, 2):
            self.service.ingest_sensor_window(DEVICE_TOKEN, window(sequence))
        short_retention_store = SQLiteStore(
            self.path,
            retention_seconds=10,
            tombstone_retention_seconds=20,
            clock=lambda: self.now[0],
        )
        snapshot = short_retention_store.latest_sensor_sequence(
            TENANT, DEVICE, "boot-session-01",
        )
        page, has_more = short_retention_store.replay_sensor_windows_page(
            TENANT, DEVICE, "boot-session-01",
            after_sequence=0, snapshot_sequence=snapshot, limit=1,
        )
        self.assertEqual([item["sequence"] for item in page], [1])
        self.assertTrue(has_more)

        self.now[0] += 11
        self.assertEqual(
            short_retention_store.latest_sensor_sequence(TENANT, DEVICE, "boot-session-01"),
            2,
        )
        with self.assertRaises(CursorExpiredError):
            short_retention_store.replay_sensor_windows_page(
                TENANT, DEVICE, "boot-session-01",
                after_sequence=1, snapshot_sequence=2, limit=1,
            )

    def test_identical_retry_is_idempotent_and_conflicting_reuse_fails(self):
        first = window()
        status, accepted = request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=first)
        self.assertEqual(status, 201)
        status, duplicate = request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=first)
        self.assertEqual(status, 200)
        self.assertTrue(duplicate["duplicate"])
        conflict = window(value=999)
        status, result = request(
            self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN,
            body={**conflict, "event_id": first["event_id"]},
        )
        self.assertEqual(status, 409)
        self.assertEqual(result["error"], "sensor event_id was already committed with different content")

    def test_sequence_regression_and_duplicate_sequence_are_rejected(self):
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window(2))[0], 201)
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window(1))[0], 409)
        duplicate_sequence = window(2, event_id="different-event")
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=duplicate_sequence)[0], 409)

    def test_non_human_bench_capture_requires_explicit_provenance(self):
        item = window(source_class="non_human_bench", method="bench_capture")
        status, result = request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)
        self.assertEqual(status, 201)
        self.assertEqual(result["ack"], "durable-commit")

    def test_human_unknown_and_misclassified_sources_fail_closed(self):
        item = window(human_data=True)
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 403)
        item = window()
        item["source_class"] = "unknown"
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 403)
        item = window()
        item["source_class"] = ["synthetic"]
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 403)
        item = window(source_class="non_human_bench", method="simulation")
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)

    def test_unknown_fields_invalid_units_and_non_finite_samples_fail(self):
        item = window()
        item["raw_patient_id"] = "not-allowed"
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["channels"][0]["unit"] = "spo2_percent"
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["channels"][0]["samples"][0]["value"] = float("nan")
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)

    def test_profile_driver_and_quality_provenance_are_required(self):
        item = window()
        item["profile"]["sha256"] = "invalid"
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["quality"] = {"state": "invalid", "reason": None}
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["quality"] = {"state": "invalid", "reason": "invalid signal"}
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["driver"]["version"] = ""
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)

    def test_sample_order_and_window_sample_limit_are_enforced(self):
        item = window()
        item["channels"][0]["samples"][1]["sequence"] = 1
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)
        item = window()
        item["channels"][0]["samples"] = [
            {"sequence": n + 1, "timestamp_ms": 110, "value": n}
            for n in range(513)
        ]
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=item)[0], 400)

    def test_wrong_role_device_scope_and_profile_scope_are_rejected(self):
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=OPERATOR_TOKEN, body=window())[0], 403)
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=OTHER_DEVICE_TOKEN, body=window())[0], 403)
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=UNSCOPED_DEVICE_TOKEN, body=window())[0], 403)

    def test_delete_removes_sensor_windows_and_tombstones_device(self):
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window())[0], 201)
        deleted = self.store.delete_device(TENANT, DEVICE, actor_role="privacy_operator")
        self.assertEqual(deleted["deleted_sensor_windows"], 1)
        self.assertEqual(
            request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window(2))[0],
            410,
        )

    def test_retention_purges_windows_and_leaves_tombstone(self):
        self.assertEqual(request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window())[0], 201)
        self.now[0] += 61
        result = self.store.purge_expired()
        self.assertEqual(result["sensor_windows"], 1)
        with self.assertRaises(DeviceDeletedError):
            self.service.ingest_sensor_window(DEVICE_TOKEN, window(2))

    def test_storage_failure_never_returns_durable_ack(self):
        def fail(*args, **kwargs):
            raise sqlite3.OperationalError("simulated storage failure")
        self.store.append_sensor_window = fail
        status, body = request(self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN, body=window())
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "storage_unavailable")

    def test_sensor_window_body_limit_is_bounded(self):
        status, body = request(
            self.app, "POST", "/v1/sensor-windows", token=DEVICE_TOKEN,
            raw_body=b" " * 65_537,
        )
        self.assertEqual(status, 400)
        self.assertIn("size limit", body["error"])

    def test_schema_v7_migrates_additive_sensor_window_tables(self):
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE sensor_windows")
            db.execute("DROP TABLE sensor_device_cursors")
            db.execute("PRAGMA user_version=7")
        SQLiteStore(
            self.path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now[0],
        )
        with sqlite3.connect(self.path) as db:
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            journal_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
            tables = {
                row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        self.assertEqual(version, 12)
        self.assertIn("sensor_windows", tables)
        self.assertIn("sensor_device_cursors", tables)
        self.assertEqual(journal_mode, "wal")


if __name__ == "__main__":
    unittest.main()
