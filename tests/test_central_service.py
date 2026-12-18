from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from central.app import create_app
from central.service import CentralService
from central.store import (CentralAuthorizationError, CentralConflictError,
                           CentralDeletedDeviceError, CentralStorageError, CentralStore)

TENANT = "synthetic-lab"
SITE_A = "site-a"
SITE_B = "site-b"
CERT_A = "a" * 64
CERT_B = "b" * 64


def event(sequence: int, *, event_id: str | None = None, state: str = "current") -> dict:
    return {
        "event_id": event_id or f"event-{sequence}",
        "device_id": "bench-device-01",
        "sequence": sequence,
        "device_timestamp_ms": sequence * 100,
        "state": state,
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


def envelope(tenant: str, *events: dict) -> dict:
    return {"protocol_version": 1, "tenant_id": tenant, "events": list(events)}


class CentralServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = CentralStore(self.root / "central.sqlite3", retention_seconds=3600,
                                  tombstone_retention_seconds=7200)
        self.service = CentralService(self.store)
        self.service.register_site_gateway(TENANT, SITE_A, "gateway-a", CERT_A)
        self.service.register_site_gateway(TENANT, SITE_B, "gateway-b", CERT_B)

    def tearDown(self):
        self.temp.cleanup()

    def test_two_site_gateways_are_isolated_by_certificate_and_site(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.service.ingest_envelope(CERT_B, envelope(TENANT, event(1, event_id="other-site-event")))
        fleet_a = self.service.fleet(CERT_A)
        fleet_b = self.service.fleet(CERT_B)
        self.assertEqual(fleet_a["site_id"], SITE_A)
        self.assertEqual(fleet_b["site_id"], SITE_B)
        self.assertEqual([item["device_id"] for item in fleet_a["devices"]], ["bench-device-01"])
        self.assertEqual([item["device_id"] for item in fleet_b["devices"]], ["bench-device-01"])
        self.assertEqual(self.service.replay(CERT_A)["events"][0]["event_id"], "event-1")
        self.assertEqual(self.service.replay(CERT_B)["events"][0]["event_id"], "other-site-event")

    def test_tenant_mismatch_is_rejected_before_persistence(self):
        with self.assertRaises(CentralAuthorizationError):
            self.service.ingest_envelope(CERT_A, envelope("another-tenant", event(1)))
        self.assertEqual(self.store.replay(TENANT, SITE_A), [])

    def test_durable_ack_is_returned_only_after_commit(self):
        result = self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.assertEqual(result["acknowledgement"], "durable-commit")
        self.assertEqual(result["accepted_event_ids"], ["event-1"])
        self.assertEqual(len(self.store.replay(TENANT, SITE_A)), 1)

    def test_storage_failure_never_returns_a_durable_ack(self):
        original = self.store.ingest_batch
        def fail_before_commit(site, events):
            raise CentralStorageError("simulated disk failure")
        self.store.ingest_batch = fail_before_commit
        try:
            with self.assertRaises(CentralStorageError):
                self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        finally:
            self.store.ingest_batch = original
        self.assertEqual(self.store.replay(TENANT, SITE_A), [])

    def test_batch_conflict_rolls_back_all_new_events(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        batch = [event(2), event(1, event_id="different-id")]
        with self.assertRaises(CentralConflictError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, *batch))
        self.assertEqual([row["event_id"] for row in self.store.replay(TENANT, SITE_A)], ["event-1"])

    def test_identical_retry_is_idempotent_and_conflicting_reuse_fails(self):
        first = self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        retry = self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.assertEqual(first, retry)
        changed = event(1, state="stale")
        with self.assertRaises(CentralConflictError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, changed))

    def test_out_of_order_batches_preserve_sequence_and_replay_without_fabrication(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(2)))
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        fleet = self.service.fleet(CERT_A)["devices"][0]
        self.assertEqual(fleet["last_sequence"], 2)
        replay = self.service.replay(CERT_A, limit=1)
        self.assertEqual(replay["events"][0]["sequence"], 2)
        next_page = self.service.replay(CERT_A, after_id=replay["next_cursor"], limit=1)
        self.assertEqual(next_page["events"][0]["sequence"], 1)

    def test_duplicate_device_sequence_with_different_event_is_rejected(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        with self.assertRaises(CentralConflictError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1, event_id="different-id")))

    def test_human_and_unknown_source_classes_fail_closed(self):
        human = event(1)
        human["human_data"] = True
        with self.assertRaises(ValueError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, human))
        unknown = event(1)
        unknown["source_class"] = "unknown"
        with self.assertRaises(ValueError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, unknown))

    def test_tombstone_rejects_stale_replay_and_device_recreation(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.service.delete_device(CERT_A, "bench-device-01")
        with self.assertRaises(CentralDeletedDeviceError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, event(2)))
        self.assertEqual(self.store.replay(TENANT, SITE_A), [])

    def test_backup_restores_committed_site_events(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        backup = self.root / "backup.sqlite3"
        self.store.backup_to(backup)
        restored = CentralStore(backup, retention_seconds=3600, tombstone_retention_seconds=7200)
        self.assertEqual(restored.replay(TENANT, SITE_A)[0]["event_id"], "event-1")

    def test_wsgi_ingest_requires_mutual_tls_identity_and_returns_durable_ack(self):
        app = create_app(self.service)
        payload = json.dumps(envelope(TENANT, event(1))).encode("utf-8")
        status = []
        def start_response(value, headers):
            status.append(value)
        base = {
            "REQUEST_METHOD": "POST", "PATH_INFO": "/v1/events",
            "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(payload)),
            "wsgi.input": io.BytesIO(payload),
        }
        denied = app(dict(base), start_response)
        self.assertEqual(status[-1], "401 Unauthorized")
        allowed = dict(base)
        allowed["central.client_cert_sha256"] = CERT_A
        body = b"".join(app(allowed, start_response))
        self.assertEqual(status[-1], "200 OK")
        self.assertEqual(json.loads(body)["acknowledgement"], "durable-commit")


if __name__ == "__main__":
    unittest.main()
