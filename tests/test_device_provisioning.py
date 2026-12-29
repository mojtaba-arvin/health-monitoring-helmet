from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gateway.identity import AuthenticatedIdentity
from gateway.provisioning import (
    DeviceBinding,
    ProviderKeyRecord,
    ProvisioningError,
    ProvisioningService,
)
from gateway.store import SQLiteStore


class MemoryTestKeyProvider:
    """Deterministic test-only provider; private bytes remain in this test object."""

    provider_id = "test-provider"

    def __init__(self):
        self._keys: dict[str, bytes] = {}
        self._counter = 0
        self.fail_revoke = False
        self.fail_destroy = False

    def _issue(self, key_epoch: int, challenge_nonce: bytes) -> ProviderKeyRecord:
        self._counter += 1
        handle_id = f"handle-{key_epoch}-{self._counter}"
        private_bytes = secrets.token_bytes(32)
        self._keys[handle_id] = private_bytes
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
        if source_handle_id not in self._keys:
            raise RuntimeError("source test key handle is unavailable")
        return self._issue(key_epoch, challenge_nonce)

    def rotate(self, binding, *, current_handle_id, key_epoch, challenge_nonce):
        if current_handle_id not in self._keys:
            raise RuntimeError("current test key is unavailable")
        return self._issue(key_epoch, challenge_nonce)

    def recover(self, binding, *, key_epoch, challenge_nonce):
        return self._issue(key_epoch, challenge_nonce)

    def revoke_key(self, handle_id):
        if self.fail_revoke:
            raise RuntimeError("simulated provider revocation failure")
        self._keys.pop(handle_id, None)

    def destroy_key(self, handle_id):
        if self.fail_destroy:
            raise RuntimeError("simulated provider destruction failure")
        self._keys.pop(handle_id, None)


class MemoryProfileRegistry:
    def __init__(self):
        self.revision = SimpleNamespace(
            profile={
                "devices": [
                    {"device_id": "helmet-ppg-001"},
                ]
            },
            revision=1,
            sha256="a" * 64,
            status="CAPABILITY_COMPATIBLE",
        )
        self.bindings = {}

    def bind(self, device_id, device_instance_id="helmet-unit-001", assembly_id="assembly-001"):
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

    def get(self, profile_id, revision):
        if profile_id != "helmet-reference" or revision != 1:
            raise KeyError("profile revision not found")
        return self.revision

    def get_device_binding(self, device_id):
        return self.bindings.get(device_id)


class DeviceProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.now = 1_000.0
        self.store = SQLiteStore(
            Path(self.tempdir.name) / "gateway.db",
            retention_seconds=60,
            tombstone_retention_seconds=120,
            clock=lambda: self.now,
        )
        self.provider = MemoryTestKeyProvider()
        self.profile_registry = MemoryProfileRegistry()
        self.profile_registry.bind("device-001")
        self.profile_registry.bind("device-002", assembly_id="assembly-002")
        self.profile_registry.bind("device-003", device_instance_id="helmet-unit-002", assembly_id="assembly-002")
        self.service = ProvisioningService(
            self.store,
            self.provider,
            self.profile_registry,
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
            session_id="session-1",
        )
        self.binding = DeviceBinding(
            tenant_id="tenant-a",
            device_id="device-001",
            device_instance_id="helmet-unit-001",
            profile_device_id="helmet-ppg-001",
            profile_id="helmet-reference",
            profile_revision=1,
            profile_revision_sha256="a" * 64,
            assembly_id="assembly-001",
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def enroll(self):
        challenge = self.service.begin_enrollment(self.admin, self.binding)
        identity = self.service.complete_enrollment(
            self.admin, challenge.challenge_id, challenge.nonce
        )
        return challenge, identity

    def test_device_identity_is_bound_and_secret_free(self):
        challenge, identity = self.enroll()
        self.assertEqual(identity["state"], "active")
        self.assertEqual(identity["current_key_epoch"], 1)
        self.assertEqual(identity["device_instance_id"], self.binding.device_instance_id)
        self.assertEqual(identity["profile_id"], self.binding.profile_id)
        self.assertEqual(identity["profile_revision_sha256"], self.binding.profile_revision_sha256)
        self.assertEqual(identity["assembly_id"], self.binding.assembly_id)
        self.assertTrue(
            self.service.is_current_key(
                "tenant-a",
                identity["device_id"],
                1,
                identity["key_provider_id"],
                identity["key_handle_id"],
            )
        )

        public_record = json.dumps(identity, sort_keys=True)
        for forbidden in ("private_key", "secret", "credential", challenge.nonce):
            self.assertNotIn(forbidden, public_record)

        schema_path = Path(__file__).resolve().parents[1] / "schemas" / "device-identity.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(set(identity), set(schema["properties"]))
        self.assertFalse(
            any(
                "private" in name or "secret" in name or "credential" in name
                for name in schema["properties"]
            )
        )

        with closing_connection(self.store) as db:
            columns = {
                row["name"]
                for row in db.execute("PRAGMA table_info(device_identities)").fetchall()
            }
            self.assertFalse(
                any("private" in name or "secret" in name or "credential" in name for name in columns)
            )
            challenge_row = db.execute(
                "SELECT nonce_sha256 FROM device_identity_challenges WHERE challenge_id=?",
                (challenge.challenge_id,),
            ).fetchone()
            self.assertEqual(
                challenge_row["nonce_sha256"],
                hashlib.sha256(challenge.nonce.encode("utf-8")).hexdigest(),
            )

        with self.assertRaises(ProvisioningError):
            self.service.complete_enrollment(self.admin, challenge.challenge_id, challenge.nonce)

        with self.assertRaises(ProvisioningError):
            self.service.begin_enrollment(self.admin, self.binding)

        wrong_revision = DeviceBinding(
            tenant_id="tenant-a",
            device_id="device-002",
            device_instance_id="helmet-unit-001",
            profile_device_id="helmet-ppg-001",
            profile_id="helmet-reference",
            profile_revision=1,
            profile_revision_sha256="b" * 64,
            assembly_id="assembly-002",
        )
        with self.assertRaises(ProvisioningError):
            self.service.begin_enrollment(self.admin, wrong_revision)

        other_tenant_admin = AuthenticatedIdentity(
            tenant_id="tenant-b",
            role="identity_admin",
            purposes=frozenset({"manage_identities"}),
            device_ids=frozenset(),
            profile_ids=frozenset(),
            user_id="admin-2",
            session_id="session-3",
        )
        with self.assertRaises(ProvisioningError):
            self.service.begin_enrollment(
                other_tenant_admin,
                DeviceBinding(
                    tenant_id="tenant-b",
                    device_id="device-001",
                    device_instance_id="helmet-unit-001",
                    profile_device_id="helmet-ppg-001",
                    profile_id="helmet-reference",
                    profile_revision=1,
                    profile_revision_sha256="a" * 64,
                    assembly_id="assembly-001",
                ),
            )

        operator = AuthenticatedIdentity(
            tenant_id="tenant-a",
            role="operator",
            purposes=frozenset({"manage_identities"}),
            device_ids=frozenset(),
            profile_ids=frozenset(),
            user_id="operator-1",
            session_id="session-2",
        )
        with self.assertRaises(PermissionError):
            self.service.begin_enrollment(operator, DeviceBinding(
                tenant_id="tenant-a",
                device_id="device-002",
                device_instance_id="helmet-unit-001",
                profile_device_id="helmet-ppg-001",
                profile_id="helmet-reference",
                profile_revision=1,
                profile_revision_sha256="b" * 64,
                assembly_id="assembly-002",
            ))

    def test_import_uses_opaque_provider_handle_not_private_key_bytes(self):
        source = self.provider._issue(7, b"source-challenge")
        binding = DeviceBinding(
            tenant_id="tenant-a",
            device_id="device-003",
            device_instance_id="helmet-unit-002",
            profile_device_id="helmet-ppg-001",
            profile_id="helmet-reference",
            profile_revision=1,
            profile_revision_sha256="a" * 64,
            assembly_id="assembly-002",
        )
        challenge = self.service.begin_enrollment(self.admin, binding)
        identity = self.service.complete_enrollment(
            self.admin,
            challenge.challenge_id,
            challenge.nonce,
            source_handle_id=source.handle_id,
        )
        self.assertNotEqual(identity["key_handle_id"], source.handle_id)
        self.assertEqual(identity["current_key_epoch"], 1)
        self.assertIn(source.handle_id, self.provider._keys)
        serialized = json.dumps(identity, sort_keys=True)
        self.assertNotIn(source.handle_id, serialized)
        self.assertNotIn("private_key", serialized)
        actions = {
            row["action"]
            for row in self.store.list_security_audit("tenant-a", limit=100)
        }
        self.assertIn("device_key_import", actions)

    def test_profile_binding_is_rechecked_before_key_creation(self):
        challenge = self.service.begin_enrollment(self.admin, self.binding)
        self.profile_registry.bindings["device-001"].state = "RETIRED"
        with self.assertRaises(ProvisioningError):
            self.service.complete_enrollment(
                self.admin, challenge.challenge_id, challenge.nonce
            )
        self.assertEqual(self.provider._keys, {})

    def test_provisioning_rotation_and_revocation(self):
        _, identity = self.enroll()
        device_id = identity["device_id"]
        old_handle = identity["key_handle_id"]

        self.provider.fail_revoke = True
        rotated = self.service.rotate_key(self.admin, device_id)
        new_handle = rotated["key_handle_id"]
        self.assertEqual(rotated["current_key_epoch"], 2)
        self.assertEqual(rotated["state"], "rotation_pending")
        self.assertTrue(
            self.service.is_current_key(
                "tenant-a", device_id, 2, self.provider.provider_id, new_handle
            )
        )
        self.assertFalse(
            self.service.is_current_key(
                "tenant-a", device_id, 1, self.provider.provider_id, old_handle
            )
        )

        self.provider.fail_revoke = False
        resolved = self.service.retry_pending_revocations(self.admin, device_id)
        self.assertEqual(resolved["state"], "active")
        self.assertNotIn(old_handle, self.provider._keys)

        revoked = self.service.revoke_device(self.admin, device_id)
        self.assertEqual(revoked["state"], "revoked")
        self.assertFalse(
            self.service.is_current_key(
                "tenant-a", device_id, 2, self.provider.provider_id, new_handle
            )
        )

        revoked_again = self.service.revoke_device(self.admin, device_id)
        self.assertEqual(revoked_again["state"], "revoked")
        self.assertEqual(
            revoked_again["current_key_epoch"], revoked["current_key_epoch"]
        )
        self.assertEqual(self.provider._keys, {})

        recovered = self.service.recover_device(self.admin, device_id)
        recovery_handle = recovered["key_handle_id"]
        self.assertEqual(recovered["state"], "active")
        self.assertEqual(recovered["current_key_epoch"], 3)
        self.assertTrue(
            self.service.is_current_key(
                "tenant-a", device_id, 3, self.provider.provider_id, recovery_handle
            )
        )

        reset = self.service.factory_reset(self.admin, device_id)
        self.assertEqual(reset["state"], "factory_reset")
        self.assertFalse(
            self.service.is_current_key(
                "tenant-a", device_id, 3, self.provider.provider_id, recovery_handle
            )
        )
        self.assertEqual(self.provider._keys, {})

        reset_again = self.service.factory_reset(self.admin, device_id)
        self.assertEqual(reset_again["state"], "factory_reset")
        self.assertEqual(self.provider._keys, {})

        audit_rows = self.store.list_security_audit("tenant-a", limit=100)
        audit_actions = [row["action"] for row in audit_rows]
        self.assertEqual(audit_actions.count("device_key_revoke"), 2)
        self.assertEqual(audit_actions.count("device_factory_reset"), 2)
        actions = set(audit_actions)
        self.assertTrue(
            {
                "device_enroll",
                "device_key_rotate",
                "device_key_retry",
                "device_key_revoke",
                "device_recover",
                "device_factory_reset",
            } <= actions
        )


    def test_key_state_readback_is_non_secret_and_fail_closed(self):
        _, identity = self.enroll()
        device_id = identity["device_id"]

        active = self.service.repository.list_key_states("tenant-a", device_id)
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["state"], "active")
        self.assertEqual(set(active[0]), {"key_epoch", "provider_id", "state"})

        self.provider.fail_destroy = True
        reset = self.service.factory_reset(self.admin, device_id)
        self.assertEqual(reset["state"], "factory_reset")
        pending = self.service.repository.list_key_states("tenant-a", device_id)
        self.assertEqual(pending[0]["state"], "revocation_pending")
        self.assertNotIn("handle_id", pending[0])

        self.provider.fail_destroy = False
        self.service.factory_reset(self.admin, device_id)
        destroyed = self.service.repository.list_key_states("tenant-a", device_id)
        self.assertEqual(destroyed[0]["state"], "destroyed")


def closing_connection(store):
    from contextlib import closing

    return closing(store._connect())


if __name__ == "__main__":
    unittest.main()
