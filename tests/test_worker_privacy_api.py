from __future__ import annotations

import io
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from api.contracts import ROUTES
from api.versioning import resolve_public_route
from central.app import create_app
from central.incidents import IncidentManager
from central.service import CentralService
from central.store import CentralStore
from gateway.authorization import ROLE_PURPOSES
from gateway.identity import IdentityManager
from gateway.store import SQLiteStore as GatewaySQLiteStore


class WorkerPrivacyApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="helmet-worker-privacy-")
        self.root = Path(self.temporary.name)
        self.clock = [1_800_000_000.0]
        self.gateway_store = GatewaySQLiteStore(
            self.root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            audit_retention_seconds=3600,
        )
        self.identity = IdentityManager(
            self.gateway_store, session_ttl_seconds=900, clock=lambda: self.clock[0]
        )
        self.identity.provision_user(
            user_id="worker-a",
            tenant_id="tenant-a",
            role="worker",
            password="worker-password-123!",
            purposes=ROLE_PURPOSES["worker"],
            device_ids={"device-a"},
            site_ids={"site-a"},
        )
        self.worker_token = self.identity.issue_session(
            "worker-a", "worker-password-123!"
        ).access_token
        self.central_store = CentralStore(
            self.root / "central.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        self.service = CentralService(self.central_store)
        self.incidents = IncidentManager(
            self.root / "incidents.sqlite3",
            {},
            worker_identity_manager=self.identity,
            retention_seconds=3600,
            clock=lambda: self.clock[0],
        )
        self.app = create_app(
            self.service,
            incident_manager=self.incidents,
            allowed_browser_origins=frozenset({"https://worker.example"}),
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        payload: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict:
        raw = json.dumps(payload).encode("utf-8") if payload is not None else b""
        route, _, query = path.partition("?")
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": route,
            "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_HOST": "worker.example",
            "wsgi.url_scheme": "https",
        }
        if payload is not None:
            environ["CONTENT_TYPE"] = "application/json"
        if token is not None:
            environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        for name, value in (headers or {}).items():
            environ["HTTP_" + name.upper().replace("-", "_")] = value
        captured: dict = {}

        def start_response(status, response_headers):
            captured["status"] = status
            captured["headers"] = dict(response_headers)

        response = b"".join(self.app(environ, start_response))
        captured["payload"] = json.loads(response) if response else None
        return captured

    def _provision_second_worker(self) -> str:
        self.identity.provision_user(
            user_id="worker-b",
            tenant_id="tenant-a",
            role="worker",
            password="worker-password-456!",
            purposes=ROLE_PURPOSES["worker"],
            device_ids={"device-b"},
            site_ids={"site-b"},
        )
        return self.identity.issue_session(
            "worker-b", "worker-password-456!"
        ).access_token

    def test_worker_privacy_summary_is_derived_from_authenticated_assignment_scope(self) -> None:
        response = self._request("GET", "/api/v1/worker/privacy-summary", token=self.worker_token)
        self.assertEqual("200 OK", response["status"])
        summary = response["payload"]
        self.assertEqual("worker", summary["role"])
        self.assertEqual("One assigned site only", summary["site_scope"])
        self.assertEqual("One assigned helmet only", summary["device_scope"])
        self.assertIn("no responder incident queue", summary["incident_scope"])
        self.assertEqual(["gateway", "central"], [item["service"] for item in summary["data_recipients"]])
        self.assertEqual([], summary["external_recipients"])
        self.assertTrue(summary["alert_only_mode"])
        self.assertFalse(summary["human_data_enabled"])
        self.assertFalse(summary["optional_diagnostics_transmission_allowed"])
        self.assertEqual("ALERT_ONLY_MODE", summary["optional_diagnostics_block_reason"])
        serialized = json.dumps(summary)
        for private_value in ("worker-a", "tenant-a", "site-a", "device-a", "subject_ref"):
            self.assertNotIn(private_value, serialized)

    def test_worker_consent_receipts_are_versioned_scoped_and_revocable(self) -> None:
        created = self._request(
            "POST",
            "/api/v1/worker/privacy-consents",
            token=self.worker_token,
            payload={"purpose": "optional_diagnostics"},
        )
        self.assertEqual("201 Created", created["status"])
        consent = created["payload"]
        self.assertEqual("active", consent["status"])
        self.assertEqual("optional_diagnostics", consent["purpose"])
        self.assertEqual("worker-privacy-v1", consent["consent_text_version"])
        self.assertEqual(["assigned_device_optional_diagnostics"], consent["scope"])
        self.assertEqual(["central"], consent["recipients"])
        self.assertNotIn("subject_ref", consent)
        listed = self._request("GET", "/api/v1/worker/privacy-consents", token=self.worker_token)
        self.assertEqual("200 OK", listed["status"])
        self.assertEqual([consent["consent_id"]], [item["consent_id"] for item in listed["payload"]["consents"]])
        replay = self._request(
            "POST",
            "/api/v1/worker/privacy-consents",
            token=self.worker_token,
            payload={"purpose": "optional_diagnostics"},
        )
        self.assertEqual("200 OK", replay["status"])
        self.assertEqual(consent["consent_id"], replay["payload"]["consent_id"])
        self.assertTrue(replay["payload"]["idempotent_replay"])
        revoked = self._request(
            "POST",
            f"/api/v1/worker/privacy-consents/{consent['consent_id']}/revocation",
            token=self.worker_token,
            payload={},
        )
        self.assertEqual("200 OK", revoked["status"])
        self.assertEqual("revoked", revoked["payload"]["status"])
        summary = self._request("GET", "/api/v1/worker/privacy-summary", token=self.worker_token)
        self.assertEqual("revoked", summary["payload"]["optional_diagnostics_consent_status"])
        self.assertFalse(summary["payload"]["optional_diagnostics_transmission_allowed"])

    def test_worker_cannot_enable_optional_diagnostics_while_alert_only_mode_is_active(self) -> None:
        created = self._request(
            "POST",
            "/api/v1/worker/privacy-consents",
            token=self.worker_token,
            payload={"purpose": "optional_diagnostics"},
        )
        self.assertEqual("201 Created", created["status"])
        summary = self._request("GET", "/api/v1/worker/privacy-summary", token=self.worker_token)
        self.assertTrue(summary["payload"]["alert_only_mode"])
        self.assertFalse(summary["payload"]["human_data_enabled"])
        self.assertFalse(summary["payload"]["optional_diagnostics_transmission_allowed"])
        self.assertEqual("ALERT_ONLY_MODE", summary["payload"]["optional_diagnostics_block_reason"])

    def test_worker_consent_receipts_are_isolated_between_workers(self) -> None:
        created = self._request(
            "POST",
            "/api/v1/worker/privacy-consents",
            token=self.worker_token,
            payload={"purpose": "optional_diagnostics"},
        )
        token_b = self._provision_second_worker()
        other_list = self._request("GET", "/api/v1/worker/privacy-consents", token=token_b)
        self.assertEqual("200 OK", other_list["status"])
        self.assertEqual([], other_list["payload"]["consents"])
        cross_revoke = self._request(
            "POST",
            f"/api/v1/worker/privacy-consents/{created['payload']['consent_id']}/revocation",
            token=token_b,
            payload={},
        )
        self.assertEqual("403 Forbidden", cross_revoke["status"])

    def test_worker_erasure_request_is_idempotent_and_requires_review(self) -> None:
        key = "worker-erasure-request-0001"
        created = self._request(
            "POST",
            "/api/v1/worker/data-rights/erasure-requests",
            token=self.worker_token,
            payload={},
            headers={"Idempotency-Key": key},
        )
        self.assertEqual("201 Created", created["status"])
        request = created["payload"]
        self.assertEqual("pending_review", request["status"])
        self.assertIn("no data has been deleted", request["message"])
        replay = self._request(
            "POST",
            "/api/v1/worker/data-rights/erasure-requests",
            token=self.worker_token,
            payload={},
            headers={"Idempotency-Key": key},
        )
        self.assertEqual("200 OK", replay["status"])
        self.assertEqual(request["request_id"], replay["payload"]["request_id"])
        self.assertTrue(replay["payload"]["idempotent_replay"])
        readback = self._request(
            "GET",
            f"/api/v1/worker/data-rights/erasure-requests/{request['request_id']}",
            token=self.worker_token,
        )
        self.assertEqual("200 OK", readback["status"])
        self.assertEqual("pending_review", readback["payload"]["status"])
        for field in ("worker_id", "site_id", "device_id", "tenant_id"):
            self.assertNotIn(field, readback["payload"])
        with sqlite3.connect(self.root / "incidents.sqlite3") as db:
            columns = [row[1] for row in db.execute("PRAGMA table_info(worker_privacy_audit)")]
            self.assertNotIn("worker_id", columns)
            self.assertNotIn("tenant_id", columns)
            self.assertNotIn("site_id", columns)
            self.assertNotIn("device_id", columns)
            audit = db.execute(
                "SELECT subject_ref, purpose, resource_id, outcome FROM worker_privacy_audit"
            ).fetchone()
            self.assertIsNotNone(audit)
            self.assertRegex(audit[0], r"^subj_[a-f0-9]{64}$")
            self.assertEqual(("request_data_erasure", request["request_id"], "pending_review"), audit[1:])

    def test_worker_erasure_request_readback_is_worker_and_device_scoped(self) -> None:
        created = self._request(
            "POST",
            "/api/v1/worker/data-rights/erasure-requests",
            token=self.worker_token,
            payload={},
            headers={"Idempotency-Key": "worker-erasure-request-0002"},
        )
        token_b = self._provision_second_worker()
        readback = self._request(
            "GET",
            f"/api/v1/worker/data-rights/erasure-requests/{created['payload']['request_id']}",
            token=token_b,
        )
        self.assertEqual("403 Forbidden", readback["status"])

    def test_worker_privacy_subject_reference_is_random_and_stored_in_identity_store(self) -> None:
        principal = self.identity.authenticate(self.worker_token)
        first = self.identity.get_or_create_privacy_subject_ref(principal)
        second = self.identity.get_or_create_privacy_subject_ref(principal)
        self.assertEqual(first, second)
        self.assertRegex(first, re.compile(r"^subj_[a-f0-9]{64}$"))
        self.assertNotIn("worker-a", first)
        with sqlite3.connect(self.root / "gateway.sqlite3") as db:
            stored = db.execute(
                "SELECT subject_ref FROM worker_privacy_subject_refs WHERE tenant_id=? AND worker_id=?",
                ("tenant-a", "worker-a"),
            ).fetchone()
        self.assertEqual(first, stored[0])
        other = self._provision_second_worker()
        other_ref = self.identity.get_or_create_privacy_subject_ref(self.identity.authenticate(other))
        self.assertNotEqual(first, other_ref)

    def test_worker_role_receives_request_capability_but_not_deletion_authority(self) -> None:
        principal = self.identity.authenticate(self.worker_token)
        self.assertIn("request_data_erasure", principal.purposes)
        self.assertNotIn("delete_operational_metadata", principal.purposes)
        self.assertNotIn("delete_operational_metadata", ROLE_PURPOSES["worker"])

    def test_worker_privacy_api_contract_is_in_openapi_and_golden_vectors(self) -> None:
        root = Path(__file__).resolve().parents[1]
        spec = json.loads((root / "schemas" / "api" / "central-openapi-3.1.json").read_text(encoding="utf-8"))
        expected = {
            "/api/v1/worker/privacy-summary": ("get", "readWorkerPrivacySummary"),
            "/api/v1/worker/privacy-consents": ("get", "listWorkerPrivacyConsents"),
            "/api/v1/worker/privacy-consents/{consent_id}/revocation": ("post", "revokeWorkerPrivacyConsent"),
            "/api/v1/worker/data-rights/erasure-requests": ("post", "createWorkerErasureRequest"),
            "/api/v1/worker/data-rights/erasure-requests/{request_id}": ("get", "readWorkerErasureRequest"),
        }
        for path, (method, operation_id) in expected.items():
            self.assertEqual(operation_id, spec["paths"][path][method]["operationId"])
        self.assertEqual(
            "createWorkerPrivacyConsent",
            spec["paths"]["/api/v1/worker/privacy-consents"]["post"]["operationId"],
        )
        vectors = json.loads((root / "tests" / "contracts" / "v1" / "golden-vectors.json").read_text(encoding="utf-8"))
        self.assertIn("worker_privacy_consent", vectors["vectors"])
        self.assertIn("worker_erasure_request", vectors["vectors"])
        vector_operations = {route["operation_id"] for route in vectors["client_routes"]["worker"]}
        self.assertTrue({operation for _, operation in expected.values()} <= vector_operations)

    def test_worker_privacy_api_routes_are_versioned_and_documented(self) -> None:
        expected = {
            "readWorkerPrivacySummary",
            "listWorkerPrivacyConsents",
            "createWorkerPrivacyConsent",
            "revokeWorkerPrivacyConsent",
            "createWorkerErasureRequest",
            "readWorkerErasureRequest",
        }
        self.assertTrue(expected <= {route.operation_id for route in ROUTES})
        self.assertIsNotNone(resolve_public_route("central", "GET", "/api/v1/worker/privacy-summary"))
        self.assertIsNotNone(resolve_public_route(
            "central", "GET", "/api/v1/worker/data-rights/erasure-requests/wdreq_0123456789abcdef0123456789abcdef"
        ))
        docs = (Path(__file__).resolve().parents[1] / "docs" / "worker-api-v1.md").read_text(encoding="utf-8")
        self.assertIn("/api/v1/worker/privacy-summary", docs)
        self.assertIn("/api/v1/worker/data-rights/erasure-requests", docs)


if __name__ == "__main__":
    unittest.main()
