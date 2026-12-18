from __future__ import annotations

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from dashboard.server import create_app
from gateway import GatewayService, Principal, SQLiteStore

ROOT = Path(__file__).resolve().parents[2]
M2_REPORT = ROOT / "evidence" / "runs" / "m2-firmware-renode-tier2" / "48824617469" / "report.json"
DEVICE = "renode-nrf52840dk-01"
DEVICE_TOKEN = "renode-device-token-" + "d" * 40
OPERATOR_TOKEN = "renode-operator-token-" + "o" * 40
OTHER_TENANT_TOKEN = "other-tenant-operator-token-" + "x" * 40


class RenodeGatewayDashboardE2ETests(unittest.TestCase):
    def test_renode_gateway_dashboard_replay(self) -> None:
        report = json.loads(M2_REPORT.read_text(encoding="utf-8"))
        self.assertEqual(report["kind"], "implementation-verification")
        self.assertEqual(report["conclusion"], "success")
        self.assertEqual(report["source_commit_sha"], report["source_pr"]["merge_commit_sha"])
        self.assertEqual(report["source_pr"]["number"], 475)
        self.assertTrue(any("No physical-board or hardware-in-the-loop validation" in item
                            for item in report["limits"]))
        renode = report["renode"]
        self.assertEqual(renode["vector_table_initial_sp"], "0x20040000")
        self.assertEqual(renode["vector_table_reset_vector"], "0x00000101")
        self.assertEqual(renode["cpu_sp_after_observation"], "0x2003ffd8")
        self.assertEqual(renode["cpu_pc_after_observation"], "0x434")
        self.assertEqual(renode["boot_counter_after_initialization"], 3)
        self.assertEqual(renode["boot_counter_after_observation"], 13)
        self.assertEqual(renode["boot_marker"], "RENODE_BOOT_OK")
        self.assertTrue(renode["boot_counter_increased"])
        self.assertGreater(renode["boot_counter_after_observation"], 2)

        with tempfile.TemporaryDirectory() as directory:
            now = [1000.0]
            store = SQLiteStore(
                Path(directory) / "gateway.sqlite3",
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
                clock=lambda: now[0],
            )
            service = GatewayService(store, {
                DEVICE_TOKEN: Principal("synthetic-renode", "device",
                                        frozenset({"operational_telemetry"}), frozenset({DEVICE})),
                OPERATOR_TOKEN: Principal("synthetic-renode", "operator",
                                          frozenset({"view_operational_state", "replay_operational_state"}),
                                          frozenset({DEVICE})),
                OTHER_TENANT_TOKEN: Principal("other-tenant", "operator",
                                              frozenset({"view_operational_state", "replay_operational_state"}),
                                              frozenset({DEVICE})),
            }, stale_after_seconds=30)
            app = create_app(service)

            def request(path: str, *, method: str = "GET", token: str | None = None,
                        payload: dict | None = None):
                body = json.dumps(payload).encode("utf-8") if payload is not None else b""
                captured = {}
                environ = {
                    "REQUEST_METHOD": method,
                    "PATH_INFO": path,
                    "QUERY_STRING": "",
                    "CONTENT_LENGTH": str(len(body)),
                    "CONTENT_TYPE": "application/json",
                    "REMOTE_ADDR": "127.0.0.1",
                    "wsgi.input": BytesIO(body),
                }
                if token:
                    environ["HTTP_AUTHORIZATION"] = "Bearer " + token
                response = app(environ, lambda status, headers: captured.update(
                    status=status, headers=dict(headers)))
                raw = b"".join(response)
                if captured["headers"].get("Content-Type", "").startswith("application/json"):
                    return captured["status"], json.loads(raw.decode("utf-8")), captured["headers"]
                return captured["status"], raw, captured["headers"]

            # The accepted Renode report is the source fixture. Only bounded operational
            # metadata crosses the gateway boundary; no physiological values are emitted.
            event = {
                "event_id": "renode-m2-event-1",
                "device_id": DEVICE,
                "sequence": 1,
                "device_timestamp_ms": 1000,
                "state": "current",
                "fault_code": None,
                "source_class": "synthetic",
                "human_data": False,
            }
            status, accepted, _ = request("/v1/events", method="POST",
                                          token=DEVICE_TOKEN, payload=event)
            self.assertEqual(status, "201 Created")
            self.assertTrue(accepted["accepted"])

            status, current, _ = request(f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)
            self.assertEqual(status, "200 OK")
            self.assertEqual(current["state"], "current")
            status, isolated, _ = request(f"/v1/devices/{DEVICE}/state", token=OTHER_TENANT_TOKEN)
            self.assertEqual(status, "200 OK")
            self.assertEqual(isolated["state"], "unavailable")

            now[0] += 31
            status, stale, _ = request(f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)
            self.assertEqual(status, "200 OK")
            self.assertEqual(stale["state"], "stale")
            self.assertEqual(stale["freshness"], "stale")

            fault_event = {**event, "event_id": "renode-m2-event-2",
                           "sequence": 2, "device_timestamp_ms": 2000,
                           "state": "fault", "fault_code": "link_lost"}
            status, accepted, _ = request("/v1/events", method="POST",
                                          token=DEVICE_TOKEN, payload=fault_event)
            self.assertEqual(status, "201 Created")
            self.assertTrue(accepted["accepted"])

            status, fault, _ = request(f"/v1/devices/{DEVICE}/state", token=OPERATOR_TOKEN)
            self.assertEqual(status, "200 OK")
            self.assertEqual(fault["state"], "fault")
            self.assertEqual(fault["fault_code"], "link_lost")

            status, replay, _ = request(f"/v1/devices/{DEVICE}/replay", token=OPERATOR_TOKEN)
            self.assertEqual(status, "200 OK")
            self.assertEqual([item["sequence"] for item in replay["events"]], [1, 2])
            self.assertEqual([item["state"] for item in replay["events"]], ["current", "fault"])

            status, page, headers = request("/")
            self.assertEqual(status, "200 OK")
            self.assertTrue(
                b"Device state" in page or "وضعیت نمونه دستگاه".encode("utf-8") in page
            )
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

            status, script, _ = request("/app.js")
            self.assertEqual(status, "200 OK")
            self.assertIn(b"loadReplay", script)
            self.assertIn(b"/v1/demo/replay", script)
            self.assertIn(b"unavailable", script)

            status, rejected, _ = request("/v1/events", method="POST",
                                          token=DEVICE_TOKEN,
                                          payload={**event, "raw_ppg": [1, 2, 3]})
            self.assertEqual(status, "400 Bad Request")
            self.assertIn("unknown fields", rejected["error"])


if __name__ == "__main__":
    unittest.main()
