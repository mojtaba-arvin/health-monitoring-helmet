from __future__ import annotations

import copy
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gateway.profile_registry import (
    ProfileConflictError,
    ProfileNotFoundError,
    ProfileRegistry,
    ProfileStateError,
    ProfileValidationError,
)
from gateway.profile_store import ProfileStoreError


ROOT = Path(__file__).resolve().parents[1]


def make_profile(
    profile_id: str = "test-profile",
    *,
    revision: int = 1,
    status: str = "DRAFT",
    actor_id: str = "test-agent",
) -> dict:
    return {
        "schema_version": 1,
        "profile_id": profile_id,
        "revision": revision,
        "status": status,
        "board": {
            "vendor": "Test Vendor",
            "model": "Test Board",
            "revision": {
                "state": "UNVERIFIED",
                "reason": "The fixture does not assert a physical board revision.",
            },
        },
        "processor": {
            "vendor": "Test Vendor",
            "model": "Test MCU",
            "revision": {
                "state": "UNVERIFIED",
                "reason": "The fixture does not assert a physical silicon revision.",
            },
        },
        "bsp": {
            "id": "test-bsp",
            "version": "0.0.0",
            "source": "urn:profile-registry:test-bsp",
            "license": "UNLICENSED",
        },
        "devices": [],
        "bus_topology": [],
        "pin_assignments": [],
        "clock_domains": [],
        "power_rails": [],
        "capabilities": {
            "available": [],
            "required": [],
            "optional": [],
        },
        "firmware_constraints": {
            "target_triples": [],
            "required_features": [],
            "forbidden_features": [],
        },
        "unknowns": [
            {
                "path": "physical.board_revision",
                "state": "UNVERIFIED",
                "reason": "The fixture intentionally contains no physical board evidence.",
            }
        ],
        "provenance": {
            "created_by": actor_id,
            "sources": [],
        },
        "extensions": {},
    }


def make_device(actor_id: str = "test-agent") -> dict:
    return {
        "schema_version": 1,
        "device_id": "test-sensor",
        "role": "other",
        "role_extension": "test-fixture",
        "vendor": "Test Vendor",
        "model": "Test Sensor",
        "hardware_revision": {
            "state": "UNVERIFIED",
            "reason": "The fixture does not assert a physical device revision.",
        },
        "driver": {
            "id": "test-driver",
            "version": "0.0.0",
            "source": "urn:profile-registry:test-driver",
            "license": "UNLICENSED",
        },
        "interfaces": [
            {
                "interface_id": "spi0",
                "kind": "spi",
                "bus_id": "spi0",
                "chip_select": 0,
                "pins": ["SCK", "MOSI", "MISO", "CS"],
                "clock_hz": 1_000_000,
            }
        ],
        "capabilities": ["spi"],
        "calibration": {
            "required": False,
            "references": [],
        },
        "unknowns": [],
        "provenance": {
            "created_by": actor_id,
            "sources": [],
        },
        "extensions": {},
    }


class ProfileRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temporary.name) / "profiles.sqlite3"
        self.registry = ProfileRegistry(
            self.db_path,
            clock=lambda: 1_700_000_000.0,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_profile_registry_immutable_revisions(self) -> None:
        profile = make_profile()
        profile["devices"] = [make_device()]
        first = self.registry.create(profile, actor_id="test-agent")
        candidate = copy.deepcopy(first.profile)
        candidate["status"] = "SCHEMA_VALID"
        candidate["unknowns"][0]["reason"] = "Schema validation completed."

        second = self.registry.update(
            candidate,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )

        self.assertEqual(first.revision, 1)
        self.assertEqual(second.revision, 2)
        self.assertNotEqual(first.sha256, second.sha256)
        self.assertEqual(self.registry.get("test-profile", 1).sha256, first.sha256)
        self.assertEqual(self.registry.get("test-profile").sha256, second.sha256)

        with self.assertRaises(ProfileConflictError):
            self.registry.update(
                candidate,
                expected_revision=first.revision,
                expected_sha256=first.sha256,
                actor_id="stale-agent",
            )

        with sqlite3.connect(self.db_path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    """
                    UPDATE profile_revisions SET status='DRAFT'
                    WHERE profile_id='test-profile' AND revision=1
                    """
                )

    def test_profile_registry_crash_recovery(self) -> None:
        profile_json = json.dumps(make_profile(), separators=(",", ":"))
        script = """
import json
import os
import sys
from gateway.profile_registry import ProfileRegistry

registry = ProfileRegistry(sys.argv[1])
registry.create(json.loads(sys.argv[2]), actor_id="test-agent")
os._exit(0)
"""
        subprocess.run(
            [sys.executable, "-c", script, str(self.db_path), profile_json],
            cwd=ROOT,
            check=True,
        )

        recovered = ProfileRegistry(self.db_path)
        self.assertEqual(recovered.store.journal_mode(), "wal")
        self.assertEqual(recovered.store.integrity_check(), "ok")
        record = recovered.get("test-profile")
        self.assertEqual(record.revision, 1)
        self.assertEqual(record.profile["profile_id"], "test-profile")

    def test_profile_schema_rejects_unknown_fields_and_future_versions(self) -> None:
        unknown = make_profile()
        unknown["serial_number"] = "not-a-profile-field"
        with self.assertRaises(ProfileValidationError):
            self.registry.create(unknown, actor_id="test-agent")

        future = make_profile("future-profile")
        future["schema_version"] = 2
        with self.assertRaises(ProfileValidationError):
            self.registry.create(future, actor_id="test-agent")

        boolean_version = make_profile("boolean-schema-version")
        boolean_version["schema_version"] = True
        with self.assertRaises(ProfileValidationError):
            self.registry.create(boolean_version, actor_id="test-agent")

        boolean_device = make_device()
        boolean_device["schema_version"] = True
        profile_with_boolean_device_version = make_profile("boolean-device-version")
        profile_with_boolean_device_version["devices"] = [boolean_device]
        with self.assertRaises(ProfileValidationError):
            self.registry.create(profile_with_boolean_device_version, actor_id="test-agent")

    def test_external_device_schema_and_conditional_role_validation(self) -> None:
        profile = make_profile()
        device = make_device()
        device.pop("role_extension")
        profile["devices"] = [device]
        with self.assertRaises(ProfileValidationError):
            self.registry.create(profile, actor_id="test-agent")

        valid = make_profile("device-profile")
        valid["devices"] = [make_device()]
        valid["bus_topology"] = [
            {
                "bus_id": "spi0",
                "kind": "spi",
                "frequency_hz": 1_000_000,
                "addressing": "chip_select",
                "optional": False,
            }
        ]
        valid["capabilities"]["available"] = ["spi"]
        valid["firmware_constraints"]["required_features"] = ["spi"]
        created = self.registry.create(valid, actor_id="test-agent")
        self.assertEqual(created.profile["devices"][0]["role_extension"], "test-fixture")

    def test_lifecycle_transitions_and_deprecation_are_explicit(self) -> None:
        first = self.registry.create(make_profile(), actor_id="test-agent")
        invalid = copy.deepcopy(first.profile)
        invalid["status"] = "DRIVER_IMPLEMENTED"
        with self.assertRaises(ProfileStateError):
            self.registry.update(
                invalid,
                expected_revision=first.revision,
                expected_sha256=first.sha256,
                actor_id="test-agent",
            )

        schema_valid = copy.deepcopy(first.profile)
        schema_valid["status"] = "SCHEMA_VALID"
        second = self.registry.update(
            schema_valid,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )
        compatible = copy.deepcopy(second.profile)
        compatible["status"] = "CAPABILITY_COMPATIBLE"
        third = self.registry.update(
            compatible,
            expected_revision=second.revision,
            expected_sha256=second.sha256,
            actor_id="test-agent",
        )
        deprecated = self.registry.deprecate(
            "test-profile",
            expected_revision=third.revision,
            expected_sha256=third.sha256,
            actor_id="test-agent",
        )
        self.assertEqual(deprecated.status, "DEPRECATED")
        with self.assertRaises(ProfileStateError):
            self.registry.update(
                deprecated.profile,
                expected_revision=deprecated.revision,
                expected_sha256=deprecated.sha256,
                actor_id="test-agent",
            )

    def test_clone_creates_new_draft_with_parent_provenance(self) -> None:
        source = self.registry.create(make_profile(), actor_id="test-agent")
        clone = self.registry.clone(
            "test-profile",
            new_profile_id="cloned-profile",
            actor_id="clone-agent",
        )
        self.assertEqual(clone.revision, 1)
        self.assertEqual(clone.status, "DRAFT")
        self.assertEqual(clone.profile["provenance"]["created_by"], "clone-agent")
        self.assertEqual(clone.parent_profile_id, "test-profile")
        self.assertEqual(clone.parent_revision, source.revision)
        self.assertEqual(clone.parent_sha256, source.sha256)
        self.assertNotEqual(clone.sha256, source.sha256)

    def test_import_export_round_trip_resets_verification_state(self) -> None:
        first = self.registry.create(make_profile(), actor_id="test-agent")
        candidate = copy.deepcopy(first.profile)
        candidate["status"] = "SCHEMA_VALID"
        verified = self.registry.update(
            candidate,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )
        exported = self.registry.export_profile("test-profile", revision=verified.revision)

        imported_registry = ProfileRegistry(
            Path(self.temporary.name) / "imported.sqlite3",
            clock=lambda: 1_700_000_000.0,
        )
        imported = imported_registry.import_profile(
            exported,
            actor_id="import-agent",
            new_profile_id="imported-profile",
        )
        self.assertEqual(imported.revision, 1)
        self.assertEqual(imported.status, "DRAFT")
        self.assertEqual(imported.profile["provenance"]["created_by"], "import-agent")
        self.assertEqual(imported.profile["profile_id"], "imported-profile")
        self.assertTrue(imported.profile["provenance"]["sources"])

    def test_import_rejects_duplicate_keys_and_tampered_hash(self) -> None:
        duplicate = '{"format_version":1,"format_version":1}'
        with self.assertRaises(ProfileValidationError):
            self.registry.import_profile(duplicate, actor_id="import-agent")

        created = self.registry.create(make_profile(), actor_id="test-agent")
        bundle = json.loads(self.registry.export_profile("test-profile"))
        bundle["profile"]["bsp"]["id"] = "tampered-bsp"
        with self.assertRaises(ProfileValidationError):
            self.registry.import_profile(bundle, actor_id="import-agent")

    def test_import_rejects_schema_hash_mismatch(self) -> None:
        self.registry.create(make_profile(), actor_id="test-agent")
        bundle = json.loads(self.registry.export_profile("test-profile"))
        bundle["schema_sha256"] = "0" * 64
        with self.assertRaises(ProfileValidationError):
            self.registry.import_profile(bundle, actor_id="import-agent")

    def test_privacy_boundary_rejects_secrets_and_personal_data(self) -> None:
        secret = make_profile()
        secret["extensions"] = {"api_token": "do-not-store"}
        with self.assertRaises(ProfileValidationError):
            self.registry.create(secret, actor_id="test-agent")

        personal = make_profile("personal-profile")
        personal["unknowns"][0]["reason"] = "Contact operator@example.invalid for details."
        with self.assertRaises(ProfileValidationError):
            self.registry.create(personal, actor_id="test-agent")

    def test_selection_and_listing_respect_deprecation(self) -> None:
        first = self.registry.create(make_profile(), actor_id="test-agent")
        with self.assertRaises(ProfileStateError):
            self.registry.select_profile("test-profile")
        candidate = copy.deepcopy(first.profile)
        candidate["status"] = "SCHEMA_VALID"
        second = self.registry.update(
            candidate,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )
        self.assertEqual(self.registry.select_profile("test-profile").sha256, second.sha256)
        deprecated = self.registry.deprecate(
            "test-profile",
            expected_revision=second.revision,
            expected_sha256=second.sha256,
            actor_id="test-agent",
        )
        self.assertEqual(self.registry.list_profiles(), [])
        self.assertEqual(len(self.registry.list_profiles(include_deprecated=True)), 1)
        with self.assertRaises(ProfileStateError):
            self.registry.select_profile("test-profile")

    def test_device_binding_requires_exact_compatible_revision_and_trusted_verifier(self) -> None:
        profile = make_profile()
        profile["devices"] = [make_device()]
        first = self.registry.create(profile, actor_id="test-agent")
        schema_valid_profile = copy.deepcopy(first.profile)
        schema_valid_profile["status"] = "SCHEMA_VALID"
        second = self.registry.update(
            schema_valid_profile,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )
        compatible_profile = copy.deepcopy(second.profile)
        compatible_profile["status"] = "CAPABILITY_COMPATIBLE"
        third = self.registry.update(
            compatible_profile,
            expected_revision=second.revision,
            expected_sha256=second.sha256,
            actor_id="test-agent",
        )
        report = {
            "status": "COMPATIBLE",
            "profile_id": "test-profile",
            "revision": third.revision,
            "profile_sha256": third.sha256,
            "resolver_id": "test-compatibility-resolver",
        }
        device_instance_id = "helmet-unit-001"
        profile_device_id = "test-sensor"
        assembly_id = "assembly-001"

        def hardware_instance(revision: int, sha256: str) -> dict:
            unknown = {"state": "UNVERIFIED", "reason": "Not captured in this fixture."}
            return {
                "schema_version": 1,
                "instance_id": "hardware-instance-001",
                "profile_ref": {
                    "profile_id": "test-profile",
                    "revision": revision,
                    "sha256": sha256,
                },
                "lifecycle_state": "ACTIVE",
                "physical_identity": {
                    "assembly_id": {"state": "KNOWN", "value": assembly_id},
                    "board_serial": unknown,
                    "asset_tag": unknown,
                    "lot_number": unknown,
                },
                "device_instances": [
                    {
                        "instance_id": device_instance_id,
                        "descriptor_id": profile_device_id,
                        "serial_number": unknown,
                        "lot_number": unknown,
                        "observed_revision": {"state": "KNOWN", "value": "1"},
                        "installed": True,
                    }
                ],
                "observed_at": "2026-12-16T00:00:00Z",
                "observed_by": "test-agent",
                "provenance": {"created_by": "test-agent", "sources": []},
                "extensions": {},
            }
        with self.assertRaises(ProfileStateError):
            self.registry.bind_device(
                "helmet-001",
                "test-profile",
                revision=third.revision,
                profile_sha256=third.sha256,
                device_instance_id=device_instance_id,
                profile_device_id=profile_device_id,
                assembly_id=assembly_id,
                hardware_instance=hardware_instance(third.revision, third.sha256),
                compatibility_report=report,
                actor_id="test-agent",
            )

        trusted = ProfileRegistry(
            self.db_path,
            clock=lambda: 1_700_000_000.0,
            compatibility_check=lambda profile, evidence: evidence["status"] == "COMPATIBLE",
        )
        first_binding = trusted.bind_device(
            "helmet-001",
            "test-profile",
            revision=third.revision,
            profile_sha256=third.sha256,
            device_instance_id=device_instance_id,
            profile_device_id=profile_device_id,
            assembly_id=assembly_id,
            hardware_instance=hardware_instance(third.revision, third.sha256),
            compatibility_report=report,
            actor_id="test-agent",
        )
        self.assertEqual(first_binding.state, "ACTIVE")
        self.assertEqual(trusted.get_device_binding("helmet-001"), first_binding)

        driver_profile = copy.deepcopy(third.profile)
        driver_profile["status"] = "DRIVER_IMPLEMENTED"
        fourth = trusted.update(
            driver_profile,
            expected_revision=third.revision,
            expected_sha256=third.sha256,
            actor_id="test-agent",
        )
        next_report = {
            "status": "COMPATIBLE",
            "profile_id": "test-profile",
            "revision": fourth.revision,
            "profile_sha256": fourth.sha256,
            "resolver_id": "test-compatibility-resolver",
        }
        with self.assertRaises(ProfileConflictError):
            trusted.bind_device(
                "helmet-001",
                "test-profile",
                revision=fourth.revision,
                profile_sha256=fourth.sha256,
                device_instance_id=device_instance_id,
                profile_device_id=profile_device_id,
                assembly_id=assembly_id,
                hardware_instance=hardware_instance(fourth.revision, fourth.sha256),
                compatibility_report=next_report,
                actor_id="test-agent",
                expected_binding_sha256="0" * 64,
            )

        second_binding = trusted.bind_device(
            "helmet-001",
            "test-profile",
            revision=fourth.revision,
            profile_sha256=fourth.sha256,
            device_instance_id=device_instance_id,
            profile_device_id=profile_device_id,
            assembly_id=assembly_id,
            hardware_instance=hardware_instance(fourth.revision, fourth.sha256),
            compatibility_report=next_report,
            actor_id="test-agent",
            expected_binding_sha256=first_binding.binding_sha256,
        )
        self.assertEqual(second_binding.state, "ACTIVE")
        with sqlite3.connect(self.db_path) as db:
            states = [
                row[0]
                for row in db.execute(
                    """
                    SELECT state FROM device_bindings
                    WHERE device_id='helmet-001' ORDER BY binding_id
                    """
                ).fetchall()
            ]
        self.assertEqual(states, ["RETIRED", "ACTIVE"])

        retired = trusted.retire_device_binding(
            "helmet-001",
            expected_binding_sha256=second_binding.binding_sha256,
            actor_id="test-agent",
        )
        self.assertEqual(retired.state, "RETIRED")
        self.assertIsNone(trusted.get_device_binding("helmet-001"))

    def test_profile_and_device_binding_operations_are_tenant_isolated(self) -> None:
        owned = self.registry.create(
            make_profile("tenant-a-profile", actor_id="tenant-a-owner"),
            actor_id="tenant-a-owner",
            tenant_id="tenant-a",
        )
        self.assertEqual(
            self.registry.get("tenant-a-profile", tenant_id="tenant-a").tenant_id,
            "tenant-a",
        )
        self.assertEqual(self.registry.list_profiles(tenant_id="tenant-b"), [])
        self.assertEqual(len(self.registry.list_audit(tenant_id="tenant-a")), 1)
        self.assertEqual(self.registry.list_audit(tenant_id="tenant-b"), [])
        with sqlite3.connect(self.db_path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE profiles SET tenant_id='tenant-b' WHERE profile_id='tenant-a-profile'"
                )
        with self.assertRaises(ProfileNotFoundError):
            self.registry.get("tenant-a-profile", tenant_id="tenant-b")
        with self.assertRaises(ProfileNotFoundError):
            self.registry.export_profile("tenant-a-profile", tenant_id="tenant-b")
        with self.assertRaises(ProfileNotFoundError):
            self.registry.update(
                owned.profile,
                expected_revision=owned.revision,
                expected_sha256=owned.sha256,
                actor_id="tenant-b-operator",
                tenant_id="tenant-b",
            )

        tenant_b_registry = ProfileRegistry(
            self.db_path,
            clock=lambda: 1_700_000_000.0,
            compatibility_check=lambda profile, evidence: evidence.get("status") == "COMPATIBLE",
        )
        with self.assertRaises(ProfileNotFoundError):
            tenant_b_registry.bind_device(
                "device-b",
                "tenant-a-profile",
                revision=owned.revision,
                profile_sha256=owned.sha256,
                device_instance_id="unit-b",
                profile_device_id="sensor-b",
                assembly_id="assembly-b",
                hardware_instance={},
                compatibility_report={},
                actor_id="tenant-b-operator",
                tenant_id="tenant-b",
            )
        self.assertIsNone(
            tenant_b_registry.get_device_binding("device-a", tenant_id="tenant-b")
        )
        with self.assertRaises(ProfileNotFoundError):
            tenant_b_registry.retire_device_binding(
                "device-a",
                expected_binding_sha256="0" * 64,
                actor_id="tenant-b-operator",
                tenant_id="tenant-b",
            )

    def test_stale_writer_across_registry_instances_is_rejected(self) -> None:
        first_registry = self.registry
        second_registry = ProfileRegistry(
            self.db_path,
            clock=lambda: 1_700_000_001.0,
        )
        first = first_registry.create(make_profile(), actor_id="test-agent")
        stale = second_registry.get("test-profile")

        update_one = copy.deepcopy(first.profile)
        update_one["status"] = "SCHEMA_VALID"
        first_registry.update(
            update_one,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="writer-one",
        )

        update_two = copy.deepcopy(stale.profile)
        update_two["status"] = "SCHEMA_VALID"
        with self.assertRaises(ProfileConflictError):
            second_registry.update(
                update_two,
                expected_revision=stale.revision,
                expected_sha256=stale.sha256,
                actor_id="writer-two",
            )

    def test_future_database_schema_version_fails_closed(self) -> None:
        self.registry.create(make_profile(), actor_id="test-agent")
        with sqlite3.connect(self.db_path) as db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaises(ProfileStoreError):
            ProfileRegistry(self.db_path)

    def test_audit_log_contains_metadata_not_profile_payloads(self) -> None:
        first = self.registry.create(make_profile(), actor_id="test-agent")
        candidate = copy.deepcopy(first.profile)
        candidate["status"] = "SCHEMA_VALID"
        self.registry.update(
            candidate,
            expected_revision=first.revision,
            expected_sha256=first.sha256,
            actor_id="test-agent",
        )
        audit = self.registry.list_audit()
        self.assertEqual([item["operation"] for item in reversed(audit)], ["create", "update"])
        self.assertTrue(all("canonical_json" not in item for item in audit))
        self.assertTrue(all("extensions" not in item for item in audit))

    def test_missing_profile_is_reported(self) -> None:
        with self.assertRaises(ProfileNotFoundError):
            self.registry.get("missing-profile")


if __name__ == "__main__":
    unittest.main()
