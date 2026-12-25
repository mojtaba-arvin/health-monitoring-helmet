from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dashboard.server import create_app
from gateway.identity import IdentityManager
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

OPERATOR_TOKEN = "profile-builder-operator-token-0123456789abcdef"
DEVICE_TOKEN = "profile-builder-device-token-0123456789abcdef"
PRIVACY_TOKEN = "profile-builder-privacy-token-0123456789abcdef"
TENANT = "profile-builder-test-tenant"


def make_profile(profile_id: str = "dashboard-profile-01") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "profile_id": profile_id,
        "revision": 1,
        "status": "DRAFT",
        "board": {
            "vendor": "UNSPECIFIED",
            "model": "Custom board",
            "revision": {
                "state": "UNVERIFIED",
                "reason": "The board revision has not been independently inspected.",
            },
        },
        "processor": {
            "vendor": "UNSPECIFIED",
            "model": "Custom MCU",
            "revision": {
                "state": "UNVERIFIED",
                "reason": "The processor revision has not been independently inspected.",
            },
        },
        "bsp": {
            "id": "unverified-custom-bsp",
            "version": "0.0.0",
            "source": "urn:profile-builder:unverified-bsp",
            "license": "UNVERIFIED",
        },
        "devices": [
            {
                "schema_version": 1,
                "device_id": "ppg-sensor-01",
                "role": "ppg",
                "vendor": "UNSPECIFIED",
                "model": "Unspecified PPG sensor",
                "hardware_revision": {
                    "state": "UNVERIFIED",
                    "reason": "The device revision has not been independently inspected.",
                },
                "driver": {
                    "id": "unverified-custom-driver",
                    "version": "0.0.0",
                    "source": "urn:profile-builder:unverified-driver",
                    "license": "UNVERIFIED",
                },
                "interfaces": [
                    {
                        "interface_id": "ppg-sensor-01-interface",
                        "kind": "spi",
                        "bus_id": "spi-0",
                        "pins": ["P0.01"],
                    }
                ],
                "capabilities": ["spi"],
                "calibration": {"required": True, "references": []},
                "unknowns": [
                    {
                        "path": "driver.implementation",
                        "state": "UNVERIFIED",
                        "reason": "Driver metadata is recorded only; no implementation is verified.",
                    }
                ],
                "provenance": {"created_by": "dashboard-operator", "sources": []},
                "extensions": {},
            }
        ],
        "bus_topology": [
            {
                "bus_id": "spi-0",
                "kind": "spi",
                "optional": False,
                "frequency_hz": 1000000,
                "addressing": "chip_select",
            }
        ],
        "pin_assignments": [
            {
                "pin_id": "P0.01",
                "signal": "MOSI",
                "direction": "output",
                "voltage_domain": "VDDIO",
                "active_low": False,
            }
        ],
        "clock_domains": [],
        "power_rails": [],
        "capabilities": {
            "available": ["spi"],
            "required": ["spi"],
            "optional": [],
        },
        "firmware_constraints": {
            "target_triples": [],
            "required_features": [],
            "forbidden_features": [],
        },
        "calibration_references": [],
        "unknowns": [
            {
                "path": "physical.board_revision",
                "state": "UNVERIFIED",
                "reason": "The draft contains no physical board evidence.",
            },
            {
                "path": "bsp.license",
                "state": "UNVERIFIED",
                "reason": "The BSP license has not been independently verified.",
            },
        ],
        "provenance": {"created_by": "dashboard-operator", "sources": []},
        "extensions": {},
    }


class DashboardProfileBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        self.identity = IdentityManager(
            self.store, session_ttl_seconds=900, password_iterations=100_000,
        )
        self.service = GatewayService(
            self.store,
            {
                DEVICE_TOKEN: Principal(
                    TENANT, "device", frozenset({"operational_telemetry"}),
                    frozenset({"helmet-01"}),
                ),
                OPERATOR_TOKEN: Principal(
                    TENANT, "operator",
                    frozenset({"view_operational_state", "replay_operational_state"}),
                    frozenset({"helmet-01"}),
                ),
                PRIVACY_TOKEN: Principal(
                    TENANT, "privacy_operator",
                    frozenset({"delete_operational_metadata"}),
                    frozenset({"helmet-01"}),
                ),
            },
            identity_manager=self.identity,
        )
        self.registry = ProfileRegistry(root / "profiles.sqlite3")
        self.app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        token: str | None = OPERATOR_TOKEN,
        payload: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        remote_addr: str = "127.0.0.1",
        auth_scheme: str = "Bearer",
        origin: str | None = None,
        csrf: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        body = raw_body
        if body is None and payload is not None:
            body = json.dumps(payload).encode("utf-8")
        if body is None:
            body = b""
        environ: dict[str, Any] = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "8765",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
            "wsgi.errors": io.StringIO(),
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json" if body else "",
            "REMOTE_ADDR": remote_addr,
            "HTTP_HOST": "localhost:8765",
        }
        if origin:
            environ["HTTP_ORIGIN"] = origin
        if csrf:
            environ["HTTP_X_CSRF_TOKEN"] = csrf
        if token:
            environ["HTTP_AUTHORIZATION"] = auth_scheme + " " + token
        captured: dict[str, Any] = {}

        def start_response(status: str, headers: list[tuple[str, str]]) -> None:
            captured["status"] = int(status.split(" ", 1)[0])
            captured["headers"] = dict(headers)

        response = b"".join(self.app(environ, start_response))
        return captured["status"], captured["headers"], response

    def json_body(self, response: bytes) -> dict[str, Any]:
        return json.loads(response.decode("utf-8"))

    def create_draft(self, profile_id: str = "dashboard-profile-01") -> dict[str, Any]:
        status, _headers, body = self.request(
            "/v1/profiles", method="POST", payload=make_profile(profile_id),
        )
        self.assertEqual(status, 201, body.decode("utf-8"))
        return self.json_body(body)

    def test_profile_session_scopes_and_csrf_are_enforced(self) -> None:
        self.create_draft("scoped-profile-01")
        self.identity.provision_user(
            user_id="profile-operator",
            tenant_id=TENANT,
            role="operator",
            password="profile operator password",
            purposes={"view_profile", "manage_profile"},
            device_ids=set(),
            profile_ids={"scoped-profile-01", "scoped-profile-new"},
        )
        session = self.identity.issue_session("profile-operator", "profile operator password")
        with self.assertRaises(PermissionError):
            self.service.state(session.access_token, "helmet-01")

        status, _headers, body = self.request(
            "/v1/profiles/scoped-profile-01", token=session.access_token,
        )
        self.assertEqual(status, 200, body.decode("utf-8"))
        status, _headers, body = self.request(
            "/v1/profiles", token=session.access_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [item["profile_id"] for item in self.json_body(body)["profiles"]],
            ["scoped-profile-01"],
        )
        status, _headers, _body = self.request(
            "/v1/profiles/dashboard-profile-01", token=session.access_token,
        )
        self.assertEqual(status, 403)

        status, _headers, _body = self.request(
            "/v1/profiles",
            method="POST",
            token=session.access_token,
            payload=make_profile("scoped-profile-new"),
            origin="http://localhost:8765",
        )
        self.assertEqual(status, 403)

        status, _headers, _body = self.request(
            "/v1/profiles",
            method="POST",
            token=session.access_token,
            payload=make_profile("scoped-profile-new"),
            origin="http://evil.example",
            csrf=session.csrf_token,
        )
        self.assertEqual(status, 403)

        status, _headers, body = self.request(
            "/v1/profiles",
            method="POST",
            token=session.access_token,
            payload=make_profile("scoped-profile-new"),
            origin="http://localhost:8765",
            csrf=session.csrf_token,
        )
        self.assertEqual(status, 201, body.decode("utf-8"))
        self.assertEqual(self.json_body(body)["created_by"], "profile-operator")
        audit_rows = self.store.list_security_audit(TENANT)
        self.assertTrue(
            any(
                row["action"] == "profile_access"
                and row["actor_user_id"] == "profile-operator"
                and row["resource_id"] == "scoped-profile-new"
                and row["purpose"] == "manage_profile"
                for row in audit_rows
            )
        )

    def test_cross_tenant_session_cannot_read_foreign_profile_even_with_profile_grant(self) -> None:
        self.create_draft("tenant-a-private-profile")
        self.identity.provision_user(
            user_id="tenant-b-profile-operator",
            tenant_id="tenant-b",
            role="operator",
            password="tenant b profile password",
            purposes={"view_profile", "manage_profile"},
            device_ids=set(),
            profile_ids={"tenant-a-private-profile"},
        )
        session = self.identity.issue_session(
            "tenant-b-profile-operator", "tenant b profile password",
        )

        status, _headers, body = self.request(
            "/v1/profiles/tenant-a-private-profile",
            token=session.access_token,
        )
        self.assertEqual(status, 404, body.decode("utf-8"))

        status, _headers, body = self.request(
            "/v1/profiles",
            token=session.access_token,
        )
        self.assertEqual(status, 200, body.decode("utf-8"))
        self.assertEqual(self.json_body(body)["profiles"], [])

        status, _headers, body = self.request(
            "/v1/profiles/tenant-a-private-profile/driver-catalog",
            token=session.access_token,
        )
        self.assertEqual(status, 404, body.decode("utf-8"))

    def test_profile_builder_creates_valid_draft(self) -> None:
        result = self.create_draft()
        self.assertEqual(result["profile"]["profile_id"], "dashboard-profile-01")
        self.assertEqual(result["status"], "DRAFT")
        self.assertEqual(result["revision"], 1)
        self.assertTrue(result["sha256"])
        self.assertTrue(result["schema_sha256"])
        self.assertEqual(result["created_by"], "dashboard-operator")

        status, _headers, body = self.request("/v1/profiles/dashboard-profile-01")
        self.assertEqual(status, 200)
        saved = self.json_body(body)
        self.assertEqual(saved["profile"]["devices"][0]["role"], "ppg")
        self.assertEqual(saved["status"], "DRAFT")

    def test_profile_builder_blocks_unsafe_activation(self) -> None:
        self.create_draft()
        status, _headers, body = self.request(
            "/v1/profiles/dashboard-profile-01/selection-check",
            method="POST",
            payload={},
        )
        self.assertEqual(status, 409)
        self.assertFalse(self.json_body(body)["eligible"])
        self.assertEqual(self.json_body(body)["required_status"], "TARGET_BUILD_VERIFIED")

        status, _headers, body = self.request(
            "/v1/profiles/dashboard-profile-01/activate",
            method="POST",
            payload={},
        )
        self.assertEqual(status, 409)
        self.assertFalse(self.json_body(body)["activated"])

    def test_profile_builder_rejects_non_draft_status_and_non_initial_revision(self) -> None:
        profile = make_profile("dashboard-profile-forged")
        profile["status"] = "TARGET_BUILD_VERIFIED"
        status, _headers, body = self.request("/v1/profiles", method="POST", payload=profile)
        self.assertEqual(status, 409)
        self.assertIn("DRAFT", self.json_body(body)["error"])

        profile = make_profile("dashboard-profile-revision")
        profile["revision"] = 2
        status, _headers, body = self.request("/v1/profiles", method="POST", payload=profile)
        self.assertEqual(status, 409)
        self.assertIn("revision 1", self.json_body(body)["error"])

    def test_profile_builder_requires_operator_token_and_loopback(self) -> None:
        status, _headers, _body = self.request("/v1/profiles", token=None)
        self.assertEqual(status, 401)

        status, _headers, _body = self.request(
            "/v1/profiles", token=DEVICE_TOKEN,
        )
        self.assertEqual(status, 403)

        status, _headers, _body = self.request(
            "/v1/profiles", auth_scheme="bearer",
        )
        self.assertEqual(status, 200)

        status, _headers, _body = self.request(
            "/v1/profiles", remote_addr="203.0.113.10",
        )
        self.assertEqual(status, 403)

    def test_profile_builder_import_export_round_trip_creates_new_draft(self) -> None:
        self.create_draft()
        status, headers, body = self.request(
            "/v1/profiles/dashboard-profile-01/export",
        )
        self.assertEqual(status, 200)
        self.assertIn("attachment;", headers.get("Content-Disposition", ""))
        exported = self.json_body(body)["export"]

        status, _headers, body = self.request(
            "/v1/profiles/import",
            method="POST",
            payload={"payload": exported, "new_profile_id": "dashboard-profile-copy"},
        )
        self.assertEqual(status, 201, body.decode("utf-8"))
        imported = self.json_body(body)
        self.assertEqual(imported["profile"]["profile_id"], "dashboard-profile-copy")
        self.assertEqual(imported["status"], "DRAFT")

    def test_profile_builder_compatibility_preview_is_declarative_only(self) -> None:
        self.create_draft()
        status, _headers, body = self.request(
            "/v1/profiles/dashboard-profile-01/compatibility-preview",
        )
        self.assertEqual(status, 200)
        preview = self.json_body(body)
        self.assertEqual(preview["mode"], "DECLARATIVE_ONLY")
        self.assertFalse(preview["native_resolver_invoked"])
        self.assertEqual(preview["physical_support"], "NOT_ESTABLISHED")
        self.assertTrue(preview["drivers"])
        self.assertEqual(preview["drivers"][0]["implementation"], "UNVERIFIED")

    def test_profile_builder_rejects_duplicate_json_keys(self) -> None:
        raw = b'{"profile_id":"first","profile_id":"second"}'
        status, _headers, body = self.request(
            "/v1/profiles", method="POST", raw_body=raw,
        )
        self.assertEqual(status, 400)
        self.assertIn("duplicate JSON key", self.json_body(body)["error"])

    def test_profile_builder_serves_page_and_allowlisted_assets_with_security_headers(self) -> None:
        for path, expected_type in (
            ("/profile-builder", "text/html"),
            ("/profile_builder.js", "text/javascript"),
            ("/profile_builder.css", "text/css"),
            ("/transport_setup.js", "text/javascript"),
            ("/transport_setup.css", "text/css"),
        ):
            status, headers, body = self.request(path, token=None)
            self.assertEqual(status, 200, path)
            self.assertIn(expected_type, headers.get("Content-Type", ""))
            self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertTrue(body)

        status, _headers, _body = self.request("/../../etc/passwd", token=None)
        self.assertNotEqual(status, 200)

    def test_profile_builder_rate_limits_operator_api(self) -> None:
        limited = create_app(
            self.service,
            rate_limit_per_minute=1,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
        )

        def invoke() -> int:
            environ = {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": "/v1/profiles",
                "QUERY_STRING": "",
                "SERVER_NAME": "localhost",
                "SERVER_PORT": "8765",
                "SERVER_PROTOCOL": "HTTP/1.1",
                "wsgi.version": (1, 0),
                "wsgi.url_scheme": "http",
                "wsgi.input": io.BytesIO(b""),
                "wsgi.errors": io.StringIO(),
                "wsgi.multithread": False,
                "wsgi.multiprocess": False,
                "wsgi.run_once": False,
                "CONTENT_LENGTH": "0",
                "CONTENT_TYPE": "",
                "REMOTE_ADDR": "127.0.0.1",
                "HTTP_AUTHORIZATION": "Bearer " + OPERATOR_TOKEN,
            }
            captured: dict[str, int] = {}

            def start_response(status: str, _headers: list[tuple[str, str]]) -> None:
                captured["status"] = int(status.split(" ", 1)[0])

            b"".join(limited(environ, start_response))
            return captured["status"]

        self.assertEqual(invoke(), 200)
        self.assertEqual(invoke(), 429)

    def test_profile_builder_ui_does_not_persist_tokens_or_use_unsafe_html(self) -> None:
        root = Path(__file__).resolve().parents[1] / "dashboard"
        script = (root / "profile_builder.js").read_text(encoding="utf-8")
        template = (root / "templates" / "profile_builder.html").read_text(encoding="utf-8")
        readme = (root / "README.md").read_text(encoding="utf-8")
        csv_match = re.search(r"function csv\(value\)\s*\{(.*?)\n  \}", script, re.DOTALL)
        self.assertIsNotNone(csv_match)
        csv_body = csv_match.group(1)
        self.assertIn("const items", csv_body)
        self.assertIn(r".split(/[,\n]/)", csv_body)
        self.assertIn("return Array.from(new Set(items));", csv_body)
        self.assertLess(csv_body.index(".filter(Boolean)"), csv_body.index("return Array.from"))
        self.assertIn("~/.health-monitoring-helmet/profile-registry.sqlite3", readme)
        self.assertIn("GATEWAY_PROFILE_DB_PATH", readme)
        self.assertNotIn("repository root. Keep this database outside version control", readme)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("outerHTML", script)
        self.assertNotIn("eval(", script)
        self.assertNotIn("new Function", script)
        self.assertNotRegex(template, re.compile(r"<script(?![^>]*\bsrc=)", re.IGNORECASE))
        self.assertIn('id="profile-connect-form" method="post" action="/profile-builder"', template)
        self.assertIn('id="profile-form" method="post" action="/profile-builder"', template)
        self.assertIn('aria-live="polite"', template)
        self.assertIn('aria-label="Profile builder stages"', template)
        self.assertIn("Do not enter patient data", template)
        self.assertIn("org.health-monitoring-helmet.transport.v1", script)
        self.assertIn("HelmetTransportSetup.init", script)
        self.assertIn("data-transport-setup", template)
        self.assertNotIn("localStorage", (root / "transport_setup" / "transport_setup.js").read_text(encoding="utf-8"))


    def test_profile_simulation_preview_is_deterministic_and_non_hil(self) -> None:
        self.create_draft("simulation-profile-01")
        status, _headers, body = self.request(
            "/v1/profiles/simulation-profile-01/simulation-preview",
        )
        self.assertEqual(status, 200, body.decode("utf-8"))
        first = self.json_body(body)
        self.assertEqual(first["profile_id"], "simulation-profile-01")
        self.assertEqual(first["profile_revision"], 1)
        self.assertEqual(first["simulation"]["frame_count"], 32)
        self.assertTrue(first["simulation"]["deterministic"])
        self.assertEqual(first["evidence"]["evidence_class"], "SIMULATED")
        self.assertEqual(first["evidence"]["evidence_origin"], "simulator")
        self.assertFalse(first["evidence"]["physical_hil_eligible"])
        self.assertEqual(len(first["frames"]), 32)
        self.assertEqual(first["hardware"]["devices"][0]["device_id"], "ppg-sensor-01")

        status, _headers, replay_body = self.request(
            "/v1/profiles/simulation-profile-01/simulation-preview",
        )
        self.assertEqual(status, 200, replay_body.decode("utf-8"))
        self.assertEqual(self.json_body(replay_body), first)

    def test_profile_simulation_preview_is_scoped_and_unknown_profiles_are_hidden(self) -> None:
        self.create_draft("simulation-profile-02")
        status, _headers, body = self.request(
            "/v1/profiles/does-not-exist/simulation-preview",
        )
        self.assertEqual(status, 404, body.decode("utf-8"))


    def test_transport_preview_uses_saved_profile_extension_and_native_selector(self) -> None:
        profile = make_profile("transport-profile-01")
        profile["extensions"] = {
            "org.health-monitoring-helmet.transport.v1": {
                "schema_version": 1,
                "supported_transports": ["ble", "wifi"],
                "policy": {
                    "version": 1,
                    "priority": ["ble", "wifi", "lte", "lora"],
                    "preference": "configured_order",
                    "allow_degraded": True,
                    "minimum_quality_percent": None,
                    "minimum_confidence_percent": None,
                    "minimum_bandwidth_kbps": None,
                    "maximum_latency_ms": None,
                    "required_payload_bytes": 32,
                    "cost_scores": [4, 3, 2, 1],
                    "power_scores": [1, 2, 3, 4],
                },
            },
        }
        created_status, _headers, created_body = self.request(
            "/v1/profiles", method="POST", payload=profile,
        )
        self.assertEqual(created_status, 201, created_body.decode("utf-8"))
        fake_result = {
            "schema_version": 1,
            "selector_version": "1.0.0",
            "status": "selected",
            "scope": "SOFTWARE_SIMULATION_ONLY",
            "mode": "auto",
            "requested_transport": None,
            "profile_compatibility": ["ble", "wifi"],
            "policy_version": 1,
            "reason_code": "configured_priority",
            "selected": {
                "transport": "ble",
                "quality_percent": 87,
                "confidence_percent": 82,
                "latency_ms": 18,
                "bandwidth_kbps": 256,
                "evidence_scope": "SOFTWARE_SIMULATION_ONLY",
            },
            "rejected_alternatives": [],
            "provider_statuses": [{}, {}, {}, {}],
            "physical_support": "NOT_ESTABLISHED",
            "hardware_activation": "NOT_PERFORMED",
            "profile_id": "transport-profile-01",
            "profile_revision": 1,
            "profile_sha256": "a" * 64,
            "native_selector_invoked": True,
        }
        with patch(
            "dashboard.server._run_native_transport_selector",
            return_value=("200 OK", fake_result),
        ) as native_selector:
            status, _headers, body = self.request(
                "/v1/profiles/transport-profile-01/transport-selection-preview",
                method="POST",
                payload={"mode": "auto", "requested_transport": None},
            )
        self.assertEqual(status, 200, body.decode("utf-8"))
        result = self.json_body(body)
        self.assertEqual(result["selected"]["transport"], "ble")
        self.assertEqual(result["profile_revision"], 1)
        native_selector.assert_called_once()
        kwargs = native_selector.call_args.kwargs
        self.assertEqual(kwargs["mode"], "auto")
        self.assertIsNone(kwargs["requested_transport"])
        self.assertEqual(
            kwargs["profile"]["extensions"]["org.health-monitoring-helmet.transport.v1"]["supported_transports"],
            ["ble", "wifi"],
        )

    def test_transport_preview_fails_closed_without_profile_extension(self) -> None:
        profile = make_profile("transport-profile-no-extension")
        status, _headers, created_body = self.request(
            "/v1/profiles", method="POST", payload=profile,
        )
        self.assertEqual(status, 201, created_body.decode("utf-8"))
        with patch("dashboard.server._run_native_transport_selector") as native_selector:
            status, _headers, body = self.request(
                "/v1/profiles/transport-profile-no-extension/transport-selection-preview",
                method="POST",
                payload={"mode": "auto", "requested_transport": None},
            )
        self.assertEqual(status, 422)
        self.assertEqual(self.json_body(body)["code"], "TRANSPORT_PROFILE_EXTENSION_MISSING")
        native_selector.assert_not_called()

    def test_transport_preview_rejects_manual_mode_without_explicit_transport(self) -> None:
        profile = make_profile("transport-profile-manual")
        profile["extensions"] = {
            "org.health-monitoring-helmet.transport.v1": {
                "schema_version": 1,
                "supported_transports": ["ble"],
                "policy": {},
            },
        }
        status, _headers, created_body = self.request(
            "/v1/profiles", method="POST", payload=profile,
        )
        self.assertEqual(status, 201, created_body.decode("utf-8"))
        status, _headers, body = self.request(
            "/v1/profiles/transport-profile-manual/transport-selection-preview",
            method="POST",
            payload={"mode": "manual", "requested_transport": None},
        )
        self.assertEqual(status, 400)
        self.assertIn("manual mode requires", self.json_body(body)["error"])

    def test_transport_setup_assets_and_diagnostics_component_are_served(self) -> None:
        for path, expected_type in (
            ("/transport_setup.js", "text/javascript"),
            ("/transport_setup.css", "text/css"),
            ("/device-diagnostics", "text/html"),
        ):
            status, headers, body = self.request(path, token=None)
            self.assertEqual(status, 200, path)
            self.assertIn(expected_type, headers.get("Content-Type", ""))
            self.assertTrue(body)
        self.assertIn(b"data-transport-setup", body)

if __name__ == "__main__":
    unittest.main()
