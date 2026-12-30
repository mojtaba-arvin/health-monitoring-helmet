from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from central.app import create_app
from central.incidents import (
    IncidentAuthorizationError,
    IncidentConflictError,
    IncidentError,
    IncidentManager,
)
from central.service import CentralService
from central.store import CentralStore
from gateway.authorization import ROLE_PURPOSES
from gateway.http import create_app as create_gateway_app
from gateway.identity import IdentityManager
from gateway.service import GatewayService
from gateway.store import GatewayError, SQLiteStore as GatewaySQLiteStore


class WorkerApiAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.gateway_path = self.root / "gateway.sqlite3"
        self.central_path = self.root / "central.sqlite3"
        self.incident_path = self.root / "incidents.sqlite3"
        self.gateway_store = GatewaySQLiteStore(
            self.gateway_path,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            audit_retention_seconds=3600,
        )
        self.identity = IdentityManager(self.gateway_store, session_ttl_seconds=900)
        self._provision_worker("worker-a", "device-a")
        self.worker_token = self.identity.issue_session(
            "worker-a", "worker-password-123!"
        ).access_token
        self.central_store = CentralStore(
            self.central_path,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        self.service = CentralService(self.central_store)
        self.incidents = IncidentManager(
            self.incident_path,
            {},
            worker_identity_manager=self.identity,
            retention_seconds=3600,
        )
        self.alert = self.incidents.create_from_gateway_event(
            "tenant-a",
            "site-a",
            {
                "event_id": "event-a-1",
                "device_id": "device-a",
                "sequence": 1,
                "device_timestamp_ms": 1,
                "state": "fault",
                "fault_code": "sensor_disconnected",
                "source_class": "synthetic",
                "human_data": False,
            },
        )
        self.app = create_app(
            self.service,
            incident_manager=self.incidents,
            allowed_browser_origins=frozenset({"https://worker.example"}),
        )

    def tearDown(self):
        self.temp.cleanup()

    def _provision_worker(
        self, user_id: str, device_id: str, *, site_id: str = "site-a",
        tenant_id: str = "tenant-a",
    ):
        return self.identity.provision_user(
            user_id=user_id,
            tenant_id=tenant_id,
            role="worker",
            password="worker-password-123!",
            purposes=ROLE_PURPOSES["worker"],
            device_ids={device_id},
            site_ids={site_id},
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        payload: dict | None = None,
        headers: dict[str, str] | None = None,
        origin: str | None = None,
        app=None,
    ):
        raw = json.dumps(payload).encode("utf-8") if payload is not None else b""
        route, _, query = path.partition("?")
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": route,
            "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
        }
        if payload is not None:
            environ["CONTENT_TYPE"] = "application/json"
        if token is not None:
            environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        if origin is not None:
            environ["HTTP_ORIGIN"] = origin
        for name, value in (headers or {}).items():
            environ["HTTP_" + name.upper().replace("-", "_")] = value
        captured = {}

        def start_response(status, response_headers):
            captured["status"] = status
            captured["headers"] = dict(response_headers)

        response = b"".join((app or self.app)(environ, start_response))
        captured["payload"] = json.loads(response) if response else None
        return captured

    def test_worker_provisioning_is_admin_only_and_binds_explicit_site_device(self):
        admin_password = "identity-admin-password!"
        with self.assertRaisesRegex(GatewayError, "bootstrap-only"):
            self.identity.provision_user(
                user_id="identity-admin",
                tenant_id="tenant-a",
                role="identity_admin",
                password=admin_password,
                purposes={"manage_identities"},
            )
        admin_salt = b"\\x01" * 16
        admin_hash = hashlib.pbkdf2_hmac(
            "sha256",
            admin_password.encode("utf-8"),
            admin_salt,
            self.identity.password_iterations,
            dklen=32,
        )
        self.gateway_store.create_identity_user(
            user_id="identity-admin",
            tenant_id="tenant-a",
            role="identity_admin",
            password_salt=admin_salt,
            password_hash=admin_hash,
            purposes_json=json.dumps(["manage_identities"], separators=(",", ":")),
            device_ids_json="[]",
            profile_ids_json="[]",
            site_ids_json="[]",
            now=self.identity.clock(),
        )
        admin_token = self.identity.issue_session(
            "identity-admin", admin_password
        ).access_token
        gateway_service = GatewayService(
            self.gateway_store,
            identity_manager=self.identity,
        )
        gateway_app = create_gateway_app(gateway_service)

        def gateway_request(token: str, payload: dict):
            raw = json.dumps(payload).encode("utf-8")
            environ = {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/v1/users",
                "CONTENT_TYPE": "application/json",
                "CONTENT_LENGTH": str(len(raw)),
                "HTTP_HOST": "127.0.0.1:8765",
                "REMOTE_ADDR": "127.0.0.1",
                "wsgi.input": io.BytesIO(raw),
                "HTTP_AUTHORIZATION": f"Bearer {token}",
                "HTTP_IDEMPOTENCY_KEY": "worker-provisioning-test-001",
            }
            captured = {}

            def start_response(status, headers):
                captured["status"] = status

            response = b"".join(gateway_app(environ, start_response))
            captured["payload"] = json.loads(response)
            return captured

        created = gateway_request(
            admin_token,
            {
                "user_id": "worker-provisioned",
                "tenant_id": "tenant-a",
                "role": "worker",
                "password": "worker-password-123!",
                "purposes": sorted(ROLE_PURPOSES["worker"]),
                "site_ids": ["site-a"],
                "device_ids": ["device-provisioned"],
            },
        )
        self.assertEqual("201 Created", created["status"])
        self.assertEqual(["site-a"], created["payload"]["site_ids"])
        self.assertEqual(["device-provisioned"], created["payload"]["device_ids"])

        self_provision = gateway_request(
            self.worker_token,
            {
                "user_id": "worker-self-created",
                "tenant_id": "tenant-a",
                "role": "worker",
                "password": "worker-password-123!",
                "purposes": sorted(ROLE_PURPOSES["worker"]),
                "site_ids": ["site-a"],
                "device_ids": ["device-a"],
            },
        )
        self.assertEqual("403 Forbidden", self_provision["status"])

    def test_worker_principal_has_only_declared_worker_purposes(self):
        self.assertEqual(
            ROLE_PURPOSES["worker"],
            frozenset({
                "view_assigned_device_status",
                "acknowledge_local_status",
                "request_support",
                "manage_own_privacy_preferences",
                "request_data_erasure",
            }),
        )
        with self.assertRaises(GatewayError):
            self.identity.provision_user(
                user_id="worker-extra",
                tenant_id="tenant-a",
                role="worker",
                password="worker-password-123!",
                purposes={"manage_identities"},
                device_ids={"device-a"},
                site_ids={"site-a"},
            )
        with self.assertRaises(GatewayError):
            self.identity.provision_user(
                user_id="worker-no-site",
                tenant_id="tenant-a",
                role="worker",
                password="worker-password-123!",
                purposes=ROLE_PURPOSES["worker"],
                device_ids={"device-a"},
            )
        with self.assertRaises(GatewayError):
            self.identity.provision_user(
                user_id="worker-multi-device",
                tenant_id="tenant-a",
                role="worker",
                password="worker-password-123!",
                purposes=ROLE_PURPOSES["worker"],
                device_ids={"device-a", "device-b"},
                site_ids={"site-a"},
            )

    def test_worker_cannot_read_unassigned_device_or_another_workers_alerts(self):
        self._provision_worker("worker-b", "device-b", site_id="site-b")
        token_b = self.identity.issue_session(
            "worker-b", "worker-password-123!"
        ).access_token
        alerts_a = self.incidents.list_worker_alerts(self.worker_token)
        alerts_b = self.incidents.list_worker_alerts(token_b)
        self.assertEqual([self.alert["id"]], [item["id"] for item in alerts_a])
        self.assertEqual([], alerts_b)
        with self.assertRaises(IncidentAuthorizationError):
            self.incidents.acknowledge_worker_alert(token_b, self.alert["id"])

    def test_worker_cannot_access_responder_assignment_or_closeout_routes(self):
        with self.assertRaises(IncidentAuthorizationError):
            self.incidents.list_incidents(self.worker_token)
        with self.assertRaises(IncidentAuthorizationError):
            self.incidents.list_responders(self.worker_token, self.alert["id"])
        with self.assertRaises(IncidentAuthorizationError):
            self.incidents.transition(
                self.worker_token,
                self.alert["id"],
                action="resolve",
                expected_version=1,
                reason="worker must not mutate responder incident state",
            )
        responders = self._request(
            "GET",
            f"/v1/incidents/{self.alert['id']}/responders",
            token=self.worker_token,
        )
        self.assertEqual("403 Forbidden", responders["status"])
        closeout = self._request(
            "POST",
            f"/v1/incidents/{self.alert['id']}/transitions",
            token=self.worker_token,
            headers={"Idempotency-Key": "worker-forbidden-closeout-001"},
            payload={
                "action": "resolve",
                "expected_version": 1,
                "reason": "worker must not close incidents",
            },
        )
        self.assertEqual("403 Forbidden", closeout["status"])

    def test_worker_alert_cursor_is_snapshot_stable_under_new_alerts(self):
        second = self.incidents.create_from_gateway_event(
            "tenant-a", "site-a",
            {
                "event_id": "event-a-2", "device_id": "device-a", "sequence": 2,
                "device_timestamp_ms": 2, "state": "fault",
                "fault_code": "battery_low", "source_class": "synthetic", "human_data": False,
            },
        )
        third = self.incidents.create_from_gateway_event(
            "tenant-a", "site-a",
            {
                "event_id": "event-a-3", "device_id": "device-a", "sequence": 3,
                "device_timestamp_ms": 3, "state": "fault",
                "fault_code": "connectivity_failure", "source_class": "synthetic", "human_data": False,
            },
        )
        first_page = self._request(
            "GET", "/api/v1/worker/alerts?limit=1", token=self.worker_token,
        )
        self.assertEqual("200 OK", first_page["status"])
        self.assertEqual([third["id"]], [item["id"] for item in first_page["payload"]["alerts"]])
        self.assertIsInstance(first_page["payload"]["next_cursor"], str)

        fourth = self.incidents.create_from_gateway_event(
            "tenant-a", "site-a",
            {
                "event_id": "event-a-4", "device_id": "device-a", "sequence": 4,
                "device_timestamp_ms": 4, "state": "fault",
                "fault_code": "temperature_high", "source_class": "synthetic", "human_data": False,
            },
        )
        second_page = self._request(
            "GET",
            f"/api/v1/worker/alerts?cursor={first_page['payload']['next_cursor']}&limit=1",
            token=self.worker_token,
        )
        self.assertEqual("200 OK", second_page["status"])
        self.assertEqual([second["id"]], [item["id"] for item in second_page["payload"]["alerts"]])
        self.assertIsInstance(second_page["payload"]["next_cursor"], str)

        third_page = self._request(
            "GET",
            f"/api/v1/worker/alerts?cursor={second_page['payload']['next_cursor']}&limit=1",
            token=self.worker_token,
        )
        self.assertEqual("200 OK", third_page["status"])
        self.assertEqual([self.alert["id"]], [item["id"] for item in third_page["payload"]["alerts"]])
        self.assertIsNone(third_page["payload"]["next_cursor"])

        fresh = self._request(
            "GET", "/api/v1/worker/alerts?limit=10", token=self.worker_token,
        )
        self.assertEqual(
            [fourth["id"], third["id"], second["id"], self.alert["id"]],
            [item["id"] for item in fresh["payload"]["alerts"]],
        )

    def test_worker_alert_acknowledgement_is_idempotent_and_local_only(self):
        first = self.incidents.acknowledge_worker_alert(self.worker_token, self.alert["id"])
        second = self.incidents.acknowledge_worker_alert(self.worker_token, self.alert["id"])
        self.assertTrue(first["acknowledged"])
        self.assertFalse(first["already_acknowledged"])
        self.assertTrue(second["already_acknowledged"])
        self.assertFalse(first["responder_incident_state_changed"])
        with closing(sqlite3.connect(self.incident_path)) as db:
            state = db.execute(
                "SELECT state FROM incidents WHERE id=?", (self.alert["id"],)
            ).fetchone()[0]
            count = db.execute(
                "SELECT COUNT(*) FROM worker_alert_acknowledgements "
                "WHERE worker_id='worker-a' AND incident_id=?",
                (self.alert["id"],),
            ).fetchone()[0]
        self.assertEqual("open", state)
        self.assertEqual(1, count)

    def test_support_request_states_do_not_claim_delivery_without_acknowledgement(self):
        key = "worker-a-support-0001"
        first = self.incidents.create_worker_support_request(
            self.worker_token, {"source": "worker-app"}, key
        )
        replay = self.incidents.create_worker_support_request(
            self.worker_token, {"source": "worker-app"}, key
        )
        self.assertEqual(first["request_id"], replay["request_id"])
        self.assertEqual("accepted", first["status"])
        self.assertFalse(first["delivered"])
        self.assertTrue(replay["idempotent_replay"])
        with self.assertRaises(IncidentError):
            self.incidents.create_worker_support_request(
                self.worker_token, {"source": "worker-app"}, None
            )
        self.incidents.record_worker_support_request_status(first["request_id"], "queued")
        self.incidents.record_worker_support_request_status(first["request_id"], "delivered")
        delivered = self.incidents.get_worker_support_request(
            self.worker_token, first["request_id"]
        )
        self.assertTrue(delivered["delivered"])
        self.assertFalse(delivered["acknowledged"])
        with self.assertRaises(IncidentConflictError):
            self.incidents.record_worker_support_request_status(
                first["request_id"], "failed", failure_code="provider_unavailable"
            )
        self.incidents.record_worker_support_request_status(first["request_id"], "acknowledged")
        acknowledged = self.incidents.get_worker_support_request(
            self.worker_token, first["request_id"]
        )
        self.assertTrue(acknowledged["delivered"])
        self.assertTrue(acknowledged["acknowledged"])
        with self.assertRaises(IncidentConflictError):
            self.incidents.record_worker_support_request_status(
                first["request_id"], "failed", failure_code="provider_unavailable"
            )

    def test_failed_support_request_requires_bounded_failure_code(self):
        request = self.incidents.create_worker_support_request(
            self.worker_token, {"source": "worker-app"}, "worker-a-support-0002"
        )
        with self.assertRaises(IncidentError):
            self.incidents.record_worker_support_request_status(request["request_id"], "failed")
        self.incidents.record_worker_support_request_status(
            request["request_id"], "failed", failure_code="provider_unavailable"
        )
        status = self.incidents.get_worker_support_request(
            self.worker_token, request["request_id"]
        )
        self.assertEqual("failed", status["status"])
        self.assertFalse(status["delivered"])

    def test_worker_privacy_preferences_are_owned_by_authenticated_worker(self):
        self._provision_worker("worker-b", "device-b")
        token_b = self.identity.issue_session(
            "worker-b", "worker-password-123!"
        ).access_token
        self.assertFalse(
            self.incidents.get_worker_privacy_preferences(self.worker_token)[
                "share_optional_diagnostics"
            ]
        )
        self.incidents.update_worker_privacy_preferences(self.worker_token, True)
        self.assertTrue(
            self.incidents.get_worker_privacy_preferences(self.worker_token)[
                "share_optional_diagnostics"
            ]
        )
        self.assertFalse(
            self.incidents.get_worker_privacy_preferences(token_b)[
                "share_optional_diagnostics"
            ]
        )

    def test_worker_api_routes_are_versioned_and_documented(self):
        self.assertTrue(
            (Path(__file__).resolve().parents[1] / "docs/worker-api-v1.md").is_file()
        )
        me = self._request("GET", "/v1/worker/me", token=self.worker_token, origin="https://worker.example")
        self.assertEqual("200 OK", me["status"])
        self.assertEqual("worker", me["payload"]["role"])
        self.assertNotIn("site_id", me["payload"])
        self.assertNotIn("device_id", me["payload"])
        self.assertEqual("https://worker.example", me["headers"]["Access-Control-Allow-Origin"])

        device = self._request("GET", "/v1/worker/device", token=self.worker_token)
        self.assertEqual("200 OK", device["status"])
        self.assertEqual("unavailable", device["payload"]["state"])
        self.assertEqual("device-a", device["payload"]["device_id"])
        self.assertNotIn("tenant_id", device["payload"])
        self.assertNotIn("site_id", device["payload"])

        alerts = self._request("GET", "/v1/worker/alerts", token=self.worker_token)
        self.assertEqual("200 OK", alerts["status"])
        self.assertEqual(self.alert["id"], alerts["payload"]["alerts"][0]["id"])
        self.assertIn("detail", alerts["payload"]["alerts"][0])
        self.assertNotIn("reason", alerts["payload"]["alerts"][0])

        ack = self._request(
            "POST",
            f"/v1/worker/alerts/{self.alert['id']}/acknowledgements",
            token=self.worker_token,
            payload={},
        )
        self.assertEqual("200 OK", ack["status"])
        self.assertTrue(ack["payload"]["acknowledged"])

        support = self._request(
            "POST",
            "/v1/worker/support-requests",
            token=self.worker_token,
            payload={"source": "worker-app"},
            headers={"Idempotency-Key": "worker-a-api-support-0001"},
        )
        self.assertEqual("201 Created", support["status"])
        self.assertFalse(support["payload"]["delivered"])
        self.assertIn("no responder notification", support["payload"]["message"])

        preferences = self._request(
            "PUT",
            "/v1/worker/privacy-preferences",
            token=self.worker_token,
            payload={"share_optional_diagnostics": True},
        )
        self.assertEqual("200 OK", preferences["status"])
        self.assertTrue(preferences["payload"]["share_optional_diagnostics"])

    def test_worker_device_projection_exposes_only_authenticated_assigned_device_id(self):
        self._provision_worker(
            "worker-b", "device-b", site_id="site-b", tenant_id="tenant-b"
        )
        token_b = self.identity.issue_session(
            "worker-b", "worker-password-123!"
        ).access_token
        device_a = self._request("GET", "/v1/worker/device", token=self.worker_token)
        device_b = self._request("GET", "/v1/worker/device", token=token_b)
        self.assertEqual("device-a", device_a["payload"]["device_id"])
        self.assertEqual("device-b", device_b["payload"]["device_id"])
        for response in (device_a, device_b):
            self.assertNotIn("tenant_id", response["payload"])
            self.assertNotIn("site_id", response["payload"])

    def test_worker_api_fails_closed_for_invalid_token_and_unavailable_identity(self):
        invalid = self._request("GET", "/v1/worker/me", token="invalid-token")
        self.assertEqual("401 Unauthorized", invalid["status"])
        denied_origin = self._request(
            "GET", "/v1/worker/me", token=self.worker_token, origin="https://evil.example"
        )
        self.assertEqual("403 Forbidden", denied_origin["status"])
        unavailable_app = create_app(self.service, incident_manager=None)
        unavailable = self._request(
            "GET", "/v1/worker/me", token=self.worker_token, app=unavailable_app
        )
        self.assertEqual("503 Service Unavailable", unavailable["status"])

    def test_worker_tokens_and_idempotency_keys_are_not_persisted_in_cleartext(self):
        token = self.worker_token
        key = "worker-a-private-support-key-0001"
        self.incidents.create_worker_support_request(
            token, {"source": "worker-app"}, key
        )
        with closing(sqlite3.connect(self.incident_path)) as db:
            support_row = db.execute(
                "SELECT idempotency_key_hash FROM worker_support_requests"
            ).fetchone()
            audit_rows = db.execute(
                "SELECT actor_id, action, resource_id, purpose, outcome FROM worker_audit"
            ).fetchall()
        self.assertEqual(hashlib.sha256(key.encode()).hexdigest(), support_row[0])
        serialized = repr(audit_rows)
        self.assertNotIn(token, serialized)
        self.assertNotIn(key, serialized)

    def test_worker_schema_migrates_all_supported_legacy_versions(self):
        for version in (0, 2, 3, 4, 5, 6, 7):
            legacy_path = self.root / f"legacy-empty-v{version}.sqlite3"
            with closing(sqlite3.connect(legacy_path)) as db:
                db.execute(f"PRAGMA user_version={version}")
                db.commit()
            migrated = GatewaySQLiteStore(
                legacy_path,
                retention_seconds=3600,
                tombstone_retention_seconds=7200,
                audit_retention_seconds=3600,
            )
            with closing(migrated._connect()) as db:
                schema = db.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='identity_users'"
                ).fetchone()[0]
                columns = {
                    row[1] for row in db.execute("PRAGMA table_info(identity_users)").fetchall()
                }
                current_version = db.execute("PRAGMA user_version").fetchone()[0]
            self.assertIn("'worker'", schema)
            self.assertIn("site_ids_json", columns)
            self.assertEqual(14, current_version)

    def test_worker_site_and_device_scopes_survive_schema_migration(self):
        legacy_path = self.root / "legacy-v8.sqlite3"
        token = "legacy-session-token-with-more-than-32-characters"
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        csrf_hash = hashlib.sha256(b"legacy-csrf-token").hexdigest()
        with closing(sqlite3.connect(legacy_path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript("""
                CREATE TABLE identity_users (
                    user_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN (
                        'device', 'operator', 'privacy_operator', 'identity_admin'
                    )),
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    purposes_json TEXT NOT NULL,
                    device_ids_json TEXT NOT NULL,
                    profile_ids_json TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE (tenant_id, user_id)
                );
                CREATE TABLE identity_sessions (
                    session_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    csrf_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    issued_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL,
                    replaced_by_session_id TEXT,
                    FOREIGN KEY (tenant_id, user_id)
                        REFERENCES identity_users(tenant_id, user_id) ON DELETE CASCADE
                );
            """)
            db.execute(
                "INSERT INTO identity_users VALUES (?, ?, 'operator', ?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    "legacy-operator", "tenant-a", b"salt", b"password-hash",
                    '["view_operational_state"]', '["device-a"]', "[]", 1.0, 1.0,
                ),
            )
            db.execute(
                "INSERT INTO identity_sessions VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                ("legacy-session", token_hash, csrf_hash, "legacy-operator", "tenant-a", 1.0, 9_999_999_999.0),
            )
            db.execute("PRAGMA user_version=8")
            db.commit()
        migrated = GatewaySQLiteStore(
            legacy_path,
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            audit_retention_seconds=3600,
        )
        principal = IdentityManager(migrated).authenticate(token)
        self.assertIsNotNone(principal)
        self.assertEqual("operator", principal.role)
        self.assertEqual(frozenset(), principal.site_ids)
        with closing(migrated._connect()) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            violations = db.execute("PRAGMA foreign_key_check").fetchall()
        self.assertEqual(14, version)
        self.assertEqual([], violations)


if __name__ == "__main__":
    unittest.main()
