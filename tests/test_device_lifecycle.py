from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gateway.device_lifecycle import (
    DeviceLifecycleConflictError,
    DeviceLifecycleService,
    DeviceLifecycleStateError,
    HMACEnrollmentProofVerifier,
)
from gateway.device_registry import DeviceRegistry
from gateway.identity import AuthenticatedIdentity
from gateway.provisioning import DeviceBinding, ProviderKeyRecord, ProvisioningService
from gateway.store import SQLiteStore


class MemoryTestKeyProvider:
    provider_id = "lifecycle-test-provider"

    def __init__(self):
        self.keys: dict[str, bytes] = {}
        self.counter = 0
        self.fail_destroy = False

    def _issue(self, key_epoch: int, challenge_nonce: bytes) -> ProviderKeyRecord:
        self.counter += 1
        handle_id = f"lifecycle-handle-{key_epoch}-{self.counter}"
        private_bytes = secrets.token_bytes(32)
        self.keys[handle_id] = private_bytes
        proof = hmac.new(private_bytes, challenge_nonce, hashlib.sha256).digest()
        return ProviderKeyRecord(
            provider_id=self.provider_id,
            handle_id=handle_id,
            public_key_sha256=hashlib.sha256(b"public:" + private_bytes).hexdigest(),
            attestation_sha256=hashlib.sha256(proof).hexdigest(),
            key_epoch=key_epoch,
            attestation_verified=True,
        )

    def provision(self, binding, *, key_epoch, challenge_nonce):
        return self._issue(key_epoch, challenge_nonce)

    def import_key(self, binding, *, source_handle_id, key_epoch, challenge_nonce):
        if source_handle_id not in self.keys:
            raise RuntimeError("source lifecycle test key is unavailable")
        return self._issue(key_epoch, challenge_nonce)

    def rotate(self, binding, *, current_handle_id, key_epoch, challenge_nonce):
        if current_handle_id not in self.keys:
            raise RuntimeError("current lifecycle test key is unavailable")
        return self._issue(key_epoch, challenge_nonce)

    def recover(self, binding, *, key_epoch, challenge_nonce):
        return self._issue(key_epoch, challenge_nonce)

    def revoke_key(self, handle_id):
        self.keys.pop(handle_id, None)

    def destroy_key(self, handle_id):
        if self.fail_destroy:
            raise RuntimeError("simulated key destruction failure")
        self.keys.pop(handle_id, None)


class MemoryProfileRegistry:
    def __init__(self):
        self.profile = SimpleNamespace(
            profile={"devices": [{"device_id": "helmet-ppg-001"}]},
            revision=1,
            sha256="a" * 64,
            status="CAPABILITY_COMPATIBLE",
        )
        self.bindings = {}

    def bind(self, device_id, device_instance_id, assembly_id):
        self.bindings[device_id] = SimpleNamespace(
            device_id=device_id,
            profile_id="helmet-reference",
            revision=1,
            profile_sha256="a" * 64,
            state="ACTIVE",
            device_instance_id=device_instance_id,
            profile_device_id="helmet-ppg-001",
            assembly_id=assembly_id,
        )

    def get(self, profile_id, revision, tenant_id=None):
        if profile_id != "helmet-reference" or revision != 1:
            raise KeyError("profile revision not found")
        return self.profile

    def get_device_binding(self, device_id):
        return self.bindings.get(device_id)


class DeviceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.now = 10_000.0
        self.store = SQLiteStore(
            Path(self.tempdir.name) / "gateway.db",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now,
        )
        self.registry = DeviceRegistry(
            Path(self.tempdir.name) / "inventory.db",
            clock=lambda: self.now,
        )
        self.provider = MemoryTestKeyProvider()
        self.profiles = MemoryProfileRegistry()
        self.provisioning = ProvisioningService(
            self.store,
            self.provider,
            self.profiles,
            challenge_ttl_seconds=30,
            clock=lambda: self.now,
        )
        self.admin = AuthenticatedIdentity(
            tenant_id="tenant-a",
            role="identity_admin",
            purposes=frozenset({"manage_identities"}),
            device_ids=frozenset(),
            profile_ids=frozenset(),
            user_id="admin-1",
            session_id="session-admin",
        )
        self.operator = AuthenticatedIdentity(
            tenant_id="tenant-a",
            role="operator",
            purposes=frozenset({"manage_device_profile_binding", "view_device_inventory"}),
            device_ids=frozenset({f"helmet-unit-{number:03d}" for number in range(1, 6)}),
            profile_ids=frozenset({"helmet-reference"}),
            user_id="operator-1",
            session_id="session-operator",
        )
        self.verifier = HMACEnrollmentProofVerifier(
            {
                "qr": b"qr-enrollment-secret-0000000000000000",
                "ble": b"ble-enrollment-secret-000000000000000",
                "usb": b"usb-enrollment-secret-000000000000000",
                "factory_token": b"factory-token-secret-00000000000000",
            }
        )
        self.lifecycle = DeviceLifecycleService(
            self.store,
            self.registry,
            self.provisioning,
            self.profiles,
            self.verifier,
            clock=lambda: self.now,
        )
        self.bindings = {}
        for number in range(1, 6):
            compatible = number != 2
            self.register_device(number, compatible=compatible)

    def tearDown(self):
        self.tempdir.cleanup()

    def register_device(self, number: int, *, compatible: bool = True):
        device_id = f"device-{number:03d}"
        instance_id = f"helmet-unit-{number:03d}"
        assembly_id = f"assembly-{number:03d}"
        descriptor_id = "helmet-ppg-001" if compatible else "unmatched-ppg-999"
        self.profiles.bind(device_id, instance_id, assembly_id)
        self.registry.enroll_device(
            "tenant-a",
            instance_id,
            board={"vendor": "Acme", "model": "Helmet", "revision": "A"},
            components=[
                {
                    "component_id": "ppg-1",
                    "descriptor_id": descriptor_id,
                    "role": "ppg",
                    "vendor": "Acme",
                    "model": "PPG",
                    "revision": "1",
                    "installed": True,
                }
            ],
            actor_id="admin-1",
        )
        self.bindings[device_id] = DeviceBinding(
            tenant_id="tenant-a",
            device_id=device_id,
            device_instance_id=instance_id,
            profile_device_id="helmet-ppg-001",
            profile_id="helmet-reference",
            profile_revision=1,
            profile_revision_sha256="a" * 64,
            assembly_id=assembly_id,
        )

    def enroll(self, number: int = 1, method: str = "qr"):
        binding = self.bindings[f"device-{number:03d}"]
        challenge = self.lifecycle.begin_enrollment(self.admin, binding, method=method)
        proof = self.verifier.sign(method, binding, challenge.challenge_id, challenge.nonce)
        record = self.lifecycle.complete_enrollment(
            self.admin, challenge.challenge_id, challenge.nonce, proof
        )
        return record, challenge, proof

    def test_device_lifecycle_transitions_are_versioned_and_fail_closed(self):
        record, _, _ = self.enroll()
        self.assertEqual(record["lifecycle_state"], "PROVISIONED")
        self.assertEqual(record["revision"], 1)
        schema_path = (
            Path(__file__).resolve().parents[1] / "schemas" / "device-lifecycle.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(set(record), set(schema["properties"]))
        self.assertFalse(schema["additionalProperties"])
        with self.assertRaises(DeviceLifecycleStateError):
            self.lifecycle.repository.transition(
                "tenant-a",
                record["device_instance_id"],
                expected_revision=record["revision"],
                to_state="RETIRED",
                action="retire",
                actor_id="admin-1",
                outcome="success",
                metadata={},
            )

        active = self.lifecycle.activate(
            self.admin, "helmet-unit-001", expected_revision=record["revision"]
        )
        self.assertEqual(active["lifecycle_state"], "ACTIVE")
        self.assertEqual(active["revision"], 2)

        suspended = self.lifecycle.suspend(
            self.admin, "helmet-unit-001", expected_revision=active["revision"]
        )
        self.assertEqual(suspended["lifecycle_state"], "SUSPENDED")
        self.assertEqual(suspended["revision"], 3)

        recovered = self.lifecycle.activate(
            self.admin, "helmet-unit-001", expected_revision=suspended["revision"]
        )
        self.assertEqual(recovered["lifecycle_state"], "ACTIVE")
        self.assertEqual(recovered["revision"], 4)

        with self.assertRaises(DeviceLifecycleConflictError):
            self.lifecycle.suspend(
                self.admin, "helmet-unit-001", expected_revision=active["revision"]
            )

        retired = self.lifecycle.retire(
            self.admin, "helmet-unit-001", expected_revision=recovered["revision"]
        )
        self.assertTrue(retired["retired"])
        self.assertEqual(retired["state"], "RETIRED")
        self.assertEqual(retired["record"]["revision"], 5)
        with self.assertRaises(DeviceLifecycleStateError):
            self.lifecycle.activate(
                self.admin, "helmet-unit-001", expected_revision=retired["record"]["revision"]
            )

    def test_enrollment_methods_are_role_scoped_audited_and_secret_safe(self):
        for number, method in enumerate(("qr", "ble", "usb", "factory_token"), start=1):
            record, challenge, proof = self.enroll(number, method)
            self.assertEqual(record["enrollment_method"], method)
            events = self.lifecycle.list_events(
                self.operator, f"helmet-unit-{number:03d}"
            )
            self.assertEqual(events[0]["metadata"]["enrollment_method"], method)
            rendered = json.dumps(events, sort_keys=True)
            self.assertNotIn(challenge.nonce, rendered)
            self.assertNotIn(proof, rendered)
            self.assertNotIn("key_handle_id", rendered)

        with self.assertRaises(PermissionError):
            self.lifecycle.begin_enrollment(
                self.operator, self.bindings["device-005"], method="qr"
            )

        binding = self.bindings["device-005"]
        challenge = self.lifecycle.begin_enrollment(self.admin, binding, method="qr")
        with self.assertRaises(PermissionError):
            self.lifecycle.complete_enrollment(
                self.admin, challenge.challenge_id, challenge.nonce, "0" * 64
            )
        self.assertIsNone(self.lifecycle.repository.get("tenant-a", binding.device_instance_id))
        events = self.lifecycle.list_events(self.operator, binding.device_instance_id)
        self.assertEqual(events[0]["outcome"], "denied")
        self.assertEqual(events[0]["metadata"]["reason_code"], "invalid_channel_proof")

    def test_suspension_revokes_or_restricts_credentials_and_delivery(self):
        record, _, _ = self.enroll()
        active = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=record["revision"]
        )
        identity = self.provisioning.get_identity(self.admin, record["device_id"])
        self.assertTrue(
            self.provisioning.is_current_key(
                "tenant-a",
                record["device_id"],
                identity["current_key_epoch"],
                identity["key_provider_id"],
                identity["key_handle_id"],
            )
        )

        suspended = self.lifecycle.suspend(
            self.admin, record["device_instance_id"], expected_revision=active["revision"]
        )
        self.assertEqual(suspended["lifecycle_state"], "SUSPENDED")
        self.assertFalse(
            self.provisioning.is_current_key(
                "tenant-a",
                record["device_id"],
                identity["current_key_epoch"],
                identity["key_provider_id"],
                identity["key_handle_id"],
            )
        )

    def test_external_identity_revocation_is_reflected_in_lifecycle_state(self):
        record, _, _ = self.enroll()
        active = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=record["revision"]
        )
        self.provisioning.revoke_device(self.admin, record["device_id"])

        observed = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=active["revision"]
        )
        self.assertEqual(observed["lifecycle_state"], "SUSPENDED")

    def test_retirement_revokes_identity_and_triggers_secure_wipe_contract(self):
        record, _, _ = self.enroll()
        active = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=record["revision"]
        )
        retired = self.lifecycle.retire(
            self.admin, record["device_instance_id"], expected_revision=active["revision"]
        )
        self.assertTrue(retired["retired"])
        self.assertTrue(retired["wipe_complete"])
        self.assertEqual(retired["record"]["lifecycle_state"], "RETIRED")
        self.assertEqual(self.provider.keys, {})
        key_states = self.provisioning.repository.list_key_states("tenant-a", record["device_id"])
        self.assertTrue(key_states)
        self.assertTrue(all(item["state"] == "destroyed" for item in key_states))
        inventory = self.registry.list_devices(
            "tenant-a", device_ids={record["device_instance_id"]}
        )[0]
        self.assertEqual(inventory["lifecycle_state"], "DECOMMISSIONED")

    def test_partial_key_wipe_never_marks_device_retired(self):
        record, _, _ = self.enroll()
        active = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=record["revision"]
        )
        self.provider.fail_destroy = True
        pending = self.lifecycle.retire(
            self.admin, record["device_instance_id"], expected_revision=active["revision"]
        )
        self.assertFalse(pending["retired"])
        self.assertEqual(pending["state"], "SUSPENDED")
        self.assertFalse(pending["wipe_complete"])
        self.assertEqual(pending["pending_key_epochs"], [1])
        self.assertNotEqual(pending["record"]["lifecycle_state"], "RETIRED")
        with self.assertRaises(DeviceLifecycleStateError):
            self.lifecycle.activate(
                self.admin,
                record["device_instance_id"],
                expected_revision=pending["record"]["revision"],
            )

        self.provider.fail_destroy = False
        retired = self.lifecycle.retire(
            self.admin,
            record["device_instance_id"],
            expected_revision=pending["record"]["revision"],
        )
        self.assertTrue(retired["retired"])
        self.assertEqual(retired["state"], "RETIRED")

    def test_bulk_update_respects_profile_compatibility_and_partial_acknowledgement(self):
        first, _, _ = self.enroll(1)
        second, _, _ = self.enroll(2)
        first = self.lifecycle.activate(
            self.admin, first["device_instance_id"], expected_revision=first["revision"]
        )
        second = self.lifecycle.activate(
            self.admin, second["device_instance_id"], expected_revision=second["revision"]
        )

        result = self.lifecycle.bulk_update_profile(
            self.operator,
            [first["device_instance_id"], second["device_instance_id"]],
            profile_id="helmet-reference",
            profile_revision=1,
            profile_sha256="a" * 64,
        )
        self.assertEqual(result["requested"], 2)
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(result["results"][0]["status"], "accepted")
        self.assertEqual(result["results"][1]["status"], "rejected")

    def test_lifecycle_state_is_visible_in_fleet_dashboard(self):
        record, _, _ = self.enroll()
        active = self.lifecycle.activate(
            self.admin, record["device_instance_id"], expected_revision=record["revision"]
        )
        self.lifecycle.suspend(
            self.admin, record["device_instance_id"], expected_revision=active["revision"]
        )
        devices = self.lifecycle.fleet_projection(self.operator)
        device = next(
            item for item in devices if item["device_instance_id"] == record["device_instance_id"]
        )
        self.assertEqual(device["lifecycle_state"], "SUSPENDED")
        self.assertNotIn("device_id", device)
        self.assertNotIn("location", device)
        self.assertNotIn("key_handle_id", device)
        self.assertNotIn("enrollment_proof", device)


if __name__ == "__main__":
    unittest.main()
