from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gateway.notifications import (
    FleetEventConflictError,
    FleetEventValidationError,
    FleetNotificationManager,
    NotificationPolicy,
)
from gateway.reporting import FleetReportingService
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

DEVICE_TOKEN = "fleet-device-" + "d" * 40
OPERATOR_TOKEN = "fleet-operator-" + "o" * 40


class FakeProvider:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.sent = []

    def send(self, notification_id, payload):
        self.sent.append((notification_id, dict(payload)))
        return self.outcomes.pop(0) if self.outcomes else True


class FleetReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1700000000.0]
        self.store = SQLiteStore(
            self.root / "gateway.sqlite3", retention_seconds=600,
            tombstone_retention_seconds=1200, clock=lambda: self.now[0],
        )
        self.service = GatewayService(self.store, {
            DEVICE_TOKEN: Principal(
                "tenant-a", "device", frozenset({"operational_telemetry"}),
                frozenset({"helmet-01", "helmet-02"}),
            ),
            OPERATOR_TOKEN: Principal(
                "tenant-a", "operator",
                frozenset({"view_device_inventory", "manage_device_inventory"}),
                frozenset({"helmet-01"}),
            ),
        })
        self.manager = FleetNotificationManager(
            self.service, self.root / "fleet.sqlite3",
            NotificationPolicy(max_attempts=3, retry_base_seconds=5, retry_max_seconds=20),
            clock=lambda: self.now[0],
        )
        self.reports = FleetReportingService(
            self.service, self.manager, clock=lambda: self.now[0]
        )

    def tearDown(self):
        self.temp.cleanup()

    def _event(self, event_id="event-01", device="helmet-01", key="dedup-01", kind="link_lost"):
        return self.manager.record_event(DEVICE_TOKEN, {
            "event_id": event_id, "device_id": device, "event_type": kind,
            "deduplication_key": key, "occurred_at": self.now[0],
            "details": {"reason_code": "transport_timeout", "attempt_count": 1},
        })

    def test_fleet_event_dedup_and_acknowledgement(self):
        first = self._event()
        duplicate = self._event(event_id="event-duplicate")
        self.assertEqual(first["event_id"], duplicate["event_id"])
        self.assertEqual(first["state"], "OPEN")
        ack = self.manager.acknowledge(OPERATOR_TOKEN, "tenant-a", first["event_id"])
        self.assertEqual(ack["state"], "ACKNOWLEDGED")
        again = self.manager.acknowledge(OPERATOR_TOKEN, "tenant-a", first["event_id"])
        self.assertEqual(again["state"], "ACKNOWLEDGED")
        with self.assertRaises(FleetEventConflictError):
            self._event(event_id="event-01", key="different-dedup", kind="storage_fault")

    def test_reports_are_scoped_redacted_and_provenanced(self):
        self._event()
        self._event(event_id="event-02", device="helmet-02", key="dedup-02")
        report = self.reports.export(
            OPERATOR_TOKEN, tenant_id="tenant-a", since=self.now[0] - 1,
            until=self.now[0] + 1, format="json",
        )
        self.assertIn('"device_id":"helmet-01"', report["content"])
        self.assertNotIn('"device_id":"helmet-02"', report["content"])
        self.assertEqual(report["provenance"]["row_count"], 1)
        self.assertEqual(len(report["provenance"]["content_sha256"]), 64)
        with self.assertRaises(PermissionError):
            self.reports.export(
                OPERATOR_TOKEN, tenant_id="tenant-a", since=self.now[0] - 1,
                until=self.now[0] + 1, device_ids=["helmet-02"],
            )
        csv_report = self.reports.export(
            OPERATOR_TOKEN, tenant_id="tenant-a", since=self.now[0] - 1,
            until=self.now[0] + 1, format="csv",
        )
        self.assertTrue(csv_report["content"].startswith("event_id,device_id,event_type"))

    def test_event_details_reject_raw_or_identifying_fields(self):
        with self.assertRaises(FleetEventValidationError):
            self.manager.record_event(DEVICE_TOKEN, {
                "event_id": "unsafe-event", "device_id": "helmet-01",
                "event_type": "link_lost", "deduplication_key": "unsafe-key",
                "details": {"raw_samples": "not-allowed"},
            })
        with self.assertRaises(FleetEventValidationError):
            self.manager.record_event(DEVICE_TOKEN, {
                "event_id": "unsafe-event-2", "device_id": "helmet-01",
                "event_type": "link_lost", "deduplication_key": "unsafe-key-2",
                "details": {"email": "operator@example.invalid"},
            })

    def test_notification_retry_is_bounded_and_idempotent(self):
        self._event()
        provider = FakeProvider([False, False, True])
        first = self.manager.dispatch_due(provider)
        self.assertEqual(first["retried"], 1)
        self.assertEqual(len(provider.sent), 1)
        self.now[0] += 5
        second = self.manager.dispatch_due(provider)
        self.assertEqual(second["retried"], 1)
        self.now[0] += 10
        third = self.manager.dispatch_due(provider)
        self.assertEqual(third["delivered"], 1)
        self.assertEqual([x[0] for x in provider.sent], ["tenant-a:event-01"] * 3)

    def test_notification_escalation_is_explicit_after_configured_attempts(self):
        manager = FleetNotificationManager(
            self.service, self.root / "escalation.sqlite3",
            NotificationPolicy(
                max_attempts=3, retry_base_seconds=5, retry_max_seconds=20,
                escalation_after_attempts=2,
            ),
            clock=lambda: self.now[0],
        )
        manager.record_event(DEVICE_TOKEN, {
            "event_id": "escalate-01", "device_id": "helmet-01", "event_type": "storage_fault",
            "deduplication_key": "escalate-key", "details": {},
        })
        provider = FakeProvider([False, True])
        manager.dispatch_due(provider)
        self.now[0] += 5
        manager.dispatch_due(provider)
        self.assertFalse(provider.sent[0][1]["delivery"]["escalated"])
        self.assertTrue(provider.sent[1][1]["delivery"]["escalated"])
        self.assertEqual(provider.sent[1][1]["delivery"]["attempt"], 2)

    def test_quiet_hours_defer_without_consuming_attempts(self):
        policy = NotificationPolicy(
            max_attempts=2, retry_base_seconds=5, retry_max_seconds=10,
            quiet_hours_start_utc="22:00", quiet_hours_end_utc="07:00",
        )
        quiet = FleetNotificationManager(
            self.service, self.root / "quiet.sqlite3", policy, clock=lambda: self.now[0]
        )
        quiet.record_event(DEVICE_TOKEN, {
            "event_id": "quiet-01", "device_id": "helmet-01", "event_type": "device_offline",
            "deduplication_key": "quiet-dedup", "details": {},
        })
        provider = FakeProvider([True])
        result = quiet.dispatch_due(provider)
        # 2023-11-14T22:13:20Z is inside configured quiet hours.
        self.assertEqual(result["quiet_deferred"], 1)
        self.assertEqual(provider.sent, [])


if __name__ == "__main__":
    unittest.main()
