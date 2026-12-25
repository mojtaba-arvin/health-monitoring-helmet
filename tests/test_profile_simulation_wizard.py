from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dashboard.profile_simulation import (
    build_catalog_profile,
    catalog_profile_options,
    load_simulation_catalog,
    run_profile_simulation,
)
from dashboard.server import create_app
from gateway.identity import IdentityManager
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

OPERATOR_TOKEN = "profile-simulation-operator-token-0123456789abcdef"
TENANT = "profile-simulation-test-tenant"


class CatalogProfileSimulationTests(unittest.TestCase):
    def test_catalog_digest_and_plain_language_options_are_revisioned(self) -> None:
        catalog, digest = load_simulation_catalog()
        options = {item["id"]: item for item in catalog_profile_options(catalog)}

        self.assertRegex(digest, r"^[a-f0-9]{64}$")
        self.assertTrue(options["max86141"]["selectable"])
        self.assertTrue(options["icm42686"]["selectable"])
        self.assertTrue(options["bme280"]["selectable"])
        self.assertFalse(options["max30102"]["selectable"])
        self.assertIn("max86141", options["max30102"]["alternatives"])
        self.assertFalse(options["mpu6050"]["selectable"])
        self.assertIn("icm42686", options["mpu6050"]["alternatives"])
        self.assertIn("plain_language", options["max86141"])

    def test_catalog_profile_is_virtual_and_bound_to_exact_driver_metadata(self) -> None:
        catalog, _digest = load_simulation_catalog()
        profile, requirements, profile_sha256, option = build_catalog_profile(
            catalog, "max86141",
        )

        self.assertEqual(profile["profile_id"], "catalog-max86141")
        self.assertEqual(profile["devices"][0]["role"], "ppg")
        self.assertEqual(
            profile["devices"][0]["driver"]["id"],
            "adi.max86141.ppg",
        )
        self.assertEqual(profile["devices"][0]["interfaces"][0]["kind"], "spi")
        self.assertEqual(requirements["required_device_roles"], ["ppg"])
        self.assertEqual(option["simulation_preset_id"], "sim-ppg-waveform")
        self.assertNotIn("revision", profile)
        self.assertRegex(profile_sha256, r"^[a-f0-9]{64}$")
        self.assertEqual(profile["board"]["revision"]["state"], "UNVERIFIED")
        self.assertEqual(profile["processor"]["revision"]["state"], "UNVERIFIED")

    def test_catalog_api_exposes_supported_and_unsupported_entries(self) -> None:
        with self._app() as app:
            status, payload = self._request(app, "/v1/profile-simulation/catalog")
        self.assertEqual(status, 200)
        self.assertTrue(payload["catalog_sha256"])
        profiles = {item["id"]: item for item in payload["profiles"]}
        self.assertTrue(profiles["max86141"]["selectable"])
        self.assertFalse(profiles["max30102"]["selectable"])
        self.assertIn("max86141", profiles["max30102"]["alternatives"])

    def test_preview_rejects_stale_catalog_and_returns_alternatives_for_unsupported_profile(self) -> None:
        with self._app() as app:
            status, catalog = self._request(app, "/v1/profile-simulation/catalog")
            self.assertEqual(status, 200)
            stale_status, stale = self._request(
                app,
                "/v1/profile-simulation/max86141/preview",
                query="catalog_sha256=" + ("0" * 64),
            )
            unsupported_status, unsupported = self._request(
                app,
                "/v1/profile-simulation/max30102/preview",
                query="catalog_sha256=" + catalog["catalog_sha256"],
            )

        self.assertEqual(stale_status, 409)
        self.assertEqual(stale["code"], "CATALOG_REVISION_STALE")
        self.assertTrue(stale["invalidate_previous_result"])
        self.assertEqual(unsupported_status, 422)
        self.assertEqual(unsupported["code"], "UNSUPPORTED_CATALOG_PROFILE")
        self.assertIn("max86141", unsupported["alternatives"])

    def test_preview_uses_native_mock_bindings_and_exact_catalog_digest(self) -> None:
        with self._app() as app:
            status, catalog = self._request(app, "/v1/profile-simulation/catalog")
            self.assertEqual(status, 200)
            expected_mock: dict[str, Any] = {}

            def fake_native(
                _executable: str,
                *,
                profile: dict[str, Any],
                profile_sha256: str,
                requirements: dict[str, Any],
                profile_revision: int = 1,
            ) -> tuple[str, dict[str, Any]]:
                self.assertEqual(profile["profile_id"], "catalog-max86141")
                self.assertEqual(requirements["required_device_roles"], ["ppg"])
                self.assertEqual(profile_revision, 1)
                expected_mock.update({
                    "status": "resolved",
                    "profile_id": profile["profile_id"],
                    "revision": profile_revision,
                    "profile_sha256": profile_sha256,
                    "scenario": {
                        "scenario_id": 101,
                        "seed": 7,
                        "frame_count": 64,
                        "timestamp_step_us": 10_000,
                    },
                    "bindings": [{
                        "instance_id": "catalog-max86141",
                        "role": "ppg",
                        "adapter_id": "org.openhelmet.mock.ppg",
                        "adapter_version": "0.1.0",
                        "driver": {
                            "driver_id": "adi.max86141.ppg",
                            "version": "0.1.0",
                            "bus_id": "virtual-max86141-spi",
                        },
                        "transport_kind": None,
                        "scenario_id": 101,
                        "evidence_scope": "SoftwareSimulationOnly",
                        "physical_hil_eligible": False,
                    }],
                })
                return "200 OK", {"mock_adapters": dict(expected_mock)}

            def fake_simulation(
                profile: dict[str, Any],
                profile_sha256: str,
                *,
                profile_revision: int,
                mock_adapters: dict[str, Any],
                scenario: dict[str, Any],
            ) -> dict[str, Any]:
                self.assertEqual(profile["profile_id"], "catalog-max86141")
                self.assertEqual(profile_revision, 1)
                self.assertEqual(mock_adapters["status"], "resolved")
                self.assertEqual(scenario["frame_count"], 64)
                return {
                    "profile_id": profile["profile_id"],
                    "profile_revision": profile_revision,
                    "profile_sha256": profile_sha256,
                    "simulation": {"frame_count": scenario["frame_count"]},
                    "frames": [{"timestamp_us": 0, "role": "ppg"}],
                    "mock_adapters": mock_adapters,
                }

            with patch("dashboard.server._run_native_resolver", side_effect=fake_native), patch(
                "dashboard.server.run_profile_simulation", side_effect=fake_simulation,
            ):
                preview_status, preview = self._request(
                    app,
                    "/v1/profile-simulation/max86141/preview",
                    query="catalog_sha256=" + catalog["catalog_sha256"],
                )

        self.assertEqual(preview_status, 200)
        self.assertEqual(preview["catalog_sha256"], catalog["catalog_sha256"])
        self.assertEqual(preview["component_id"], "max86141")
        self.assertEqual(preview["mock_adapters"]["status"], "resolved")
        self.assertEqual(preview["mock_adapters"]["bindings"][0]["adapter_id"], "org.openhelmet.mock.ppg")
        self.assertEqual(preview["physical_support"], "NOT_ESTABLISHED")
        self.assertEqual(preview["hardware_activation"], "NOT_PERFORMED")


    def test_simulation_uses_explicit_registry_revision_without_mutating_profile(self) -> None:
        catalog, _digest = load_simulation_catalog()
        profile, _requirements, profile_sha256, _option = build_catalog_profile(catalog, "max86141")
        scenario = {"scenario_id": 101, "seed": 7, "frame_count": 64, "timestamp_step_us": 10_000}
        mock_adapters = {
            "status": "resolved",
            "profile_id": profile["profile_id"],
            "revision": 1,
            "profile_sha256": profile_sha256,
            "scenario": scenario,
            "bindings": [],
        }

        self.assertNotIn("revision", profile)
        result = run_profile_simulation(
            profile,
            profile_sha256,
            profile_revision=1,
            mock_adapters=mock_adapters,
            scenario=scenario,
        )

        self.assertEqual(result["profile_revision"], 1)
        self.assertEqual(result["simulation"]["frame_count"], 64)
        self.assertEqual(len(result["frames"]), 64)
        self.assertEqual(result["evidence"]["evidence_class"], "SIMULATED")
        self.assertFalse(result["evidence"]["physical_hil_eligible"])
        self.assertNotIn("revision", profile)

    def _create_app(self):
        temporary = tempfile.TemporaryDirectory(prefix="helmet-profile-simulation-")
        root = Path(temporary.name)
        store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        identity = IdentityManager(store, session_ttl_seconds=900, password_iterations=100_000)
        service = GatewayService(
            store,
            {
                OPERATOR_TOKEN: Principal(
                    TENANT,
                    "operator",
                    frozenset({"view_operational_state", "replay_operational_state"}),
                    frozenset({"helmet-01"}),
                )
            },
            identity_manager=identity,
        )
        registry = ProfileRegistry(root / "profiles.sqlite3")
        app = create_app(
            service,
            profile_registry=registry,
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver="fake-native-resolver",
        )
        return temporary, app

    class _AppContext:
        def __init__(self, owner: "CatalogProfileSimulationTests"):
            self.owner = owner
            self.temporary = None
            self.app = None

        def __enter__(self):
            self.temporary, self.app = self.owner._create_app()
            return self.app

        def __exit__(self, *_args):
            self.temporary.cleanup()

    def _app(self):
        return self._AppContext(self)

    def _request(
        self,
        app: Any,
        path: str,
        *,
        query: str = "",
    ) -> tuple[int, dict[str, Any]]:
        environ: dict[str, Any] = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "QUERY_STRING": query,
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
            "HTTP_HOST": "localhost:8765",
            "HTTP_AUTHORIZATION": "Bearer " + OPERATOR_TOKEN,
        }
        captured: dict[str, Any] = {}

        def start_response(status: str, _headers: list[tuple[str, str]]) -> None:
            captured["status"] = int(status.split(" ", 1)[0])

        body = b"".join(app(environ, start_response))
        return captured["status"], json.loads(body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
