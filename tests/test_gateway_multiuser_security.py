from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from gateway.authorization import AuthorizationPolicy
from gateway.http import create_app
from gateway.identity import IdentityManager
from gateway.service import GatewayService, Principal
from gateway.store import GatewayError, SQLiteStore

TENANT_A = "workspace-a"
TENANT_B = "workspace-b"
DEVICE_A = "device-a"
DEVICE_B = "device-b"
PASSWORD = "correct horse battery staple"
DEVICE_TOKEN = "device-token-" + "d" * 40
ADMIN_TOKEN = "identity-admin-" + "i" * 40


def event(sequence: int = 1, device_id: str = DEVICE_A) -> dict:
    return {
        "event_id": f"event-{device_id}-{sequence}",
        "device_id": device_id,
        "sequence": sequence,
        "device_timestamp_ms": sequence * 10,
        "state": "current",
        "fault_code": None,
        "source_class": "synthetic",
        "human_data": False,
    }


def request(
    app,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    origin: str | None = None,
    host: str = "127.0.0.1:8765",
    csrf: str | None = None,
    idempotency_key: str | None = None,
    remote_addr: str = "127.0.0.1",
):
    raw = b"" if body is None else json.dumps(body).encode("utf-8")
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
        "REMOTE_ADDR": remote_addr,
        "HTTP_HOST": host,
        "wsgi.url_scheme": "http",
    }
    if token:
        environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    if origin:
        environ["HTTP_ORIGIN"] = origin
    if csrf:
        environ["HTTP_X_CSRF_TOKEN"] = csrf
    if idempotency_key:
        environ["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
    response = {}

    def start_response(status, headers):
        response["status"] = int(status.split(" ", 1)[0])
        response["headers"] = dict(headers)

    payload = b"".join(app(environ, start_response))
    response["body"] = json.loads(payload)
    return response["status"], response["body"]


class MultiUserSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "identity.sqlite3"
        self.now = [1_000.0]
        self.store = SQLiteStore(
            self.path,
            retention_seconds=3_600,
            tombstone_retention_seconds=7_200,
            audit_retention_seconds=86_400,
            clock=lambda: self.now[0],
        )
        self.identity = IdentityManager(
            self.store,
            session_ttl_seconds=60,
            password_iterations=100_000,
            clock=lambda: self.now[0],
        )
        self.device_token = DEVICE_TOKEN
        self.admin_token = ADMIN_TOKEN
        self.service = GatewayService(
            self.store,
            {
                self.device_token: Principal(
                    TENANT_A, "device", frozenset({"operational_telemetry"}),
                    frozenset({DEVICE_A}),
                ),
                self.admin_token: Principal(
                    TENANT_A, "identity_admin", frozenset({"manage_identities"}),
                    frozenset(),
                ),
            },
            identity_manager=self.identity,
        )

    def tearDown(self):
        self.temp.cleanup()

    def provision_operator(
        self,
        user_id: str,
        tenant_id: str,
        device_ids: set[str],
        profile_ids: set[str] | None = None,
    ):
        self.identity.provision_user(
            user_id=user_id,
            tenant_id=tenant_id,
            role="operator",
            password=PASSWORD,
            purposes={"view_operational_state", "replay_operational_state", "view_profile"},
            device_ids=device_ids,
            profile_ids=profile_ids or set(),
        )
        return self.identity.issue_session(user_id, PASSWORD)

    def test_multiuser_scope_isolation(self):
        alice = self.provision_operator("alice-01", TENANT_A, {DEVICE_A}, {"profile-a"})
        bob = self.provision_operator("bob-01", TENANT_B, {DEVICE_A}, {"profile-b"})
        charlie = self.provision_operator("charlie-01", TENANT_A, {DEVICE_B}, {"profile-b"})
        self.service.ingest(self.device_token, event())

        self.assertEqual(self.service.state(alice.access_token, DEVICE_A)["state"], "current")
        self.assertEqual(self.service.state(bob.access_token, DEVICE_A)["state"], "unavailable")
        with self.assertRaises(PermissionError):
            self.service.state(charlie.access_token, DEVICE_A)

        policy = AuthorizationPolicy()
        alice_identity = self.identity.authenticate(alice.access_token)
        self.assertIsNotNone(alice_identity)
        policy.authorize(
            alice_identity, role="operator", purpose="view_profile", profile_id="profile-a"
        )
        with self.assertRaises(PermissionError):
            policy.authorize(
                alice_identity, role="operator", purpose="view_profile", profile_id="profile-b"
            )

    def test_schema_v3_migrates_identity_tables(self):
        legacy_path = self.path.parent / "schema-v3.sqlite3"
        with sqlite3.connect(legacy_path) as db:
            db.execute("PRAGMA user_version=3")
        SQLiteStore(
            legacy_path,
            retention_seconds=3_600,
            tombstone_retention_seconds=7_200,
            audit_retention_seconds=86_400,
            clock=lambda: self.now[0],
        )
        with sqlite3.connect(legacy_path) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = {
                row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        self.assertEqual(version, SQLiteStore.SCHEMA_VERSION)
        self.assertTrue(
            {
                "identity_users",
                "identity_sessions",
                "security_audit",
                "device_identity_challenges",
                "device_identities",
                "device_identity_keys",
            }
            <= tables
        )

    def test_session_expiry_revocation_and_atomic_rotation(self):
        self.identity.provision_user(
            user_id="operator-02",
            tenant_id=TENANT_A,
            role="operator",
            password=PASSWORD,
            purposes={"view_operational_state"},
            device_ids={DEVICE_A},
        )
        first = self.identity.issue_session("operator-02", PASSWORD)
        self.assertIsNotNone(self.identity.authenticate(first.access_token))
        reopened_store = SQLiteStore(
            self.path,
            retention_seconds=3_600,
            tombstone_retention_seconds=7_200,
            audit_retention_seconds=86_400,
            clock=lambda: self.now[0],
        )
        reopened_identity = IdentityManager(
            reopened_store,
            session_ttl_seconds=60,
            password_iterations=100_000,
            clock=lambda: self.now[0],
        )
        self.assertIsNotNone(reopened_identity.authenticate(first.access_token))

        second = self.identity.rotate_session(first.access_token, first.csrf_token)
        self.assertIsNone(self.identity.authenticate(first.access_token))
        self.assertIsNotNone(self.identity.authenticate(second.access_token))
        self.assertFalse(self.identity.validate_csrf(first.access_token, first.csrf_token))

        self.identity.revoke_session(second.access_token, second.csrf_token)
        self.assertIsNone(self.identity.authenticate(second.access_token))

        third = self.identity.issue_session("operator-02", PASSWORD)
        self.now[0] += 61
        self.assertIsNone(self.identity.authenticate(third.access_token))

        actions = {row["action"] for row in self.store.list_security_audit(TENANT_A)}
        self.assertTrue({"session_issue", "session_rotate", "session_revoke"} <= actions)

    def test_session_rotation_requires_idempotency_key_and_rejects_replay(self):
        session = self.provision_operator("rotate-01", TENANT_A, {DEVICE_A})
        app = create_app(self.service)

        status, _ = request(
            app, "POST", "/v1/sessions/rotate", token=session.access_token,
            body={}, csrf=session.csrf_token,
        )
        self.assertEqual(status, 400)

        status, rotated = request(
            app, "POST", "/v1/sessions/rotate", token=session.access_token,
            body={}, csrf=session.csrf_token, idempotency_key="rotate-session-01",
        )
        self.assertEqual(status, 200)
        self.assertIn("access_token", rotated)

        status, replayed = request(
            app, "POST", "/v1/sessions/rotate", token=session.access_token,
            body={}, csrf=session.csrf_token, idempotency_key="rotate-session-01",
        )
        self.assertEqual(status, 409)
        self.assertNotIn("access_token", replayed)

    def test_user_provisioning_requires_and_replays_idempotency_key(self):
        app = create_app(self.service)
        user_spec = {
            "user_id": "idempotent-user-01",
            "tenant_id": TENANT_A,
            "role": "operator",
            "password": PASSWORD,
            "purposes": ["view_operational_state"],
            "device_ids": [DEVICE_A],
        }

        status, _ = request(
            app, "POST", "/v1/users", token=self.admin_token, body=user_spec,
        )
        self.assertEqual(status, 400)

        status, created = request(
            app, "POST", "/v1/users", token=self.admin_token, body=user_spec,
            idempotency_key="provision-user-01",
        )
        self.assertEqual(status, 201)

        status, replayed = request(
            app, "POST", "/v1/users", token=self.admin_token, body=user_spec,
            idempotency_key="provision-user-01",
        )
        self.assertEqual(status, 201)
        self.assertEqual(replayed, created)

        changed_spec = {**user_spec, "role": "privacy_operator"}
        status, conflict = request(
            app, "POST", "/v1/users", token=self.admin_token, body=changed_spec,
            idempotency_key="provision-user-01",
        )
        self.assertEqual(status, 409)
        self.assertIn("error", conflict)

    def test_sensitive_actions_are_audited_without_secrets(self):
        self.identity.provision_user(
            user_id="privacy-01",
            tenant_id=TENANT_A,
            role="privacy_operator",
            password=PASSWORD,
            purposes={"delete_operational_metadata"},
            device_ids={DEVICE_A},
        )
        session = self.identity.issue_session("privacy-01", PASSWORD)
        self.service.ingest(self.device_token, event())
        self.service.delete(session.access_token, DEVICE_A)

        rows = self.store.list_security_audit(TENANT_A)
        deletion = next(row for row in rows if row["action"] == "device_delete")
        self.assertEqual(deletion["actor_user_id"], "privacy-01")
        self.assertEqual(deletion["resource_id"], DEVICE_A)
        self.assertEqual(deletion["purpose"], "delete_operational_metadata")
        self.assertEqual(deletion["outcome"], "tombstoned")

        serialized = json.dumps(rows)
        self.assertNotIn(PASSWORD, serialized)
        self.assertNotIn(session.access_token, serialized)
        self.assertNotIn(session.csrf_token, serialized)
        self.assertNotIn("human_data", serialized)
        with sqlite3.connect(self.path) as db:
            token_hash, csrf_hash = db.execute(
                "SELECT token_hash, csrf_hash FROM identity_sessions WHERE session_id=?",
                (session.session_id,),
            ).fetchone()
        self.assertEqual(len(token_hash), 64)
        self.assertEqual(len(csrf_hash), 64)
        self.assertNotEqual(token_hash, session.access_token)
        self.assertNotEqual(csrf_hash, session.csrf_token)
        stored_user = self.store.get_identity_user("privacy-01")
        self.assertNotIn(PASSWORD, json.dumps({k: v for k, v in stored_user.items() if isinstance(v, str)}))

    def test_role_purpose_matrix_is_default_deny(self):
        self.identity.provision_user(
            user_id="device-user",
            tenant_id=TENANT_A,
            role="device",
            password=PASSWORD,
            purposes={"operational_telemetry"},
            device_ids={DEVICE_A},
        )
        device_session = self.identity.issue_session("device-user", PASSWORD)
        self.service.ingest(device_session.access_token, event())
        with self.assertRaises(PermissionError):
            self.service.state(device_session.access_token, DEVICE_A)
        with self.assertRaises(PermissionError):
            self.service.delete(device_session.access_token, DEVICE_A)

        operator_session = self.provision_operator(
            "operator-matrix", TENANT_A, {DEVICE_A}
        )
        self.assertEqual(self.service.state(operator_session.access_token, DEVICE_A)["state"], "current")
        with self.assertRaises(PermissionError):
            self.service.delete(operator_session.access_token, DEVICE_A)
        with self.assertRaises(PermissionError):
            self.service.ingest(operator_session.access_token, event(2))

        self.identity.provision_user(
            user_id="privacy-matrix",
            tenant_id=TENANT_A,
            role="privacy_operator",
            password=PASSWORD,
            purposes={"delete_operational_metadata"},
            device_ids={DEVICE_A},
        )
        privacy_session = self.identity.issue_session("privacy-matrix", PASSWORD)
        with self.assertRaises(PermissionError):
            self.service.state(privacy_session.access_token, DEVICE_A)
        self.assertEqual(
            self.service.delete(privacy_session.access_token, DEVICE_A)["status"],
            "tombstoned",
        )

    def test_identity_admin_least_privilege_and_duplicate_user_rejection(self):
        created = self.service.provision_user(
            self.admin_token,
            {
                "user_id": "operator-03",
                "tenant_id": TENANT_A,
                "role": "operator",
                "password": PASSWORD,
                "purposes": {"view_operational_state"},
                "device_ids": {DEVICE_A},
                "profile_ids": set(),
            },
            idempotency_key="operator-03-create",
        )
        self.assertEqual(created["user_id"], "operator-03")
        user_session = self.identity.issue_session("operator-03", PASSWORD)
        disabled = self.service.disable_user(self.admin_token, "operator-03")
        self.assertTrue(disabled["disabled"])
        self.assertIsNone(self.identity.authenticate(user_session.access_token))
        with self.assertRaises(PermissionError):
            self.service.provision_user(
                self.admin_token,
                {
                    "user_id": "other-tenant-user",
                    "tenant_id": TENANT_B,
                    "role": "operator",
                    "password": PASSWORD,
                    "purposes": {"view_operational_state"},
                    "device_ids": {DEVICE_A},
                },
                idempotency_key="cross-tenant-create",
            )
        with self.assertRaises(GatewayError):
            self.service.provision_user(
                self.admin_token,
                {
                    "user_id": "operator-03",
                    "tenant_id": TENANT_A,
                    "role": "operator",
                    "password": PASSWORD,
                    "purposes": {"view_operational_state"},
                    "device_ids": {DEVICE_A},
                },
                idempotency_key="duplicate-user-create",
            )
        with self.assertRaises(PermissionError):
            self.service.state(self.admin_token, DEVICE_A)
        with self.assertRaises(PermissionError):
            self.service.provision_user(
                self.admin_token,
                {
                    "user_id": "delegated-admin",
                    "tenant_id": TENANT_A,
                    "role": "identity_admin",
                    "password": PASSWORD,
                    "purposes": {"manage_identities"},
                },
                idempotency_key="delegated-admin-create",
            )

    def test_http_origin_csrf_login_rotation_and_revocation(self):
        app = create_app(self.service, rate_limit_per_minute=20, clock=lambda: self.now[0])
        status, _ = request(
            app,
            "POST",
            "/v1/users",
            token=self.admin_token,
            idempotency_key="operator-http-create-001",
            body={
                "user_id": "operator-http",
                "tenant_id": TENANT_A,
                "role": "operator",
                "password": PASSWORD,
                "purposes": ["view_operational_state"],
                "device_ids": [DEVICE_A],
                "profile_ids": ["profile-a"],
            },
            origin="http://127.0.0.1:8765",
        )
        self.assertEqual(status, 201)

        status, login = request(
            app,
            "POST",
            "/v1/sessions",
            idempotency_key="operator-http-login-001",
            body={"user_id": "operator-http", "password": PASSWORD},
            origin="http://127.0.0.1:8765",
        )
        self.assertEqual(status, 201)
        first_token = login["access_token"]

        status, _ = request(
            app, "POST", "/v1/sessions/rotate", token=first_token, body={},
            origin="http://127.0.0.1:8765",
        )
        self.assertEqual(status, 403)

        status, _ = request(
            app, "POST", "/v1/sessions/rotate", token=first_token, body={},
            origin="http://evil.example",
        )
        self.assertEqual(status, 403)

        status, rotated = request(
            app, "POST", "/v1/sessions/rotate", token=first_token, body={},
            origin="http://127.0.0.1:8765", csrf=login["csrf_token"],
            idempotency_key="operator-http-rotate-001",
        )
        self.assertEqual(status, 200)
        self.assertIsNone(self.identity.authenticate(first_token))

        status, result = request(
            app, "DELETE", "/v1/sessions/current", token=rotated["access_token"],
            origin="http://127.0.0.1:8765", csrf=rotated["csrf_token"],
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["revoked"])
        self.assertIsNone(self.identity.authenticate(rotated["access_token"]))

        status, disabled = request(
            app, "DELETE", "/v1/users/operator-http", token=self.admin_token,
            origin="http://127.0.0.1:8765",
        )
        self.assertEqual(status, 200)
        self.assertTrue(disabled["disabled"])
        self.assertFalse(self.store.get_identity_user("operator-http")["enabled"])

    def test_rate_limit_is_shared_across_sessions_for_one_user(self):
        self.provision_operator("operator-rate", TENANT_A, {DEVICE_A})
        first = self.identity.issue_session("operator-rate", PASSWORD)
        second = self.identity.issue_session("operator-rate", PASSWORD)
        app = create_app(self.service, rate_limit_per_minute=1, clock=lambda: self.now[0])

        status, _ = request(app, "GET", f"/v1/devices/{DEVICE_A}/state", token=first.access_token)
        self.assertEqual(status, 200)
        status, _ = request(
            app, "GET", f"/v1/devices/{DEVICE_A}/state",
            token=second.access_token, remote_addr="192.0.2.10",
        )
        self.assertEqual(status, 429)


if __name__ == "__main__":
    unittest.main()
