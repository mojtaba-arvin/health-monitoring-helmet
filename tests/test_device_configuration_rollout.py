from __future__ import annotations

import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gateway.device_configuration import (
    ConfigurationConflictError,
    ConfigurationNotFoundError,
    ConfigurationValidationError,
    DeviceConfigurationManager,
)
from gateway.device_registry import DeviceRegistry
from gateway.profile_registry import ProfileNotFoundError, ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

TOKEN = "config-operator-" + "c" * 40


class ConfigurationRolloutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1000.0]
        self.store = SQLiteStore(
            self.root / "gateway.sqlite3", retention_seconds=300,
            tombstone_retention_seconds=600, clock=lambda: self.now[0],
        )
        self.service = GatewayService(self.store, {
            TOKEN: Principal(
                "tenant-a", "operator", frozenset({"manage_device_inventory"}),
                frozenset({"helmet-01", "helmet-02"}),
            )
        })
        self.devices = DeviceRegistry(self.root / "devices.sqlite3", clock=lambda: self.now[0])
        self.profiles = ProfileRegistry(self.root / "profiles.sqlite3", clock=lambda: self.now[0])
        self.manager = DeviceConfigurationManager(
            self.service, self.devices, self.profiles,
            self.root / "configurations.sqlite3", clock=lambda: self.now[0],
        )
        self._provision_profile()
        self._enroll("helmet-01")
        self._enroll("helmet-02")

    def tearDown(self):
        self.temp.cleanup()

    def _provision_profile(self):
        descriptor = {
            "schema_version": 1,
            "device_id": "processor-01",
            "role": "other",
            "role_extension": "processor-fixture",
            "vendor": "Test Vendor",
            "model": "Test Processor",
            "hardware_revision": {
                "state": "UNVERIFIED",
                "reason": "Synthetic software fixture; no physical revision is asserted.",
            },
            "driver": {
                "id": "test-driver",
                "version": "0.1.0",
                "source": "urn:config-rollout:test-driver",
                "license": "UNLICENSED",
            },
            "interfaces": [{
                "interface_id": "spi0", "kind": "spi", "bus_id": "spi0",
                "chip_select": 0, "pins": ["SCK", "MOSI", "MISO", "CS"],
                "clock_hz": 1000000,
            }],
            "capabilities": ["spi"],
            "calibration": {"required": False, "references": []},
            "unknowns": [],
            "provenance": {"created_by": "maintainer", "sources": []},
            "extensions": {},
        }
        profile = {
            "schema_version": 1,
            "profile_id": "helmet-profile",
            "revision": 1,
            "status": "DRAFT",
            "board": {
                "vendor": "Test Vendor", "model": "Test Board",
                "revision": {"state": "UNVERIFIED", "reason": "Synthetic fixture only."},
            },
            "processor": {
                "vendor": "Test Vendor", "model": "Test MCU",
                "revision": {"state": "UNVERIFIED", "reason": "Synthetic fixture only."},
            },
            "bsp": {"id": "test-bsp", "version": "0.1.0", "source": "urn:test:bsp", "license": "UNLICENSED"},
            "devices": [descriptor],
            "bus_topology": [{
                "bus_id": "spi0", "kind": "spi", "frequency_hz": 1000000,
                "addressing": "chip_select", "optional": False,
            }],
            "pin_assignments": [],
            "clock_domains": [],
            "power_rails": [],
            "capabilities": {"available": ["spi"], "required": ["spi"], "optional": []},
            "firmware_constraints": {
                "target_triples": [], "required_features": ["spi"], "forbidden_features": [],
            },
            "unknowns": [{
                "path": "physical.assembly", "state": "UNVERIFIED",
                "reason": "No physical assembly is claimed.",
            }],
            "provenance": {"created_by": "maintainer", "sources": []},
            "extensions": {},
        }
        result = self.profiles.create(profile, actor_id="maintainer", tenant_id="tenant-a")
        schema_valid = copy.deepcopy(result.profile)
        schema_valid["status"] = "SCHEMA_VALID"
        schema_valid["unknowns"][0]["reason"] = "Schema validation completed; physical evidence remains unverified."
        result = self.profiles.update(
            schema_valid, expected_revision=result.revision,
            expected_sha256=result.sha256, actor_id="maintainer", tenant_id="tenant-a",
        )
        compatible = copy.deepcopy(result.profile)
        compatible["status"] = "CAPABILITY_COMPATIBLE"
        self.profile = self.profiles.update(
            compatible, expected_revision=result.revision,
            expected_sha256=result.sha256, actor_id="maintainer", tenant_id="tenant-a",
        )

    def _enroll(self, device_id):
        record = self.devices.enroll_device(
            "tenant-a", device_id, actor_id="maintainer",
            board={"vendor": "UNSPECIFIED", "model": "UNSPECIFIED"},
            components=[{
                "component_id": "processor-01", "descriptor_id": "processor-01", "role": "processor",
                "vendor": "UNSPECIFIED", "model": "UNSPECIFIED",
            }],
            firmware_version="0.1.0",
            driver_versions={"processor-01": "0.1.0"},
        )
        self.devices.bind_profile(
            "tenant-a", device_id, self.profiles,
            profile_id=self.profile.profile["profile_id"],
            profile_revision=self.profile.revision,
            profile_sha256=self.profile.sha256,
            expected_revision=record["revision"],
            actor_id="maintainer",
        )

    def test_device_binding_rejects_profile_from_another_tenant(self):
        profile = copy.deepcopy(self.profile.profile)
        profile["profile_id"] = "tenant-b-profile"
        profile["revision"] = 1
        profile["status"] = "DRAFT"
        foreign = self.profiles.create(profile, actor_id="maintainer", tenant_id="tenant-b")
        before = self.devices.get_device("tenant-a", "helmet-01")
        with self.assertRaises(ProfileNotFoundError):
            self.devices.bind_profile(
                "tenant-a", "helmet-01", self.profiles,
                profile_id=foreign.profile["profile_id"],
                profile_revision=foreign.revision,
                profile_sha256=foreign.sha256,
                expected_revision=before["revision"],
                actor_id="maintainer",
            )
        after = self.devices.get_device("tenant-a", "helmet-01")
        self.assertEqual(after["revision"], before["revision"])

    def _draft(self, rollout_id, key, devices=("helmet-01", "helmet-02"), settings=None):
        revisions = {device: self.devices.get_device("tenant-a", device)["revision"] for device in devices}
        return self.manager.create_draft(
            TOKEN, tenant_id="tenant-a", rollout_id=rollout_id,
            device_ids=list(devices), expected_revisions=revisions,
            settings=settings or {
                "telemetry_enabled": True, "telemetry_batch_size": 10,
                "display_locale": "en", "status_refresh_seconds": 5,
            },
            idempotency_key=key, expires_at=self.now[0] + 120,
        )

    def _ready(self, rollout_id, key, devices=("helmet-01", "helmet-02"), settings=None):
        self._draft(rollout_id, key, devices, settings)
        self.manager.validate(TOKEN, "tenant-a", rollout_id)
        return self.manager.stage(TOKEN, "tenant-a", rollout_id)

    def test_config_rollout_is_hash_bound_and_idempotent(self):
        draft = self._draft("rollout-001", "idempotency-001")
        duplicate = self._draft("rollout-999", "idempotency-001")
        self.assertEqual(draft["rollout_id"], duplicate["rollout_id"])
        self.assertEqual(draft["request_sha256"], duplicate["request_sha256"])
        with self.assertRaises(ConfigurationConflictError):
            self._draft("rollout-002", "idempotency-001", settings={
                "telemetry_enabled": False, "telemetry_batch_size": 10,
                "display_locale": "en", "status_refresh_seconds": 5,
            })
        validated = self.manager.validate(TOKEN, "tenant-a", "rollout-001")
        self.assertEqual(validated["state"], "VALIDATED")
        staged = self.manager.stage(TOKEN, "tenant-a", "rollout-001")
        self.assertEqual(staged["state"], "STAGED")
        commands = self.manager.apply(TOKEN, "tenant-a", "rollout-001")
        self.assertEqual(self.manager.apply(TOKEN, "tenant-a", "rollout-001"), commands)
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0]["settings_sha256"], staged["settings_sha256"])
        with self.assertRaises(ConfigurationConflictError):
            self.manager.acknowledge(
                TOKEN, "tenant-a", "rollout-001", "helmet-01",
                settings_sha256="0" * 64, success=True,
            )
        first = self.manager.acknowledge(
            TOKEN, "tenant-a", "rollout-001", "helmet-01",
            settings_sha256=staged["settings_sha256"], success=True,
        )
        self.assertEqual(first["state"], "APPLYING")
        self.assertEqual(
            self.manager.acknowledge(
                TOKEN, "tenant-a", "rollout-001", "helmet-01",
                settings_sha256=staged["settings_sha256"], success=True,
            )["state"],
            "APPLYING",
        )
        done = self.manager.acknowledge(
            TOKEN, "tenant-a", "rollout-001", "helmet-02",
            settings_sha256=staged["settings_sha256"], success=True,
        )
        self.assertEqual(done["state"], "APPLIED")

    def test_config_rollback_and_partial_acknowledgement(self):
        baseline = self._ready("baseline", "baseline-key", devices=("helmet-01",))
        self.manager.apply(TOKEN, "tenant-a", "baseline")
        self.manager.acknowledge(
            TOKEN, "tenant-a", "baseline", "helmet-01",
            settings_sha256=baseline["settings_sha256"], success=True,
        )
        changed = self._ready("rollout-002", "rollout-key", devices=("helmet-01", "helmet-02"), settings={
            "telemetry_enabled": False, "telemetry_batch_size": 20,
            "display_locale": "fa", "status_refresh_seconds": 10,
        })
        self.manager.apply(TOKEN, "tenant-a", "rollout-002")
        partial = self.manager.acknowledge(
            TOKEN, "tenant-a", "rollout-002", "helmet-01",
            settings_sha256=changed["settings_sha256"], success=True,
        )
        self.assertEqual(partial["state"], "APPLYING")
        partial = self.manager.acknowledge(
            TOKEN, "tenant-a", "rollout-002", "helmet-02",
            settings_sha256=changed["settings_sha256"], success=False,
            error_code="transport_timeout",
        )
        self.assertEqual(partial["state"], "PARTIALLY_APPLIED")
        rollback = self.manager.rollback(TOKEN, "tenant-a", "rollout-002")
        self.assertEqual(len(rollback), 1)
        self.assertEqual(rollback[0]["settings"]["telemetry_enabled"], True)
        result = self.manager.acknowledge_rollback(
            TOKEN, "tenant-a", "rollout-002", "helmet-01",
            settings_sha256=rollback[0]["settings_sha256"], success=True,
        )
        self.assertEqual(result["state"], "ROLLED_BACK")
        self.assertEqual(result["targets"][0]["state"], "ROLLED_BACK")

    def test_configuration_rejects_threshold_and_algorithm_controls(self):
        self._draft("unsafe", "unsafe-key", devices=("helmet-01",), settings={
            "telemetry_enabled": True, "telemetry_batch_size": 10,
            "display_locale": "en", "status_refresh_seconds": 5,
            "heart_rate_threshold": 120,
        })
        with self.assertRaises(ConfigurationValidationError):
            self.manager.validate(TOKEN, "tenant-a", "unsafe")

    def test_rollout_survives_manager_restart(self):
        draft = self._draft("restart", "restart-key", devices=("helmet-01",))
        recovered = DeviceConfigurationManager(
            self.service, self.devices, self.profiles,
            self.root / "configurations.sqlite3", clock=lambda: self.now[0],
        )
        self.assertEqual(recovered.get_rollout("tenant-a", "restart")["request_sha256"], draft["request_sha256"])
        self.assertEqual(recovered.get_rollout("tenant-a", "restart")["state"], "DRAFT")

    def test_concurrent_duplicate_draft_requests_are_idempotent(self):
        revision = self.devices.get_device("tenant-a", "helmet-01")["revision"]
        def submit(_):
            return self.manager.create_draft(
                TOKEN, tenant_id="tenant-a", rollout_id="parallel",
                device_ids=["helmet-01"], expected_revisions={"helmet-01": revision},
                settings={
                    "telemetry_enabled": True, "telemetry_batch_size": 10,
                    "display_locale": "en", "status_refresh_seconds": 5,
                },
                idempotency_key="parallel-key", expires_at=self.now[0] + 120,
            )
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, range(2)))
        self.assertEqual([item["rollout_id"] for item in results], ["parallel", "parallel"])
        self.assertEqual(results[0]["request_sha256"], results[1]["request_sha256"])

    def test_configuration_authorization_requires_exact_device_scope(self):
        with self.assertRaises(PermissionError):
            self.manager.create_draft(
                TOKEN, tenant_id="tenant-a", rollout_id="out-of-scope",
                device_ids=["helmet-03"], expected_revisions={"helmet-03": 1},
                settings={
                    "telemetry_enabled": True, "telemetry_batch_size": 10,
                    "display_locale": "en", "status_refresh_seconds": 5,
                },
                idempotency_key="out-of-scope-key", expires_at=self.now[0] + 120,
            )

    def test_configuration_read_and_write_paths_reject_cross_tenant_access(self):
        self._draft("tenant-a-rollout", "tenant-a-rollout-key", devices=("helmet-01",))
        with self.assertRaises(ConfigurationNotFoundError):
            self.manager.get_rollout("tenant-b", "tenant-a-rollout")

        with self.assertRaises(PermissionError):
            with self.assertRaises(ConfigurationNotFoundError):
            self.manager.validate(TOKEN, "tenant-b", "tenant-a-rollout")

        with self.assertRaises(PermissionError):
            self.manager.create_draft(
                TOKEN, tenant_id="tenant-b", rollout_id="tenant-b-forged-rollout",
                device_ids=["helmet-01"], expected_revisions={"helmet-01": 1},
                settings={
                    "telemetry_enabled": True, "telemetry_batch_size": 10,
                    "display_locale": "en", "status_refresh_seconds": 5,
                },
                idempotency_key="tenant-b-forged-key", expires_at=self.now[0] + 120,
            )

    def test_rollback_failure_remains_visible(self):
        baseline = self._ready("baseline-fail", "baseline-fail-key", devices=("helmet-01",))
        self.manager.apply(TOKEN, "tenant-a", "baseline-fail")
        self.manager.acknowledge(
            TOKEN, "tenant-a", "baseline-fail", "helmet-01",
            settings_sha256=baseline["settings_sha256"], success=True,
        )
        changed = self._ready("changed-fail", "changed-fail-key", devices=("helmet-01",), settings={
            "telemetry_enabled": False, "telemetry_batch_size": 20,
            "display_locale": "fa", "status_refresh_seconds": 10,
        })
        self.manager.apply(TOKEN, "tenant-a", "changed-fail")
        self.manager.acknowledge(
            TOKEN, "tenant-a", "changed-fail", "helmet-01",
            settings_sha256=changed["settings_sha256"], success=True,
        )
        rollback = self.manager.rollback(TOKEN, "tenant-a", "changed-fail")
        failed = self.manager.acknowledge_rollback(
            TOKEN, "tenant-a", "changed-fail", "helmet-01",
            settings_sha256=rollback[0]["settings_sha256"], success=False,
        )
        self.assertEqual(failed["state"], "PARTIALLY_APPLIED")
        self.assertEqual(failed["targets"][0]["state"], "ROLLBACK_FAILED")

    def test_unapplied_rollout_expires_without_dispatch(self):
        self._draft("expires", "expires-key", devices=("helmet-01",))
        self.now[0] += 121
        self.assertEqual(self.manager.expire_unapplied(), 1)
        self.assertEqual(self.manager.get_rollout("tenant-a", "expires")["state"], "EXPIRED")
        with self.assertRaises(ConfigurationConflictError):
            self.manager.validate(TOKEN, "tenant-a", "expires")

    def test_device_revision_change_invalidates_staged_rollout(self):
        staged = self._ready("stale", "stale-key", devices=("helmet-01",))
        self.devices.update_device(
            "tenant-a", "helmet-01",
            expected_revision=self.devices.get_device("tenant-a", "helmet-01")["revision"],
            actor_id="maintainer", firmware_version="0.1.1",
        )
        with self.assertRaises(ConfigurationConflictError):
            self.manager.apply(TOKEN, "tenant-a", "stale")


if __name__ == "__main__":
    unittest.main()
