from __future__ import annotations

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from dashboard.server import create_app
from gateway.diagnostics import build_device_diagnostics
from gateway.device_registry import DeviceRegistry
from gateway.service import GatewayService, Principal
from gateway.store import Event, SQLiteStore

TOKEN = "diagnostics-operator-" + "x" * 40


def enrolled(registry, tenant="tenant-a", device_id="helmet-001"):
    return registry.enroll_device(
        tenant,
        device_id,
        actor_id="test-operator",
        board={"vendor": "Acme", "model": "Helmet-Board"},
        components=[
            {
                "component_id": "imu-001",
                "role": "imu",
                "driver_id": "imu-driver",
                "driver_version": "1.2.3",
                "installed": True,
            }
        ],
        firmware_version="0.2.0",
    )


class DeviceDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store_path = root / "gateway.sqlite3"
        self.store = SQLiteStore(
            self.store_path,
            retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        self.registry = DeviceRegistry(root / "devices.sqlite3")
        self.record = enrolled(self.registry)
        principal = Principal(
            "tenant-a",
            "operator",
            frozenset({"view_device_inventory", "view_device_diagnostics"}),
            frozenset({"helmet-001"}),
        )
        self.service = GatewayService(self.store, {TOKEN: principal})
        self.app = create_app(self.service, device_registry=self.registry)

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, path, token=TOKEN):
        captured = {}
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_LENGTH": "0",
            "REMOTE_ADDR": "127.0.0.1",
            "wsgi.input": BytesIO(),
        }
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        body = self.app(environ, lambda status, headers: captured.update(
            status=status, headers=dict(headers)
        ))
        return captured["status"], b"".join(body), captured["headers"]

    def test_diagnostics_projection_keeps_unknown_evidence_explicit(self):
        report = build_device_diagnostics(self.record)
        self.assertEqual(report["device"]["device_instance_id"], "helmet-001")
        self.assertEqual(report["components"][0]["communication"], "NOT_OBSERVED")
        self.assertEqual(report["components"][0]["self_test"], "NOT_RUN")
        self.assertEqual(report["components"][0]["calibration"], "NOT_RECORDED")
        self.assertEqual(report["components"][0]["fault_observation"], "NOT_AVAILABLE")
        self.assertEqual(report["maintenance"]["status"], "NOT_ASSESSED")
        self.assertEqual(report["evidence_boundary"]["physical_acceptance"], "NOT_ESTABLISHED")
        serialized = json.dumps(report)
        self.assertNotIn("location", serialized)
        self.assertNotIn("created_by", serialized)
        self.assertNotIn("raw_samples", serialized)

    def test_device_diagnostics_preserve_fault_codes(self):
        self.store.append(
            "tenant-a",
            Event(
                event_id="fault-event-1",
                device_id="helmet-001",
                sequence=1,
                device_timestamp_ms=1234,
                state="fault",
                fault_code="link_lost",
                source_class="synthetic",
                human_data=False,
            ),
            actor_role="device",
        )
        events = self.store.recent_events("tenant-a", "helmet-001", limit=100)
        report = build_device_diagnostics(self.record, events=events)
        self.assertEqual(report["fault_history"][0]["fault_code"], "link_lost")
        self.assertEqual(report["fault_history"][0]["sequence"], 1)

    def test_diagnostic_commands_are_scoped_and_audited(self):
        self.store.append(
            "tenant-a",
            Event(
                event_id="fault-event-1",
                device_id="helmet-001",
                sequence=1,
                device_timestamp_ms=1234,
                state="fault",
                fault_code="link_lost",
                source_class="synthetic",
                human_data=False,
            ),
            actor_role="device",
        )
        before = self.registry.get_device("tenant-a", "helmet-001")
        status, body, headers = self.invoke("/v1/devices/helmet-001/diagnostics")
        self.assertEqual(status, "200 OK")
        self.assertEqual(headers["Cache-Control"], "no-store")
        report = json.loads(body)["diagnostics"]
        self.assertEqual(report["device"]["revision"], before["revision"])
        self.assertEqual(report["fault_history"][0]["fault_code"], "link_lost")
        after = self.registry.get_device("tenant-a", "helmet-001")
        self.assertEqual(after, before)
        rows = self.store.list_security_audit("tenant-a")
        row = next(item for item in rows if item["action"] == "device_diagnostics_read")
        self.assertEqual(row["resource_type"], "device")
        self.assertEqual(row["resource_id"], "helmet-001")
        self.assertEqual(row["purpose"], "view_device_diagnostics")
        self.assertEqual(row["outcome"], "accepted")

    def test_missing_device_is_not_a_successful_diagnostics_audit(self):
        missing_token = "missing-device-operator-" + "m" * 40
        self.service._tokens[missing_token] = Principal(
            "tenant-a",
            "operator",
            frozenset({"view_device_diagnostics"}),
            frozenset({"unknown-device"}),
        )
        status, _, _ = self.invoke(
            "/v1/devices/unknown-device/diagnostics", token=missing_token
        )
        self.assertEqual(status, "404 Not Found")
        rows = self.store.list_security_audit("tenant-a")
        self.assertFalse(any(item["action"] == "device_diagnostics_read" for item in rows))

    def test_diagnostics_requires_authentication_and_exact_device_scope(self):
        status, _, _ = self.invoke("/v1/devices/helmet-001/diagnostics", token=None)
        self.assertEqual(status, "401 Unauthorized")
        other = "other-operator-" + "y" * 40
        self.service._tokens[other] = Principal(
            "tenant-a", "operator", frozenset({"view_device_diagnostics"}), frozenset({"helmet-002"})
        )
        status, _, _ = self.invoke("/v1/devices/helmet-001/diagnostics", token=other)
        self.assertEqual(status, "403 Forbidden")

    def test_diagnostics_requires_explicit_purpose(self):
        limited = "limited-operator-" + "z" * 40
        self.service._tokens[limited] = Principal(
            "tenant-a", "operator", frozenset({"view_device_inventory"}), frozenset({"helmet-001"})
        )
        status, _, _ = self.invoke("/v1/devices/helmet-001/diagnostics", token=limited)
        self.assertEqual(status, "403 Forbidden")

    def test_diagnostics_page_is_served_without_embedding_credentials(self):
        status, body, headers = self.invoke_page("/device-diagnostics")
        self.assertEqual(status, "200 OK")
        self.assertIn(b"diagnostics-token", body)
        self.assertIn("no-store", headers["Cache-Control"])

    def invoke_page(self, path):
        captured = {}
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_LENGTH": "0",
            "REMOTE_ADDR": "127.0.0.1",
            "wsgi.input": BytesIO(),
        }
        body = self.app(environ, lambda status, headers: captured.update(
            status=status, headers=dict(headers)
        ))
        return captured["status"], b"".join(body), captured["headers"]


if __name__ == "__main__":
    unittest.main()
