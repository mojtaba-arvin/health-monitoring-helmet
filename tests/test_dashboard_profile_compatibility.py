from __future__ import annotations

import io
import json
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch
from typing import Any

from dashboard import server
from dashboard.server import create_app
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

OPERATOR_TOKEN = "native-resolver-operator-token-0123456789abcdef"
DEVICE_TOKEN = "native-resolver-device-token-0123456789abcdef"
PRIVACY_TOKEN = "native-resolver-privacy-token-0123456789abcdef"
TENANT = "native-resolver-test-tenant"


def make_profile(profile_id: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "profile_id": profile_id,
        "revision": 1,
        "status": "DRAFT",
        "board": {
            "vendor": "Example",
            "model": "Reference board",
            "revision": {"state": "UNVERIFIED", "reason": "Not physically inspected."},
        },
        "processor": {
            "vendor": "Example",
            "model": "Reference MCU",
            "revision": {"state": "UNVERIFIED", "reason": "Not physically inspected."},
        },
        "bsp": {
            "id": "example-bsp",
            "version": "1.0.0",
            "source": "https://example.invalid/bsp",
            "license": "Apache-2.0",
        },
        "devices": [
            {
                "schema_version": 1,
                "device_id": "ppg-front",
                "role": "ppg",
                "vendor": "Example",
                "model": "PPG sensor",
                "hardware_revision": {"state": "UNVERIFIED", "reason": "Not inspected."},
                "driver": {
                    "id": "example-ppg",
                    "version": "1.0.0",
                    "source": "https://example.invalid/driver",
                    "license": "Apache-2.0",
                },
                "interfaces": [
                    {
                        "interface_id": "ppg-spi",
                        "kind": "spi",
                        "bus_id": "spi-0",
                        "pins": ["P0.01"],
                        "clock_hz": 1_000_000,
                    }
                ],
                "capabilities": ["spi"],
                "calibration": {"required": False, "references": []},
                "unknowns": [],
                "provenance": {"created_by": "dashboard-operator", "sources": []},
                "extensions": {},
            }
        ],
        "bus_topology": [
            {
                "bus_id": "spi-0",
                "kind": "spi",
                "optional": False,
                "frequency_hz": 8_000_000,
                "addressing": "chip_select",
            }
        ],
        "pin_assignments": [
            {
                "pin_id": "P0.01",
                "signal": "CS",
                "direction": "output",
                "voltage_domain": "1v8",
                "active_low": False,
            }
        ],
        "clock_domains": [],
        "power_rails": [],
        "capabilities": {"available": ["spi"], "required": ["spi"], "optional": []},
        "firmware_constraints": {
            "target_triples": [],
            "required_features": [],
            "forbidden_features": [],
        },
        "calibration_references": [],
        "unknowns": [],
        "provenance": {"created_by": "dashboard-operator", "sources": []},
        "extensions": {},
    }


class DashboardNativeCompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        self.service = GatewayService(
            store,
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
        )
        self.registry = ProfileRegistry(root / "profiles.sqlite3")
        self.resolver = root / "helmet-py"
        self.resolver.write_text(textwrap.dedent("""\
            #!/usr/bin/env python3
            import json
            import sys

            request = json.load(sys.stdin)
            profile_id = request["profile"]["profile_id"]
            status = "compatible"
            diagnostics = []
            counts = {"errors": 0, "warnings": 0, "indeterminate": 0}
            if profile_id.endswith("incompatible"):
                status = "incompatible"
                counts["errors"] = 1
                diagnostics = [{
                    "code": "MISSING_BUS",
                    "severity": "error",
                    "role": "ppg",
                    "resource": "spi-0",
                    "message": "A required bus is not declared.",
                }]
            elif profile_id.endswith("indeterminate"):
                status = "indeterminate"
                counts["indeterminate"] = 1
                diagnostics = [{
                    "code": "RAIL_VOLTAGE_UNKNOWN",
                    "severity": "indeterminate",
                    "role": "ppg",
                    "resource": "sensor-rail",
                    "message": "The power-rail voltage is unknown.",
                }]
            version = "0.9.0" if profile_id.endswith("bad-version") else "1.1.0"
            driver_query = request.get("requirements", {}).get("driver_query")
            driver_catalog = {"status": "empty", "entries": [], "resolution": None}
            if driver_query:
                driver_catalog = {
                    "status": "available",
                    "entries": [{
                        "driver_id": driver_query["driver_id"], "version": driver_query["version"],
                        "vendor": "Example", "model": "PPG driver",
                        "source_url": "https://example.invalid/driver", "source_revision": "a" * 40,
                        "supported_roles": ["ppg"], "supported_interfaces": ["spi"],
                        "license_spdx": "Apache-2.0", "conformance": "HOST_TESTED",
                        "profile_schema": {"minimum": 1, "maximum": 1},
                        "minimum_bus_frequency_hz": 1_000_000, "known_limitations": [],
                    }],
                    "resolution": {
                        "status": "resolved", "bus_id": "spi-0",
                        "driver_id": driver_query["driver_id"], "version": driver_query["version"],
                        "source_revision": "a" * 40, "source_url": "https://example.invalid/driver",
                        "conformance": "HOST_TESTED", "license_spdx": "Apache-2.0",
                    },
                }
            response = {
                "schema_version": 1,
                "resolver_version": version,
                "profile_sha256": request["profile_sha256"],
                "status": status,
                "startup_allowed": status == "compatible",
                "counts": counts,
                "overflowed": False,
                "diagnostics": diagnostics,
                "driver_catalog": driver_catalog,
            }
            print(json.dumps(response, separators=(",", ":")))
        """), encoding="utf-8")
        self.resolver.chmod(0o700)
        self.app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=str(self.resolver),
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
        remote_addr: str = "127.0.0.1",
    ) -> tuple[int, dict[str, str], bytes]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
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
        }
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        captured: dict[str, Any] = {}

        def start_response(status: str, headers: list[tuple[str, str]]) -> None:
            captured["status"] = int(status.split(" ", 1)[0])
            captured["headers"] = dict(headers)

        response = b"".join(self.app(environ, start_response))
        return captured["status"], captured["headers"], response

    def json_body(self, body: bytes) -> dict[str, Any]:
        return json.loads(body.decode("utf-8"))

    def create_draft(self, profile_id: str) -> dict[str, Any]:
        status, _headers, body = self.request(
            "/v1/profiles", method="POST", payload=make_profile(profile_id),
        )
        self.assertEqual(status, 201, body.decode("utf-8"))
        return self.json_body(body)

    def resolve(self, profile_id: str) -> tuple[int, dict[str, Any]]:
        self.create_draft(profile_id)
        status, _headers, body = self.request(
            f"/v1/profiles/{profile_id}/native-compatibility",
            method="POST",
            payload={
                "requirements": {
                    "required_device_roles": ["ppg"],
                    "required_capabilities": ["spi"],
                    "optional_capabilities": [],
                }
            },
        )
        return status, self.json_body(body)

    def test_native_resolver_compatible(self) -> None:
        status, result = self.resolve("native-compatible")
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "compatible")
        self.assertTrue(result["startup_allowed"])
        self.assertTrue(result["native_resolver_invoked"])
        self.assertEqual(result["physical_support"], "NOT_ESTABLISHED")
        self.assertEqual(result["hardware_activation"], "NOT_PERFORMED")

    def test_native_resolver_incompatible(self) -> None:
        status, result = self.resolve("native-incompatible")
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "incompatible")
        self.assertFalse(result["startup_allowed"])
        self.assertEqual(result["diagnostics"][0]["code"], "MISSING_BUS")

    def test_native_resolver_indeterminate(self) -> None:
        status, result = self.resolve("native-indeterminate")
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "indeterminate")
        self.assertFalse(result["startup_allowed"])
        self.assertEqual(result["diagnostics"][0]["code"], "RAIL_VOLTAGE_UNKNOWN")

    def test_native_resolver_version_mismatch_fails_closed(self) -> None:
        status, result = self.resolve("native-bad-version")
        self.assertEqual(status, 503)
        self.assertEqual(result["code"], "NATIVE_RESOLVER_UNAVAILABLE")

    def test_native_resolver_missing_binary_fails_closed_without_declarative_fallback(self) -> None:
        app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=None,
        )
        self.app = app
        self.create_draft("native-no-binary")
        status, _headers, body = self.request(
            "/v1/profiles/native-no-binary/native-compatibility",
            method="POST",
            payload={"requirements": {}},
        )
        result = self.json_body(body)
        self.assertEqual(status, 503)
        self.assertFalse(result["native_resolver_invoked"])
        self.assertEqual(result["code"], "NATIVE_RESOLVER_UNAVAILABLE")

    def test_native_resolver_timeout_fails_closed(self) -> None:
        slow = Path(self.temp_dir.name) / "slow-resolver"
        slow.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(2)\n", encoding="utf-8")
        slow.chmod(0o700)
        self.app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=str(slow),
        )
        self.create_draft("native-timeout")
        with patch.object(server, "NATIVE_RESOLVER_TIMEOUT_SECONDS", 0.01):
            status, _headers, body = self.request(
                "/v1/profiles/native-timeout/native-compatibility",
                method="POST",
                payload={"requirements": {}},
            )
        self.assertEqual(status, 503)
        self.assertEqual(self.json_body(body)["code"], "NATIVE_RESOLVER_UNAVAILABLE")
        self.assertTrue(self.json_body(body)["native_resolver_invoked"])

    def test_native_resolver_rejects_unknown_request_fields(self) -> None:
        self.create_draft("native-invalid-request")
        status, _headers, body = self.request(
            "/v1/profiles/native-invalid-request/native-compatibility",
            method="POST",
            payload={"shell": "forbidden"},
        )
        self.assertEqual(status, 400)
        self.assertIn("only requirements", self.json_body(body)["error"])


    def test_native_resolver_requires_operator_authentication(self) -> None:
        self.create_draft("native-unauthenticated")
        status, _headers, body = self.request(
            "/v1/profiles/native-unauthenticated/native-compatibility",
            method="POST",
            token=None,
            payload={"requirements": {}},
        )
        self.assertEqual(status, 401)
        self.assertNotIn("native_resolver_invoked", self.json_body(body))

    def test_native_resolver_rejects_non_loopback_requests(self) -> None:
        self.create_draft("native-non-loopback")
        status, _headers, body = self.request(
            "/v1/profiles/native-non-loopback/native-compatibility",
            method="POST",
            remote_addr="192.0.2.10",
            payload={"requirements": {}},
        )
        self.assertEqual(status, 403)
        self.assertNotIn("native_resolver_invoked", self.json_body(body))

    def test_native_resolver_rejects_oversized_requests(self) -> None:
        self.create_draft("native-oversized")
        status, _headers, body = self.request(
            "/v1/profiles/native-oversized/native-compatibility",
            method="POST",
            payload={"requirements": {"required_capabilities": ["x" * 1_000_100]}},
        )
        self.assertEqual(status, 413)


    def test_native_resolver_malformed_output_fails_closed(self) -> None:
        malformed = Path(self.temp_dir.name) / "malformed-resolver"
        malformed.write_text("#!/usr/bin/env python3\nprint('not-json')\n", encoding="utf-8")
        malformed.chmod(0o700)
        self.app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=str(malformed),
        )
        self.create_draft("native-malformed")
        status, _headers, body = self.request(
            "/v1/profiles/native-malformed/native-compatibility",
            method="POST",
            payload={"requirements": {}},
        )
        self.assertEqual(status, 503)
        self.assertEqual(self.json_body(body)["code"], "NATIVE_RESOLVER_UNAVAILABLE")

    def test_native_resolver_oversized_output_fails_closed(self) -> None:
        oversized = Path(self.temp_dir.name) / "oversized-resolver"
        oversized.write_text(
            "#!/usr/bin/env python3\nprint('x' * 65000)\n",
            encoding="utf-8",
        )
        oversized.chmod(0o700)
        self.app = create_app(
            self.service,
            profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver=str(oversized),
        )
        self.create_draft("native-output-limit")
        status, _headers, body = self.request(
            "/v1/profiles/native-output-limit/native-compatibility",
            method="POST",
            payload={"requirements": {}},
        )
        self.assertEqual(status, 503)
        self.assertEqual(self.json_body(body)["code"], "NATIVE_RESOLVER_UNAVAILABLE")


    def test_native_profile_compatibility_json_round_trip(self) -> None:
        status, result = self.resolve("native-round-trip")
        self.assertEqual(status, 200)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["resolver_version"], "1.1.0")
        self.assertRegex(result["profile_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(result["status"], "compatible")

    def test_native_resolver_reports_missing_and_indeterminate_facts(self) -> None:
        incompatible_status, incompatible = self.resolve("native-incompatible")
        indeterminate_status, indeterminate = self.resolve("native-indeterminate")
        self.assertEqual(incompatible_status, 200)
        self.assertEqual(indeterminate_status, 200)
        self.assertEqual(incompatible["diagnostics"][0]["code"], "MISSING_BUS")
        self.assertEqual(indeterminate["diagnostics"][0]["code"], "RAIL_VOLTAGE_UNKNOWN")

    def test_dashboard_native_resolver_api_auth_timeout_and_output_limits(self) -> None:
        self.create_draft("native-aggregate-auth")
        status, _headers, body = self.request(
            "/v1/profiles/native-aggregate-auth/native-compatibility",
            method="POST",
            token=None,
            payload={"requirements": {}},
        )
        self.assertEqual(status, 401)

        slow = Path(self.temp_dir.name) / "aggregate-slow-resolver"
        slow.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(2)\n", encoding="utf-8")
        slow.chmod(0o700)
        self.app = create_app(
            self.service, profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN, profile_native_resolver=str(slow),
        )
        self.create_draft("native-aggregate-timeout")
        with patch.object(server, "NATIVE_RESOLVER_TIMEOUT_SECONDS", 0.01):
            status, _headers, body = self.request(
                "/v1/profiles/native-aggregate-timeout/native-compatibility",
                method="POST", payload={"requirements": {}},
            )
        self.assertEqual(status, 503)

        oversized = Path(self.temp_dir.name) / "aggregate-oversized-resolver"
        oversized.write_text("#!/usr/bin/env python3\nprint('x' * 65000)\n", encoding="utf-8")
        oversized.chmod(0o700)
        self.app = create_app(
            self.service, profile_registry=self.registry,
            profile_operator_token=OPERATOR_TOKEN, profile_native_resolver=str(oversized),
        )
        self.create_draft("native-aggregate-output")
        status, _headers, body = self.request(
            "/v1/profiles/native-aggregate-output/native-compatibility",
            method="POST", payload={"requirements": {}},
        )
        self.assertEqual(status, 503)

        self.create_draft("native-aggregate-input")
        status, _headers, body = self.request(
            "/v1/profiles/native-aggregate-input/native-compatibility",
            method="POST",
            payload={"requirements": {"required_capabilities": ["x" * 1_000_100]}},
        )
        self.assertEqual(status, 413)

    def test_driver_catalog_discovery_is_profile_bound_and_explicitly_empty(self) -> None:
        created = self.create_draft("catalog-discovery")
        status, _headers, body = self.request("/v1/profiles/catalog-discovery/driver-catalog")
        self.assertEqual(status, 200)
        result = self.json_body(body)
        self.assertEqual(result["driver_catalog"]["status"], "empty")
        self.assertEqual(result["driver_catalog"]["entries"], [])
        self.assertEqual(result["profile_revision"], created["revision"])
        self.assertEqual(result["profile_sha256"], created["sha256"])
        self.assertTrue(result["native_resolver_invoked"])
        self.assertEqual(result["physical_support"], "NOT_ESTABLISHED")

    def test_driver_catalog_exact_resolution_uses_native_result_and_binds_device(self) -> None:
        self.create_draft("catalog-resolution")
        query = {
            "driver_id": "example.vendor.ppg",
            "version": "1.0.0",
            "device_id": "ppg-front",
            "interface_id": "ppg-spi",
            "firmware_version": "1.0.0",
            "toolchain_version": "1.88.0",
            "minimum_conformance": "INTERFACE_CONTRACT",
            "require_redistributable": True,
        }
        status, _headers, body = self.request(
            "/v1/profiles/catalog-resolution/driver-catalog",
            method="POST", payload={"query": query},
        )
        self.assertEqual(status, 200)
        result = self.json_body(body)
        self.assertEqual(result["driver_catalog"]["resolution"]["status"], "resolved")
        self.assertEqual(result["driver_catalog"]["resolution"]["source_revision"], "a" * 40)
        self.assertEqual(result["profile_revision"], 1)
        self.assertFalse(result["driver_catalog"]["resolution"].get("selected", False))
        self.assertEqual(result["driver_catalog"]["resolution"]["target_device_id"], "ppg-front")
        self.assertEqual(result["driver_catalog"]["resolution"]["interface_id"], "ppg-spi")
        self.assertEqual(result["driver_catalog"]["resolution"]["device_role"], "ppg")
        self.assertNotIn("execute", result["driver_catalog"]["resolution"])
        self.assertNotIn("binary_path", result["driver_catalog"]["resolution"])

    def test_driver_catalog_resolution_rejects_device_or_interface_not_in_saved_profile(self) -> None:
        self.create_draft("catalog-target-binding")
        query = {
            "driver_id": "example.vendor.ppg", "version": "1.0.0",
            "device_id": "missing-device", "interface_id": "ppg-spi",
            "firmware_version": "1.0.0", "toolchain_version": "1.88.0",
            "minimum_conformance": "INTERFACE_CONTRACT", "require_redistributable": True,
        }
        status, _headers, body = self.request(
            "/v1/profiles/catalog-target-binding/driver-catalog",
            method="POST", payload={"query": query},
        )
        self.assertEqual(status, 400)
        self.assertIn("device_id is not present", self.json_body(body)["error"])

        query["device_id"] = "ppg-front"
        query["interface_id"] = "missing-interface"
        status, _headers, body = self.request(
            "/v1/profiles/catalog-target-binding/driver-catalog",
            method="POST", payload={"query": query},
        )
        self.assertEqual(status, 400)
        self.assertIn("interface_id is not present", self.json_body(body)["error"])

    def test_driver_catalog_query_rejects_non_exact_versions_and_unknown_fields(self) -> None:
        self.create_draft("catalog-invalid-query")
        query = {
            "driver_id": "example.vendor.ppg", "version": "latest",
            "device_id": "ppg-front", "interface_id": "ppg-spi",
            "firmware_version": "1.0.0", "toolchain_version": "1.88.0",
            "minimum_conformance": "INTERFACE_CONTRACT", "require_redistributable": True,
        }
        status, _headers, body = self.request(
            "/v1/profiles/catalog-invalid-query/driver-catalog",
            method="POST", payload={"query": query},
        )
        self.assertEqual(status, 400)
        self.assertIn("exact three-part", self.json_body(body)["error"])

        query["version"] = "1.0.0"
        query["latest"] = True
        status, _headers, body = self.request(
            "/v1/profiles/catalog-invalid-query/driver-catalog",
            method="POST", payload={"query": query},
        )
        self.assertEqual(status, 400)

    def test_driver_catalog_requires_operator_authentication_and_loopback(self) -> None:
        self.create_draft("catalog-auth")
        status, _headers, body = self.request(
            "/v1/profiles/catalog-auth/driver-catalog", token=None,
        )
        self.assertEqual(status, 401)
        status, _headers, body = self.request(
            "/v1/profiles/catalog-auth/driver-catalog", remote_addr="192.0.2.10",
        )
        self.assertEqual(status, 403)

    def test_profile_builder_distinguishes_native_and_declarative_previews(self) -> None:
        root = Path(__file__).resolve().parents[1]
        html = (root / "dashboard/templates/profile_builder.html").read_text(encoding="utf-8")
        script = (root / "dashboard/profile_builder.js").read_text(encoding="utf-8")
        self.assertIn('id="profile-preview"', html)
        self.assertIn('id="native-preview"', html)
        self.assertIn('id="native-resolver"', html)
        self.assertIn("Declarative profile preview", html)
        self.assertIn("Native compatibility resolver result", html)
        self.assertIn("/native-compatibility", script)
        self.assertIn("/driver-catalog", script)
        self.assertIn("Create new draft with resolved driver", html)
        self.assertIn("source_profile_sha256", script)
        self.assertIn("driver-catalog-target-device", html)
        self.assertIn("driver-catalog-target-interface", html)
        self.assertIn("physical support is not established", script)


if __name__ == "__main__":
    unittest.main()
