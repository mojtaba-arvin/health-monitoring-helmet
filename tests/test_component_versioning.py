from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from api.contracts import ROUTES
from api.versioning import SUNSET_HTTP_DATE, resolve_public_route
from gateway.device_registry import DeviceRegistry
from gateway.diagnostics import build_device_diagnostics
from tools import version_consistency

ROOT = Path(__file__).resolve().parents[1]


def fixture_root(directory: str) -> Path:
    root = Path(directory)
    (root / "firmware").mkdir(parents=True)
    (root / "crates" / "helmet-core").mkdir(parents=True)
    (root / "apps" / "worker-app").mkdir(parents=True)
    (root / "api").mkdir(parents=True)
    (root / "dashboard" / "responder").mkdir(parents=True)
    (root / "VERSION").write_text("0.1.0\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [0.1.0] - 2026-12-18\n\n### Added\n- Fixture release.\n",
        encoding="utf-8",
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    (root / "firmware" / "Cargo.toml").write_text(
        '[package]\nname = "fixture-firmware"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    (root / "crates" / "helmet-core" / "Cargo.toml").write_text(
        '[package]\nname = "fixture-core"\nversion = "0.2.0"\n',
        encoding="utf-8",
    )
    (root / "apps" / "worker-app" / "pubspec.yaml").write_text(
        "name: fixture-worker\nversion: 0.1.0+1\n",
        encoding="utf-8",
    )
    (root / "api" / "versioning.py").write_text(
        'API_VERSION = "1"\n'
        'API_PREFIX = "/api/v1"\n'
        "DEPRECATION_EPOCH = 1797897600\n"
        'SUNSET_DATE = "2027-06-22"\n'
        'SUNSET_HTTP_DATE = "Tue, 22 Jun 2027 00:00:00 GMT"\n',
        encoding="utf-8",
    )
    (root / "dashboard" / "index.html").write_text("<html></html>\n", encoding="utf-8")
    (root / "dashboard" / "responder" / "manifest.webmanifest").write_text(
        json.dumps({"name": "Fixture Responder", "start_url": "./"}),
        encoding="utf-8",
    )
    return root


class ComponentVersioningTests(unittest.TestCase):
    def test_each_releasable_component_has_semver_version_source(self):
        report = version_consistency.validate_versions(ROOT)
        by_name = {item["name"]: item for item in report["components"]}
        for name in (
            "product",
            "python-package",
            "firmware",
            "worker-app",
            "api",
            "dashboard",
            "responder-pwa",
            "crate:helmet-core",
        ):
            with self.subTest(component=name):
                self.assertIn(name, by_name)
                self.assertRegex(by_name[name]["version"], r"^[0-9]+\.[0-9]+\.[0-9]+")
        self.assertEqual(by_name["product"]["version"], "0.1.3")
        self.assertEqual(by_name["dashboard"]["version"], report["product_version"])
        self.assertEqual(by_name["responder-pwa"]["version"], report["product_version"])
        self.assertEqual(by_name["worker-app"]["build"], 1)
        self.assertEqual(by_name["api"]["version"], "1.0.0")

    def test_firmware_artifact_records_version_and_build_in_device_registry(self):
        artifact_identity = {"version": "0.1.0", "build": 42}
        registry_version = (
            f"{artifact_identity['version']}+build.{artifact_identity['build']}"
        )
        parsed = version_consistency.validate_firmware_registry_version(registry_version)
        self.assertEqual(parsed["version"], "0.1.0")
        self.assertEqual(parsed["build"], 42)

        with tempfile.TemporaryDirectory() as directory:
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            record = registry.enroll_device(
                "tenant-a",
                "helmet-001",
                actor_id="versioning-test",
                board={"vendor": "Acme", "model": "Helmet-Board"},
                components=[
                    {
                        "component_id": "imu-001",
                        "role": "imu",
                        "installed": True,
                    }
                ],
                firmware_version=parsed["value"],
            )
            self.assertEqual(record["firmware_version"], "0.1.0+build.42")
            diagnostics = build_device_diagnostics(record)
            self.assertEqual(
                diagnostics["device"]["firmware_version"], "0.1.0+build.42"
            )
            self.assertEqual(
                diagnostics["evidence_boundary"]["physical_acceptance"],
                "NOT_ESTABLISHED",
            )

        inventory_source = (ROOT / "dashboard" / "device_inventory.js").read_text(
            encoding="utf-8"
        )
        diagnostics_source = (ROOT / "dashboard" / "diagnostics.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('firmware_text: "Firmware: "', inventory_source)
        self.assertIn("device.firmware_version", inventory_source)
        firmware_label = "Firmware: " + "$" + "{device.firmware_version"
        self.assertIn(firmware_label, diagnostics_source)

    def test_api_deprecation_metadata_enforces_documented_window(self):
        report = version_consistency.validate_versions(ROOT)
        api = report["api_deprecation"]
        self.assertEqual(api["major"], "1")
        self.assertEqual(api["prefix"], "/api/v1")
        self.assertEqual(api["window_days"], 182)
        self.assertEqual(api["sunset_date"], "2027-06-22")
        route = ROUTES[0]
        legacy = resolve_public_route(route.service, route.method, route.path)
        self.assertIsNotNone(legacy)
        legacy_headers = dict(legacy.response_headers)
        self.assertIn("Deprecation", legacy_headers)
        self.assertEqual(legacy_headers["Sunset"], SUNSET_HTTP_DATE)
        self.assertIn('rel="successor-version"', legacy_headers["Link"])
        canonical = resolve_public_route(
            route.service, route.method, route.canonical_path
        )
        self.assertIsNotNone(canonical)
        self.assertNotIn("Deprecation", dict(canonical.response_headers))

    def test_component_version_mismatch_is_detected_before_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_root(directory)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "fixture"\nversion = "0.2.0"\n',
                encoding="utf-8",
            )
            with self.assertRaises(version_consistency.VersionConsistencyError):
                version_consistency.validate_versions(root)

    def test_invalid_firmware_package_version_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_root(directory)
            (root / "firmware" / "Cargo.toml").write_text(
                '[package]\nname = "fixture-firmware"\nversion = "0.1"\n',
                encoding="utf-8",
            )
            with self.assertRaises(version_consistency.VersionConsistencyError):
                version_consistency.validate_versions(root)

    def test_api_major_and_canonical_prefix_cannot_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_root(directory)
            (root / "api" / "versioning.py").write_text(
                'API_VERSION = "1"\n'
                'API_PREFIX = "/api/v2"\n'
                "DEPRECATION_EPOCH = 1797897600\n"
                'SUNSET_DATE = "2027-06-22"\n'
                'SUNSET_HTTP_DATE = "Tue, 22 Jun 2027 00:00:00 GMT"\n',
                encoding="utf-8",
            )
            with self.assertRaises(version_consistency.VersionConsistencyError):
                version_consistency.validate_versions(root)

    def test_firmware_registry_identity_requires_a_build_number(self):
        with self.assertRaises(version_consistency.VersionConsistencyError):
            version_consistency.validate_firmware_registry_version("0.1.0")
        self.assertEqual(
            version_consistency.validate_firmware_registry_version(
                "0.1.0+build.42"
            )["build"],
            42,
        )

    def test_dashboard_and_responder_manifest_inherit_product_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_root(directory)
            report = version_consistency.validate_versions(root)
            by_name = {item["name"]: item for item in report["components"]}
            self.assertEqual(by_name["dashboard"]["version"], "0.1.0")
            self.assertEqual(by_name["responder-pwa"]["version"], "0.1.0")
            manifest = root / "dashboard" / "responder" / "manifest.webmanifest"
            manifest.write_text(
                json.dumps({"name": "Fixture", "version": "9.9.9"}),
                encoding="utf-8",
            )
            with self.assertRaises(version_consistency.VersionConsistencyError):
                version_consistency.validate_versions(root)


if __name__ == "__main__":
    unittest.main()
