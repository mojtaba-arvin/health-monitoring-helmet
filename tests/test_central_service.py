from __future__ import annotations

import io
import hashlib
import json
import shutil
import sqlite3
import ssl
import subprocess
import tempfile
import threading
import time
import tracemalloc
import unittest
from pathlib import Path
from wsgiref.simple_server import WSGIServer, make_server

from gateway.delivery import DeliveryEngine
from gateway.store import DeliveryPolicy, Event as GatewayEvent, QueueFullError, SQLiteStore as GatewaySQLiteStore
from gateway.transport_https import HttpsTransportConfig, HttpsUpstreamTransport

from central.app import create_app
from central.service import CentralService
from central.server import MutualTLSRequestHandler, ThreadingWSGIServer
from central.store import (CentralAuthorizationError, CentralConflictError, CentralCursorExpiredError,
                           CentralDeletedDeviceError, CentralStorageError, CentralStore)

TENANT = "synthetic-lab"
TENANT_B = "synthetic-lab-other"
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
        self.service.register_site_gateway(TENANT_B, SITE_B, "gateway-b", CERT_B)

    def tearDown(self):
        self.temp.cleanup()

    def test_repeated_exact_gateway_provisioning_is_idempotent(self):
        first = self.store.register_site_gateway(TENANT, SITE_A, "gateway-a", CERT_A)
        second = self.store.register_site_gateway(TENANT, SITE_A, "gateway-a", CERT_A)
        self.assertEqual(second, first)
        self.assertEqual(second.identity_revision, 1)

    def test_two_site_gateways_are_isolated_by_certificate_and_site(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.service.ingest_envelope(CERT_B, envelope(TENANT_B, event(1, event_id="other-site-event")))
        fleet_a = self.service.fleet(CERT_A)
        fleet_b = self.service.fleet(CERT_B)
        self.assertEqual(fleet_a["site_id"], SITE_A)
        self.assertEqual(fleet_b["site_id"], SITE_B)
        self.assertEqual(fleet_b["tenant_id"], TENANT_B)
        self.assertEqual([item["device_id"] for item in fleet_a["devices"]], ["bench-device-01"])
        self.assertEqual([item["device_id"] for item in fleet_b["devices"]], ["bench-device-01"])
        self.assertEqual(self.service.replay(CERT_A)["events"][0]["event_id"], "event-1")
        self.assertEqual(self.service.replay(CERT_B)["events"][0]["event_id"], "other-site-event")

    def test_fleet_cursor_excludes_devices_added_after_the_snapshot(self):
        first_device = event(1, event_id="fleet-event-01")
        second_device = event(1, event_id="fleet-event-02")
        second_device["device_id"] = "bench-device-02"
        self.service.ingest_envelope(CERT_A, envelope(TENANT, first_device, second_device))

        first = self.service.fleet_page(CERT_A, limit=1)
        self.assertEqual([item["device_id"] for item in first["devices"]], ["bench-device-01"])
        self.assertIsInstance(first["next_cursor"], str)

        added_before = event(1, event_id="fleet-event-00")
        added_before["device_id"] = "bench-device-00"
        added_after = event(1, event_id="fleet-event-03")
        added_after["device_id"] = "bench-device-03"
        self.service.ingest_envelope(CERT_A, envelope(TENANT, added_before, added_after))

        second = self.service.fleet_page(
            CERT_A, cursor=first["next_cursor"], limit=1,
        )
        self.assertEqual([item["device_id"] for item in second["devices"]], ["bench-device-02"])
        self.assertIsNone(second["next_cursor"])

        fresh = self.service.fleet_page(CERT_A, limit=10)
        self.assertEqual(
            [item["device_id"] for item in fresh["devices"]],
            ["bench-device-00", "bench-device-01", "bench-device-02", "bench-device-03"],
        )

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
        def fail_before_commit(site, events, *, trace_ids=None):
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
        non_human_bench = event(1)
        non_human_bench["source_class"] = "non_human_bench"
        with self.assertRaises(ValueError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, non_human_bench))

    def test_tombstone_rejects_stale_replay_and_device_recreation(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.service.delete_device(CERT_A, "bench-device-01")
        with self.assertRaises(CentralDeletedDeviceError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, event(2)))
        with self.assertRaises(CentralCursorExpiredError) as expired:
            self.store.replay(TENANT, SITE_A)
        self.assertEqual(expired.exception.minimum_cursor, 1)
        self.assertEqual(
            self.store.replay(TENANT, SITE_A, after_id=expired.exception.resume_cursor), [],
        )

    def test_backup_restores_committed_site_events(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        backup = self.root / "backup.sqlite3"
        self.store.backup_to(backup)
        restored = CentralStore(backup, retention_seconds=3600, tombstone_retention_seconds=7200)
        self.assertEqual(restored.replay(TENANT, SITE_A)[0]["event_id"], "event-1")

    def test_v1_database_migrates_to_v3_schema(self):
        path = self.root / "legacy.sqlite3"
        with sqlite3.connect(path) as db:
            db.executescript("""
                CREATE TABLE site_gateways (
                    tenant_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    gateway_id TEXT NOT NULL,
                    certificate_sha256 TEXT NOT NULL UNIQUE,
                    enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
                    created_at REAL NOT NULL,
                    last_received_at REAL,
                    PRIMARY KEY (tenant_id, site_id, gateway_id)
                );
                PRAGMA user_version=1;
            """)
        migrated = CentralStore(path, retention_seconds=3600, tombstone_retention_seconds=7200)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
            columns = {row[1] for row in db.execute("PRAGMA table_info(site_gateways)")}
            event_indexes = {row[1] for row in db.execute("PRAGMA index_list(events)")}
            tombstone_indexes = {row[1] for row in db.execute("PRAGMA index_list(device_tombstones)")}
            watermark_columns = {row[1] for row in db.execute("PRAGMA table_info(event_retention_watermarks)")}
        self.assertIn("max_deleted_id", watermark_columns)
        self.assertIn("updated_at", watermark_columns)
        self.assertIn("identity_revision", columns)
        self.assertIn("events_retention", event_indexes)
        self.assertIn("tombstones_expiry", tombstone_indexes)
        self.assertEqual(migrated.health()["status"], "ok")

    def test_certificate_rotation_and_revocation_fence_old_identity(self):
        rotated = self.store.rotate_site_gateway_certificate(
            TENANT, SITE_A, "gateway-a", "c" * 64, expected_revision=1
        )
        self.assertEqual(rotated.identity_revision, 2)
        with self.assertRaises(CentralAuthorizationError):
            self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.service.ingest_envelope("c" * 64, envelope(TENANT, event(1)))
        self.store.revoke_site_gateway(TENANT, SITE_A, "gateway-a", expected_revision=2)
        with self.assertRaises(CentralAuthorizationError):
            self.service.ingest_envelope("c" * 64, envelope(TENANT, event(2)))

    def test_restart_recovers_committed_events(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        restarted_store = CentralStore(
            self.root / "central.sqlite3", retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        restarted_service = CentralService(restarted_store)
        self.assertEqual(restarted_service.replay(CERT_A)["events"][0]["event_id"], "event-1")

    def test_fleet_reports_freshness_gaps_and_source_class(self):
        clock = [1000.0]
        store = CentralStore(
            self.root / "freshness.sqlite3", retention_seconds=3600,
            tombstone_retention_seconds=7200, clock=lambda: clock[0],
        )
        service = CentralService(store, freshness_seconds=10, clock=lambda: clock[0])
        service.register_site_gateway(TENANT, SITE_A, "gateway-a", CERT_A)
        service.ingest_envelope(CERT_A, envelope(TENANT, event(1), event(3)))
        fleet = service.fleet(CERT_A)
        device = fleet["devices"][0]
        self.assertEqual(device["sequence_gap_count"], 1)
        self.assertEqual(device["source_class"], "synthetic")
        self.assertEqual(device["freshness"], "fresh")
        self.assertEqual(fleet["site"]["connectivity"], "recently_seen")
        clock[0] += 11
        stale = service.fleet(CERT_A)
        self.assertEqual(stale["devices"][0]["freshness"], "stale")
        self.assertEqual(stale["devices"][0]["connectivity"], "no_recent_events")

    def test_site_view_is_tenant_scoped(self):
        site_a = self.service.site(CERT_A)
        site_b = self.service.site(CERT_B)
        self.assertEqual((site_a["tenant_id"], site_a["site_id"]), (TENANT, SITE_A))
        self.assertEqual((site_b["tenant_id"], site_b["site_id"]), (TENANT_B, SITE_B))
        self.assertNotEqual(site_a["tenant_id"], site_b["tenant_id"])

    def test_device_view_is_site_scoped(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        self.assertEqual(self.service.device(CERT_A, "bench-device-01")["site_id"], SITE_A)
        self.assertIsNone(self.service.device(CERT_B, "bench-device-01"))

    def test_event_retention_and_tombstone_retention_are_enforced(self):
        clock = [1000.0]
        store = CentralStore(
            self.root / "retention.sqlite3", retention_seconds=10,
            tombstone_retention_seconds=20, clock=lambda: clock[0],
        )
        service = CentralService(store, clock=lambda: clock[0])
        service.register_site_gateway(TENANT, SITE_A, "gateway-a", CERT_A)
        service.ingest_envelope(CERT_A, envelope(TENANT, event(1)))
        clock[0] += 11
        self.assertEqual(store.purge_expired()["events"], 1)
        service.ingest_envelope(CERT_A, envelope(TENANT, event(2)))
        service.delete_device(CERT_A, "bench-device-01")
        clock[0] += 21
        self.assertEqual(store.purge_expired()["tombstones"], 1)

    def test_existing_gateway_https_transport_interoperates_with_central_mtls_endpoint(self):
        if shutil.which("openssl") is None:
            self.skipTest("openssl is required to create ephemeral loopback test certificates")
        tls_root = self.root / "tls"
        tls_root.mkdir()
        ca_key, ca_pem = tls_root / "ca.key", tls_root / "ca.pem"
        server_key, server_csr, server_pem = (
            tls_root / "server.key", tls_root / "server.csr", tls_root / "server.pem"
        )
        client_key, client_csr, client_pem = (
            tls_root / "client.key", tls_root / "client.csr", tls_root / "client.pem"
        )
        server_ext, client_ext = tls_root / "server.ext", tls_root / "client.ext"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(ca_key), "-out", str(ca_pem), "-subj", "/CN=Central Test CA",
            "-days", "2", "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
        ], check=True, capture_output=True, text=True)
        for key, csr, name in (
            (server_key, server_csr, "localhost"),
            (client_key, client_csr, "gateway-a"),
        ):
            subprocess.run([
                "openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                "-out", str(csr), "-subj", f"/CN={name}",
            ], check=True, capture_output=True, text=True)
        server_ext.write_text(
            "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
            "extendedKeyUsage=serverAuth\n"
            "keyUsage=critical,digitalSignature,keyEncipherment\n",
            encoding="ascii",
        )
        client_ext.write_text(
            "extendedKeyUsage=clientAuth\n"
            "keyUsage=critical,digitalSignature,keyEncipherment\n",
            encoding="ascii",
        )
        subprocess.run([
            "openssl", "x509", "-req", "-in", str(server_csr), "-CA", str(ca_pem),
            "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(server_pem),
            "-days", "2", "-extfile", str(server_ext),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "openssl", "x509", "-req", "-in", str(client_csr), "-CA", str(ca_pem),
            "-CAkey", str(ca_key), "-CAserial", str(tls_root / "ca.srl"),
            "-out", str(client_pem), "-days", "2", "-extfile", str(client_ext),
        ], check=True, capture_output=True, text=True)
        fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(client_pem.read_text(encoding="ascii"))).hexdigest()
        self.service.register_site_gateway(TENANT, SITE_A, "gateway-mtls", fingerprint)

        server = make_server(
            "127.0.0.1", 0, create_app(self.service),
            server_class=ThreadingWSGIServer, handler_class=MutualTLSRequestHandler,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_cert_chain(str(server_pem), str(server_key))
        context.load_verify_locations(cafile=str(ca_pem))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            config = HttpsTransportConfig(
                endpoint_url=f"https://127.0.0.1:{server.server_port}/v1/events",
                tenant_id=TENANT,
                ca_bundle=ca_pem,
                client_certificate=client_pem,
                client_key=client_key,
                timeout_seconds=3.0,
                max_request_bytes=4096,
                max_response_bytes=4096,
            )
            transport = HttpsUpstreamTransport(config)
            gateway_now = [1000.0]
            delivery_policy = DeliveryPolicy(
                max_events=2,
                max_bytes=8192,
                reserved_priority_events=1,
                reserved_priority_bytes=1024,
                batch_max_events=2,
                retry_base_seconds=2.0,
                retry_max_seconds=8.0,
                jitter_ratio=0.0,
            )
            gateway_store = GatewaySQLiteStore(
                self.root / "gateway-outbox.sqlite3",
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
                clock=lambda: gateway_now[0],
                delivery_policy=delivery_policy,
            )
            gateway_store.append(TENANT, GatewayEvent(
                event_id="gateway-event-1",
                device_id="bench-device-01",
                sequence=1,
                device_timestamp_ms=100,
                state="current",
                fault_code=None,
                source_class="synthetic",
                human_data=False,
            ), actor_role="device")
            gateway_store.append(TENANT, GatewayEvent(
                event_id="gateway-event-2",
                device_id="bench-device-01",
                sequence=2,
                device_timestamp_ms=200,
                state="danger",
                fault_code=None,
                source_class="synthetic",
                human_data=False,
            ), actor_role="device")
            with self.assertRaises(QueueFullError):
                gateway_store.append(TENANT, GatewayEvent(
                    event_id="gateway-event-3",
                    device_id="bench-device-01",
                    sequence=3,
                    device_timestamp_ms=300,
                    state="current",
                    fault_code=None,
                    source_class="synthetic",
                    human_data=False,
                ), actor_role="device")

            class OfflineTransport:
                def send_batch(self, tenant_id, events):
                    raise ConnectionError("simulated disconnected Gateway")

            offline = DeliveryEngine(gateway_store, OfflineTransport(), jitter_source=lambda: 0.5)
            first = offline.deliver_once(TENANT)
            self.assertEqual(first["status"], "retry_scheduled")
            pending = gateway_store.delivery_metrics(TENANT)["pending"]
            self.assertEqual(pending["routine"]["events"], 1)
            self.assertEqual(pending["priority"]["events"], 1)
            self.assertEqual(self.store.replay(TENANT, SITE_A), [])

            class LostAcknowledgementTransport:
                def __init__(self, inner):
                    self.inner = inner

                def send_batch(self, tenant_id, events):
                    self.inner.send_batch(tenant_id, events)
                    raise ConnectionError("simulated lost response after central commit")

            gateway_now[0] += 2.0
            interrupted = DeliveryEngine(
                gateway_store,
                LostAcknowledgementTransport(transport),
                jitter_source=lambda: 0.5,
            ).deliver_once(TENANT)
            self.assertEqual(interrupted["status"], "retry_scheduled")
            committed_before_retry = self.store.replay(TENANT, SITE_A)
            self.assertEqual(len(committed_before_retry), 2)

            gateway_now[0] += 4.0
            replayed = DeliveryEngine(
                gateway_store, transport, jitter_source=lambda: 0.5
            ).deliver_once(TENANT)
            self.assertEqual(replayed["accepted"], 2)
            metrics = gateway_store.delivery_metrics(TENANT)
            self.assertEqual(metrics["pending"]["routine"]["events"], 0)
            self.assertEqual(metrics["pending"]["priority"]["events"], 0)
            self.assertEqual(metrics["acknowledged_events_total"], 2)
            final_events = self.store.replay(TENANT, SITE_A)
            self.assertEqual(
                {item["event_id"] for item in final_events},
                {"gateway-event-1", "gateway-event-2"},
            )
            self.assertEqual(len(final_events), 2)
            self.assertEqual(self.service.fleet(CERT_A)["devices"][0]["event_count"], 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_server_uses_threaded_wsgi_runtime(self):
        self.assertTrue(issubclass(ThreadingWSGIServer, WSGIServer))
        self.assertEqual(ThreadingWSGIServer.max_concurrent_requests, 16)
        self.assertEqual(ThreadingWSGIServer.request_queue_size, 16)

    def test_container_runtime_has_no_dependency_install_step(self):
        dockerfile = (Path(__file__).resolve().parents[1] / "central" / "Dockerfile").read_text(encoding="utf-8")
        self.assertNotIn("pip install", dockerfile.lower())
        self.assertIn("USER 10001:10001", dockerfile)

    def test_deterministic_multi_site_load_reports_resource_usage(self):
        tracemalloc.start()
        started = time.perf_counter()
        try:
            for site, tenant, certificate in (
                (SITE_A, TENANT, CERT_A), (SITE_B, TENANT_B, CERT_B)
            ):
                batch = [event(i, event_id=f"{site}-event-{i}") for i in range(1, 51)]
                self.service.ingest_envelope(certificate, envelope(tenant, *batch))
            elapsed = time.perf_counter() - started
            _, peak_bytes = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        total = sum(item["event_count"] for certificate in (CERT_A, CERT_B)
                    for item in self.service.fleet(certificate)["devices"])
        print({"synthetic_events": total, "elapsed_seconds": round(elapsed, 4),
               "peak_traced_bytes": peak_bytes})
        self.assertEqual(total, 100)
        self.assertLess(peak_bytes, 32 * 1024 * 1024)

    def test_canonical_replay_cursor_is_opaque_and_snapshot_stable(self):
        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(1), event(2)))
        app = create_app(self.service)

        def invoke(path):
            route, _, query = path.partition("?")
            captured = {}
            def start_response(status, headers):
                captured["status"] = status
            environ = {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": route,
                "QUERY_STRING": query,
                "central.client_cert_sha256": CERT_A,
            }
            body = b"".join(app(environ, start_response))
            return captured["status"], json.loads(body.decode("utf-8"))

        status, first = invoke("/api/v1/replay?limit=1")
        self.assertEqual(status, "200 OK")
        self.assertEqual([row["event_id"] for row in first["events"]], ["event-1"])
        self.assertIsInstance(first["next_cursor"], str)

        self.service.ingest_envelope(CERT_A, envelope(TENANT, event(3)))
        status, second = invoke(
            f"/api/v1/replay?cursor={first['next_cursor']}&limit=1"
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual([row["event_id"] for row in second["events"]], ["event-2"])
        self.assertIsNone(second["next_cursor"])

        status, fresh = invoke("/api/v1/replay?limit=10")
        self.assertEqual(status, "200 OK")
        self.assertEqual(
            [row["event_id"] for row in fresh["events"]],
            ["event-1", "event-2", "event-3"],
        )

    def test_wsgi_site_route_returns_tenant_scoped_site_status(self):
        app = create_app(self.service)
        status = []

        def start_response(value, headers):
            status.append(value)

        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/v1/site",
            "QUERY_STRING": "",
            "central.client_cert_sha256": CERT_A,
        }
        body = b"".join(app(environ, start_response))
        self.assertEqual(status[-1], "200 OK")
        result = json.loads(body)
        self.assertEqual(result["tenant_id"], TENANT)
        self.assertEqual(result["site_id"], SITE_A)
        self.assertIn("freshness", result)
        self.assertEqual(result["connectivity"], "no_recent_events")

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
