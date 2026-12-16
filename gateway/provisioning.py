"""Per-device provisioning, attestation, and opaque key lifecycle."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Protocol

from .audit import AuditWriter
from .authorization import AuthorizationPolicy
from .identity import IDENTITY_ID, PROFILE_ID
from .store import GatewayError

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
class ProvisioningError(GatewayError):
    """Fail-closed device provisioning or key lifecycle error."""


@dataclass(frozen=True)
class DeviceBinding:
    """Immutable tenant/device/profile-revision/assembly binding."""

    tenant_id: str
    device_id: str
    device_instance_id: str
    profile_id: str
    profile_revision: int
    profile_revision_sha256: str
    assembly_id: str

    def validate(self) -> None:
        identifiers = (
            self.tenant_id,
            self.device_id,
            self.device_instance_id,
            self.profile_id,
            self.assembly_id,
        )
        if any(not isinstance(value, str) or not IDENTITY_ID.fullmatch(value) for value in identifiers):
            raise ProvisioningError("device binding identifiers must be bounded opaque values")
        if not PROFILE_ID.fullmatch(self.profile_id):
            raise ProvisioningError("profile identifier is invalid")
        if type(self.profile_revision) is not int or self.profile_revision < 1:
            raise ProvisioningError("profile revision must be a positive integer")
        if not isinstance(self.profile_revision_sha256, str) or not _SHA256.fullmatch(
            self.profile_revision_sha256
        ):
            raise ProvisioningError("profile revision must be a SHA-256 digest")


@dataclass(frozen=True)
class ProviderKeyRecord:
    """Public provider metadata; private key bytes are never returned."""

    provider_id: str
    handle_id: str
    public_key_sha256: str
    attestation_sha256: str
    key_epoch: int
    attestation_verified: bool

    def validate(self, expected_provider_id: str, expected_epoch: int) -> None:
        if (
            not isinstance(self.provider_id, str)
            or not isinstance(self.handle_id, str)
            or not isinstance(self.public_key_sha256, str)
            or not isinstance(self.attestation_sha256, str)
            or type(self.key_epoch) is not int
            or not IDENTITY_ID.fullmatch(self.provider_id)
            or not IDENTITY_ID.fullmatch(self.handle_id)
            or self.provider_id != expected_provider_id
            or self.key_epoch != expected_epoch
            or not _SHA256.fullmatch(self.public_key_sha256)
            or not _SHA256.fullmatch(self.attestation_sha256)
            or self.attestation_verified is not True
        ):
            raise ProvisioningError("key provider returned invalid or unverified metadata")


class DeviceKeyProvider(Protocol):
    """Secure-element/provider boundary. Implementations must not export private keys."""

    @property
    def provider_id(self) -> str:
        """Stable provider implementation identifier."""

    def provision(
        self, binding: DeviceBinding, *, key_epoch: int, challenge_nonce: bytes
    ) -> ProviderKeyRecord:
        """Create a key inside the provider and verify its enrollment challenge."""

    def import_key(
        self,
        binding: DeviceBinding,
        *,
        source_handle_id: str,
        key_epoch: int,
        challenge_nonce: bytes,
    ) -> ProviderKeyRecord:
        """Import an opaque provider-local handle without accepting private key bytes."""

    def rotate(
        self,
        binding: DeviceBinding,
        *,
        current_handle_id: str,
        key_epoch: int,
        challenge_nonce: bytes,
    ) -> ProviderKeyRecord:
        """Create and attest a replacement key without exporting key material."""

    def recover(
        self, binding: DeviceBinding, *, key_epoch: int, challenge_nonce: bytes
    ) -> ProviderKeyRecord:
        """Create and attest a replacement key when the prior handle is unavailable."""

    def revoke_key(self, handle_id: str) -> None:
        """Revoke one opaque provider handle."""

    def destroy_key(self, handle_id: str) -> None:
        """Destroy one revoked handle where supported by the provider."""


@dataclass(frozen=True)
class EnrollmentChallenge:
    """One-time challenge returned to the device/provisioning client."""

    challenge_id: str
    nonce: str
    expires_at: float


class ProvisioningRepository:
    """Additive SQLite tables for identity metadata; never stores key material."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self._initialize()

    def _initialize(self) -> None:
        with closing(self.store._connect()) as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS device_identity_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    profile_revision INTEGER NOT NULL,
                    profile_revision_sha256 TEXT NOT NULL,
                    assembly_id TEXT NOT NULL,
                    nonce_sha256 TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    consumed_at REAL,
                    actor_user_id TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_device_enrollment
                    ON device_identity_challenges(tenant_id, device_instance_id)
                    WHERE consumed_at IS NULL;
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_device_identity_id
                    ON device_identity_challenges(device_id)
                    WHERE consumed_at IS NULL;
                CREATE TABLE IF NOT EXISTS device_identities (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    profile_revision INTEGER NOT NULL,
                    profile_revision_sha256 TEXT NOT NULL,
                    assembly_id TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN (
                        'active', 'rotation_pending', 'recovery_required',
                        'revoked', 'factory_reset'
                    )),
                    current_key_epoch INTEGER NOT NULL,
                    key_provider_id TEXT NOT NULL,
                    key_handle_id TEXT NOT NULL,
                    public_key_sha256 TEXT NOT NULL,
                    attestation_sha256 TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    revoked_at REAL,
                    PRIMARY KEY(tenant_id, device_id),
                    UNIQUE(device_id),
                    UNIQUE(tenant_id, device_instance_id)
                );
                CREATE TABLE IF NOT EXISTS device_identity_keys (
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    key_epoch INTEGER NOT NULL,
                    provider_id TEXT NOT NULL,
                    handle_id TEXT NOT NULL,
                    public_key_sha256 TEXT NOT NULL,
                    attestation_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN (
                        'active', 'revocation_pending', 'revoked', 'destroyed'
                    )),
                    created_at REAL NOT NULL,
                    revoked_at REAL,
                    destroyed_at REAL,
                    PRIMARY KEY(tenant_id, device_id, key_epoch),
                    UNIQUE(tenant_id, provider_id, handle_id),
                    FOREIGN KEY(tenant_id, device_id)
                        REFERENCES device_identities(tenant_id, device_id)
                );
                """
            )

    def create_challenge(
        self,
        *,
        challenge_id: str,
        binding: DeviceBinding,
        nonce_sha256: str,
        expires_at: float,
        actor_user_id: str,
        now: float,
    ) -> None:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "DELETE FROM device_identity_challenges WHERE expires_at <= ?",
                    (now,),
                )
                pending = db.execute(
                    """
                    SELECT 1 FROM device_identity_challenges
                    WHERE tenant_id=? AND device_instance_id=? AND consumed_at IS NULL
                    """,
                    (binding.tenant_id, binding.device_instance_id),
                ).fetchone()
                if pending:
                    raise ProvisioningError("a device enrollment challenge is already pending")
                db.execute(
                    """
                    INSERT INTO device_identity_challenges(
                        challenge_id, tenant_id, device_id, device_instance_id,
                        profile_id, profile_revision, profile_revision_sha256,
                        assembly_id, nonce_sha256, expires_at, consumed_at,
                        actor_user_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                    """,
                    (
                        challenge_id,
                        binding.tenant_id,
                        binding.device_id,
                        binding.device_instance_id,
                        binding.profile_id,
                        binding.profile_revision,
                        binding.profile_revision_sha256,
                        binding.assembly_id,
                        nonce_sha256,
                        expires_at,
                        actor_user_id,
                        now,
                    ),
                )
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

    def get_challenge(self, challenge_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                "SELECT * FROM device_identity_challenges WHERE challenge_id=?",
                (challenge_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_challenge(self, challenge_id: str) -> None:
        with closing(self.store._connect()) as db:
            db.execute(
                "DELETE FROM device_identity_challenges WHERE challenge_id=? AND consumed_at IS NULL",
                (challenge_id,),
            )

    def get_identity(self, tenant_id: str, device_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                "SELECT * FROM device_identities WHERE tenant_id=? AND device_id=?",
                (tenant_id, device_id),
            ).fetchone()
        return dict(row) if row else None

    def get_identity_by_device_id(self, device_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                "SELECT * FROM device_identities WHERE device_id=?",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_identity_by_instance(
        self, tenant_id: str, device_instance_id: str
    ) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                """
                SELECT * FROM device_identities
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant_id, device_instance_id),
            ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _insert_key(db: Any, identity: dict[str, Any], key: ProviderKeyRecord, now: float) -> None:
        db.execute(
            """
            INSERT INTO device_identity_keys(
                tenant_id, device_id, key_epoch, provider_id, handle_id,
                public_key_sha256, attestation_sha256, state, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)
            """,
            (
                identity["tenant_id"],
                identity["device_id"],
                key.key_epoch,
                key.provider_id,
                key.handle_id,
                key.public_key_sha256,
                key.attestation_sha256,
                now,
            ),
        )

    def consume_and_create(
        self,
        *,
        challenge_id: str,
        nonce_sha256: str,
        now: float,
        identity: dict[str, Any],
        key: ProviderKeyRecord,
    ) -> None:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                challenge = db.execute(
                    "SELECT * FROM device_identity_challenges WHERE challenge_id=?",
                    (challenge_id,),
                ).fetchone()
                if (
                    challenge is None
                    or challenge["tenant_id"] != identity["tenant_id"]
                    or challenge["device_id"] != identity["device_id"]
                    or challenge["device_instance_id"] != identity["device_instance_id"]
                    or challenge["profile_id"] != identity["profile_id"]
                    or challenge["profile_revision"] != identity["profile_revision"]
                    or challenge["profile_revision_sha256"] != identity["profile_revision_sha256"]
                    or challenge["assembly_id"] != identity["assembly_id"]
                    or challenge["nonce_sha256"] != nonce_sha256
                    or challenge["consumed_at"] is not None
                    or challenge["expires_at"] <= now
                ):
                    raise ProvisioningError("enrollment challenge is invalid, expired, or already consumed")
                updated = db.execute(
                    """
                    UPDATE device_identity_challenges SET consumed_at=?
                    WHERE challenge_id=? AND consumed_at IS NULL AND expires_at>?
                    """,
                    (now, challenge_id, now),
                )
                if updated.rowcount != 1:
                    raise ProvisioningError("enrollment challenge was already consumed")
                db.execute(
                    """
                    INSERT INTO device_identities(
                        tenant_id, device_id, device_instance_id, profile_id,
                        profile_revision, profile_revision_sha256, assembly_id,
                        state, current_key_epoch,
                        key_provider_id, key_handle_id, public_key_sha256,
                        attestation_sha256, created_at, updated_at, revoked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        identity["tenant_id"],
                        identity["device_id"],
                        identity["device_instance_id"],
                        identity["profile_id"],
                        identity["profile_revision"],
                        identity["profile_revision_sha256"],
                        identity["assembly_id"],
                        key.key_epoch,
                        key.provider_id,
                        key.handle_id,
                        key.public_key_sha256,
                        key.attestation_sha256,
                        now,
                        now,
                    ),
                )
                self._insert_key(db, identity, key, now)
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

    def rotate_identity(
        self,
        *,
        tenant_id: str,
        device_id: str,
        key: ProviderKeyRecord,
        now: float,
    ) -> str:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT * FROM device_identities WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()
                if row is None or row["state"] != "active":
                    raise ProvisioningError("only an active device identity can rotate")
                if key.key_epoch != int(row["current_key_epoch"]) + 1:
                    raise ProvisioningError("key epoch must advance exactly once")
                old_handle = row["key_handle_id"]
                db.execute(
                    """
                    UPDATE device_identity_keys SET state='revocation_pending'
                    WHERE tenant_id=? AND device_id=? AND handle_id=?
                    """,
                    (tenant_id, device_id, old_handle),
                )
                identity = dict(row)
                self._insert_key(db, identity, key, now)
                db.execute(
                    """
                    UPDATE device_identities SET state='rotation_pending',
                        current_key_epoch=?, key_provider_id=?, key_handle_id=?,
                        public_key_sha256=?, attestation_sha256=?, updated_at=?
                    WHERE tenant_id=? AND device_id=?
                    """,
                    (
                        key.key_epoch,
                        key.provider_id,
                        key.handle_id,
                        key.public_key_sha256,
                        key.attestation_sha256,
                        now,
                        tenant_id,
                        device_id,
                    ),
                )
                db.execute("COMMIT")
                return old_handle
            except Exception:
                db.execute("ROLLBACK")
                raise

    def recover_identity(
        self,
        *,
        tenant_id: str,
        device_id: str,
        key: ProviderKeyRecord,
        now: float,
    ) -> list[str]:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT * FROM device_identities WHERE tenant_id=? AND device_id=?",
                    (tenant_id, device_id),
                ).fetchone()
                if row is None or row["state"] not in {
                    "revoked", "recovery_required", "rotation_pending"
                }:
                    raise ProvisioningError("device identity is not in a recoverable state")
                if key.key_epoch != int(row["current_key_epoch"]) + 1:
                    raise ProvisioningError("recovery key epoch must advance exactly once")
                handles = [
                    item["handle_id"]
                    for item in db.execute(
                        """
                        SELECT handle_id FROM device_identity_keys
                        WHERE tenant_id=? AND device_id=? AND state NOT IN ('revoked','destroyed')
                        """,
                        (tenant_id, device_id),
                    ).fetchall()
                ]
                db.execute(
                    """
                    UPDATE device_identity_keys SET state='revocation_pending'
                    WHERE tenant_id=? AND device_id=? AND state NOT IN ('revoked','destroyed')
                    """,
                    (tenant_id, device_id),
                )
                identity = dict(row)
                self._insert_key(db, identity, key, now)
                db.execute(
                    """
                    UPDATE device_identities SET state='rotation_pending',
                        current_key_epoch=?, key_provider_id=?, key_handle_id=?,
                        public_key_sha256=?, attestation_sha256=?, updated_at=?, revoked_at=NULL
                    WHERE tenant_id=? AND device_id=?
                    """,
                    (
                        key.key_epoch,
                        key.provider_id,
                        key.handle_id,
                        key.public_key_sha256,
                        key.attestation_sha256,
                        now,
                        tenant_id,
                        device_id,
                    ),
                )
                db.execute("COMMIT")
                return handles
            except Exception:
                db.execute("ROLLBACK")
                raise

    def finish_rotation(self, tenant_id: str, device_id: str, old_handle: str, success: bool) -> None:
        with closing(self.store._connect()) as db:
            if success:
                db.execute(
                    """
                    UPDATE device_identity_keys SET state='revoked', revoked_at=?
                    WHERE tenant_id=? AND device_id=? AND handle_id=?
                    """,
                    (float(self.store._clock()), tenant_id, device_id, old_handle),
                )
                db.execute(
                    """
                    UPDATE device_identities SET state='active', updated_at=?
                    WHERE tenant_id=? AND device_id=? AND state='rotation_pending'
                    """,
                    (float(self.store._clock()), tenant_id, device_id),
                )

    def list_pending_handles(self, tenant_id: str, device_id: str) -> list[tuple[str, str]]:
        with closing(self.store._connect()) as db:
            rows = db.execute(
                """
                SELECT provider_id, handle_id FROM device_identity_keys
                WHERE tenant_id=? AND device_id=? AND state='revocation_pending'
                """,
                (tenant_id, device_id),
            ).fetchall()
        return [(row["provider_id"], row["handle_id"]) for row in rows]

    def finish_pending_rotation(self, tenant_id: str, device_id: str, now: float) -> None:
        with closing(self.store._connect()) as db:
            pending = db.execute(
                """
                SELECT 1 FROM device_identity_keys
                WHERE tenant_id=? AND device_id=? AND state='revocation_pending'
                LIMIT 1
                """,
                (tenant_id, device_id),
            ).fetchone()
            if pending is None:
                db.execute(
                    """
                    UPDATE device_identities SET state='active', updated_at=?
                    WHERE tenant_id=? AND device_id=? AND state='rotation_pending'
                    """,
                    (now, tenant_id, device_id),
                )

    def set_key_state(
        self, tenant_id: str, device_id: str, handle_id: str, state: str, now: float
    ) -> None:
        if state not in {"revocation_pending", "revoked", "destroyed"}:
            raise ProvisioningError("invalid key history state")
        with closing(self.store._connect()) as db:
            db.execute(
                """
                UPDATE device_identity_keys SET state=?,
                    revoked_at=CASE WHEN ? IN ('revoked','destroyed') THEN ? ELSE revoked_at END,
                    destroyed_at=CASE WHEN ?='destroyed' THEN ? ELSE destroyed_at END
                WHERE tenant_id=? AND device_id=? AND handle_id=?
                """,
                (state, state, now, state, now, tenant_id, device_id, handle_id),
            )

    def mark_revoked(self, tenant_id: str, device_id: str, now: float) -> list[tuple[str, str]]:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    """
                    UPDATE device_identities SET state='revoked', revoked_at=?, updated_at=?
                    WHERE tenant_id=? AND device_id=?
                    """,
                    (now, now, tenant_id, device_id),
                )
                db.execute(
                    """
                    UPDATE device_identity_keys SET state='revocation_pending'
                    WHERE tenant_id=? AND device_id=? AND state NOT IN ('revoked','destroyed')
                    """,
                    (tenant_id, device_id),
                )
                rows = db.execute(
                    """
                    SELECT provider_id, handle_id FROM device_identity_keys
                    WHERE tenant_id=? AND device_id=? AND state='revocation_pending'
                    """,
                    (tenant_id, device_id),
                ).fetchall()
                db.execute("COMMIT")
                return [(row["provider_id"], row["handle_id"]) for row in rows]
            except Exception:
                db.execute("ROLLBACK")
                raise

    def mark_factory_reset(self, tenant_id: str, device_id: str, now: float) -> list[tuple[str, str]]:
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    """
                    UPDATE device_identities SET state='factory_reset', revoked_at=?, updated_at=?
                    WHERE tenant_id=? AND device_id=?
                    """,
                    (now, now, tenant_id, device_id),
                )
                db.execute(
                    """
                    UPDATE device_identity_keys SET state='revocation_pending'
                    WHERE tenant_id=? AND device_id=? AND state NOT IN ('revoked','destroyed')
                    """,
                    (tenant_id, device_id),
                )
                rows = db.execute(
                    """
                    SELECT provider_id, handle_id FROM device_identity_keys
                    WHERE tenant_id=? AND device_id=? AND state='revocation_pending'
                    """,
                    (tenant_id, device_id),
                ).fetchall()
                db.execute("COMMIT")
                return [(row["provider_id"], row["handle_id"]) for row in rows]
            except Exception:
                db.execute("ROLLBACK")
                raise

    def mark_recovery_required(self, tenant_id: str, device_id: str, now: float) -> None:
        with closing(self.store._connect()) as db:
            db.execute(
                """
                UPDATE device_identities SET state='recovery_required', updated_at=?
                WHERE tenant_id=? AND device_id=?
                """,
                (now, tenant_id, device_id),
            )

    def is_current_key(
        self, tenant_id: str, device_id: str, key_epoch: int, provider_id: str, handle_id: str
    ) -> bool:
        with closing(self.store._connect()) as db:
            row = db.execute(
                """
                SELECT 1 FROM device_identities
                WHERE tenant_id=? AND device_id=? AND state IN ('active','rotation_pending')
                    AND current_key_epoch=? AND key_provider_id=? AND key_handle_id=?
                """,
                (tenant_id, device_id, key_epoch, provider_id, handle_id),
            ).fetchone()
        return row is not None


class ProvisioningService:
    """Identity-admin-only provisioning service with fail-closed key lifecycle."""

    def __init__(
        self,
        store: Any,
        key_provider: DeviceKeyProvider,
        profile_registry: Any,
        *,
        challenge_ttl_seconds: int,
        audit_writer: AuditWriter | None = None,
        authorization: AuthorizationPolicy | None = None,
        clock=time.time,
    ) -> None:
        if type(challenge_ttl_seconds) is not int or challenge_ttl_seconds <= 0:
            raise ProvisioningError("challenge TTL must be explicitly positive")
        if not isinstance(key_provider.provider_id, str) or not IDENTITY_ID.fullmatch(key_provider.provider_id):
            raise ProvisioningError("key provider identifier is invalid")
        self.store = store
        self.repository = ProvisioningRepository(store)
        self.key_provider = key_provider
        self.profile_registry = profile_registry
        self.challenge_ttl_seconds = challenge_ttl_seconds
        self.audit = audit_writer or AuditWriter(store, clock=clock)
        self.authorization = authorization or AuthorizationPolicy()
        self.clock = clock

    def _authorize(self, principal: Any) -> None:
        self.authorization.authorize(
            principal,
            role="identity_admin",
            purpose="manage_identities",
        )

    def _audit(
        self, principal: Any, action: str, resource_id: str, outcome: str
    ) -> None:
        self.audit.record(
            principal,
            action=action,
            resource_type="device",
            resource_id=resource_id,
            purpose="manage_identities",
            outcome=outcome,
        )

    @staticmethod
    def _binding_from_row(row: dict[str, Any]) -> DeviceBinding:
        return DeviceBinding(
            tenant_id=row["tenant_id"],
            device_id=row["device_id"],
            device_instance_id=row["device_instance_id"],
            profile_id=row["profile_id"],
            profile_revision=row["profile_revision"],
            profile_revision_sha256=row["profile_revision_sha256"],
            assembly_id=row["assembly_id"],
        )

    def _validate_provider_record(self, record: ProviderKeyRecord, expected_epoch: int) -> None:
        if not isinstance(record, ProviderKeyRecord):
            raise ProvisioningError("key provider returned an unsupported record type")
        record.validate(self.key_provider.provider_id, expected_epoch)

    def _cleanup_provider_key(self, record: Any) -> None:
        if not isinstance(record, ProviderKeyRecord) or not isinstance(record.handle_id, str):
            return
        try:
            self.key_provider.revoke_key(record.handle_id)
        except Exception:
            pass
        try:
            self.key_provider.destroy_key(record.handle_id)
        except Exception:
            pass

    @staticmethod
    def _validate_device_id(device_id: str) -> None:
        if not isinstance(device_id, str) or not IDENTITY_ID.fullmatch(device_id):
            raise ProvisioningError("device identity identifier is invalid")

    def _verify_profile_binding(self, binding: DeviceBinding) -> None:
        try:
            revision = self.profile_registry.get(binding.profile_id, binding.profile_revision)
            registered = self.profile_registry.get_device_binding(binding.device_id)
        except Exception as exc:
            raise ProvisioningError("trusted profile registry verification failed") from exc
        if (
            revision.revision != binding.profile_revision
            or revision.sha256 != binding.profile_revision_sha256
            or revision.status not in {
                "CAPABILITY_COMPATIBLE",
                "DRIVER_IMPLEMENTED",
                "HOST_CONFORMANT",
                "TARGET_BUILD_VERIFIED",
                "SIMULATOR_VERIFIED",
            }
        ):
            raise ProvisioningError("device identity does not match a bindable immutable profile revision")
        devices = revision.profile.get("devices", [])
        if not isinstance(devices, list) or not any(
            isinstance(device, dict)
            and device.get("instance_id") == binding.device_instance_id
            for device in devices
        ):
            raise ProvisioningError("device instance is not present in the selected profile revision")
        if (
            registered is None
            or registered.state != "ACTIVE"
            or registered.device_id != binding.device_id
            or registered.profile_id != binding.profile_id
            or registered.revision != binding.profile_revision
            or registered.profile_sha256 != binding.profile_revision_sha256
        ):
            raise ProvisioningError("device identity requires an exact active profile-registry binding")

    def begin_enrollment(
        self, principal: Any, binding: DeviceBinding
    ) -> EnrollmentChallenge:
        self._authorize(principal)
        binding.validate()
        if binding.tenant_id != principal.tenant_id:
            raise PermissionError("access denied")
        self._verify_profile_binding(binding)
        if self.repository.get_identity_by_device_id(binding.device_id) or self.repository.get_identity_by_instance(
            binding.tenant_id, binding.device_instance_id
        ):
            raise ProvisioningError("device instance is already bound to an identity")
        now = float(self.clock())
        challenge_id = "challenge_" + secrets.token_urlsafe(12)
        nonce = secrets.token_urlsafe(32)
        expires_at = now + self.challenge_ttl_seconds
        self.repository.create_challenge(
            challenge_id=challenge_id,
            binding=binding,
            nonce_sha256=hashlib.sha256(nonce.encode("utf-8")).hexdigest(),
            expires_at=expires_at,
            actor_user_id=principal.user_id,
            now=now,
        )
        try:
            self._audit(principal, "device_enroll", binding.device_instance_id, "accepted")
        except Exception as exc:
            self.repository.delete_challenge(challenge_id)
            raise ProvisioningError("audit persistence failed; enrollment challenge discarded") from exc
        return EnrollmentChallenge(challenge_id, nonce, expires_at)

    def complete_enrollment(
        self,
        principal: Any,
        challenge_id: str,
        nonce: str,
        *,
        source_handle_id: str | None = None,
    ) -> dict[str, Any]:
        self._authorize(principal)
        if (
            not isinstance(challenge_id, str)
            or not IDENTITY_ID.fullmatch(challenge_id)
            or not isinstance(nonce, str)
            or len(nonce) < 32
        ):
            raise ProvisioningError("enrollment challenge response is malformed")
        challenge = self.repository.get_challenge(challenge_id)
        now = float(self.clock())
        nonce_hash = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
        if (
            challenge is None
            or challenge["tenant_id"] != principal.tenant_id
            or challenge["consumed_at"] is not None
            or challenge["expires_at"] <= now
            or not hmac.compare_digest(challenge["nonce_sha256"], nonce_hash)
        ):
            raise ProvisioningError("enrollment challenge is invalid, expired, or already consumed")
        binding = DeviceBinding(
            tenant_id=challenge["tenant_id"],
            device_id=challenge["device_id"],
            device_instance_id=challenge["device_instance_id"],
            profile_id=challenge["profile_id"],
            profile_revision=challenge["profile_revision"],
            profile_revision_sha256=challenge["profile_revision_sha256"],
            assembly_id=challenge["assembly_id"],
        )
        binding.validate()
        if binding.tenant_id != principal.tenant_id:
            raise PermissionError("access denied")
        self._verify_profile_binding(binding)
        if source_handle_id is None:
            key = self.key_provider.provision(
                binding,
                key_epoch=1,
                challenge_nonce=nonce.encode("utf-8"),
            )
        else:
            if not isinstance(source_handle_id, str) or not IDENTITY_ID.fullmatch(
                source_handle_id
            ):
                raise ProvisioningError("source key handle must be an opaque provider identifier")
            key = self.key_provider.import_key(
                binding,
                source_handle_id=source_handle_id,
                key_epoch=1,
                challenge_nonce=nonce.encode("utf-8"),
            )
        try:
            self._validate_provider_record(key, 1)
        except Exception:
            self._cleanup_provider_key(key)
            raise
        device_id = binding.device_id
        identity = {
            "tenant_id": binding.tenant_id,
            "device_id": device_id,
            "device_instance_id": binding.device_instance_id,
            "profile_id": binding.profile_id,
            "profile_revision": binding.profile_revision,
            "profile_revision_sha256": binding.profile_revision_sha256,
            "assembly_id": binding.assembly_id,
        }
        try:
            self.repository.consume_and_create(
                challenge_id=challenge_id,
                nonce_sha256=nonce_hash,
                now=now,
                identity=identity,
                key=key,
            )
        except Exception:
            self._cleanup_provider_key(key)
            raise
        try:
            self._audit(
                principal,
                "device_key_import" if source_handle_id is not None else "device_enroll",
                device_id,
                "success",
            )
        except Exception as exc:
            self.repository.mark_recovery_required(binding.tenant_id, device_id, now)
            try:
                self.key_provider.revoke_key(key.handle_id)
            finally:
                raise ProvisioningError(
                    "audit persistence failed; device identity disabled for recovery"
                ) from exc
        return self.repository.get_identity(binding.tenant_id, device_id) or {}

    def rotate_key(self, principal: Any, device_id: str) -> dict[str, Any]:
        self._authorize(principal)
        self._validate_device_id(device_id)
        identity = self.repository.get_identity(principal.tenant_id, device_id)
        if identity is None or identity["state"] != "active":
            raise ProvisioningError("only an active device identity can rotate")
        if identity["key_provider_id"] != self.key_provider.provider_id:
            raise ProvisioningError("provider migration requires an explicit cross-provider workflow")
        new_epoch = int(identity["current_key_epoch"]) + 1
        nonce = secrets.token_bytes(32)
        binding = self._binding_from_row(identity)
        new_key = self.key_provider.rotate(
            binding,
            current_handle_id=identity["key_handle_id"],
            key_epoch=new_epoch,
            challenge_nonce=nonce,
        )
        try:
            self._validate_provider_record(new_key, new_epoch)
        except Exception:
            self._cleanup_provider_key(new_key)
            raise
        try:
            old_handle = self.repository.rotate_identity(
                tenant_id=principal.tenant_id,
                device_id=device_id,
                key=new_key,
                now=float(self.clock()),
            )
        except Exception:
            self._cleanup_provider_key(new_key)
            raise
        revoked = True
        try:
            self.key_provider.revoke_key(old_handle)
        except Exception:
            revoked = False
        self.repository.finish_rotation(principal.tenant_id, device_id, old_handle, revoked)
        outcome = "success" if revoked else "accepted"
        try:
            self._audit(principal, "device_key_rotate", device_id, outcome)
        except Exception as exc:
            self.repository.mark_recovery_required(
                principal.tenant_id, device_id, float(self.clock())
            )
            try:
                self.key_provider.revoke_key(new_key.handle_id)
            finally:
                raise ProvisioningError(
                    "audit persistence failed; rotated identity disabled for recovery"
                ) from exc
        return self.repository.get_identity(principal.tenant_id, device_id) or {}

    def retry_pending_revocations(self, principal: Any, device_id: str) -> dict[str, Any]:
        self._authorize(principal)
        self._validate_device_id(device_id)
        identity = self.repository.get_identity(principal.tenant_id, device_id)
        if identity is None or identity["state"] not in {
            "rotation_pending", "revoked", "factory_reset"
        }:
            raise ProvisioningError("device identity has no pending key revocation")
        failures = 0
        for provider_id, handle_id in self.repository.list_pending_handles(
            principal.tenant_id, device_id
        ):
            if provider_id != self.key_provider.provider_id:
                failures += 1
                continue
            try:
                self.key_provider.revoke_key(handle_id)
                self.repository.set_key_state(
                    principal.tenant_id, device_id, handle_id, "revoked", float(self.clock())
                )
            except Exception:
                failures += 1
        self.repository.finish_pending_rotation(
            principal.tenant_id, device_id, float(self.clock())
        )
        self._audit(
            principal,
            "device_key_retry",
            device_id,
            "accepted" if failures else "success",
        )
        return self.repository.get_identity(principal.tenant_id, device_id) or {}

    def revoke_device(self, principal: Any, device_id: str) -> dict[str, Any]:
        self._authorize(principal)
        self._validate_device_id(device_id)
        if self.repository.get_identity(principal.tenant_id, device_id) is None:
            raise ProvisioningError("device identity does not exist")
        handles = self.repository.mark_revoked(
            principal.tenant_id, device_id, float(self.clock())
        )
        failures = 0
        for provider_id, handle_id in handles:
            if provider_id != self.key_provider.provider_id:
                failures += 1
                continue
            try:
                self.key_provider.revoke_key(handle_id)
                self.repository.set_key_state(
                    principal.tenant_id, device_id, handle_id, "revoked", float(self.clock())
                )
            except Exception:
                failures += 1
        self._audit(
            principal,
            "device_key_revoke",
            device_id,
            "accepted" if failures else "success",
        )
        return self.repository.get_identity(principal.tenant_id, device_id) or {}

    def recover_device(self, principal: Any, device_id: str) -> dict[str, Any]:
        self._authorize(principal)
        self._validate_device_id(device_id)
        identity = self.repository.get_identity(principal.tenant_id, device_id)
        if identity is None or identity["state"] not in {
            "revoked", "recovery_required", "rotation_pending"
        }:
            raise ProvisioningError("device identity is not in a recoverable state")
        if identity["key_provider_id"] != self.key_provider.provider_id:
            raise ProvisioningError("provider migration requires an explicit cross-provider workflow")
        new_epoch = int(identity["current_key_epoch"]) + 1
        binding = self._binding_from_row(identity)
        new_key = self.key_provider.recover(
            binding,
            key_epoch=new_epoch,
            challenge_nonce=secrets.token_bytes(32),
        )
        try:
            self._validate_provider_record(new_key, new_epoch)
        except Exception:
            self._cleanup_provider_key(new_key)
            raise
        try:
            old_handles = self.repository.recover_identity(
                tenant_id=principal.tenant_id,
                device_id=device_id,
                key=new_key,
                now=float(self.clock()),
            )
        except Exception:
            self._cleanup_provider_key(new_key)
            raise
        failures = 0
        for handle_id in old_handles:
            try:
                self.key_provider.revoke_key(handle_id)
                self.repository.set_key_state(
                    principal.tenant_id, device_id, handle_id, "revoked", float(self.clock())
                )
            except Exception:
                failures += 1
        if not failures:
            self.repository.finish_rotation(
                principal.tenant_id, device_id, identity["key_handle_id"], True
            )
        try:
            self._audit(
                principal,
                "device_recover",
                device_id,
                "accepted" if failures else "success",
            )
        except Exception as exc:
            self.repository.mark_recovery_required(
                principal.tenant_id, device_id, float(self.clock())
            )
            try:
                self.key_provider.revoke_key(new_key.handle_id)
            finally:
                raise ProvisioningError(
                    "audit persistence failed; recovered identity disabled"
                ) from exc
        return self.repository.get_identity(principal.tenant_id, device_id) or {}

    def factory_reset(self, principal: Any, device_id: str) -> dict[str, Any]:
        self._authorize(principal)
        self._validate_device_id(device_id)
        if self.repository.get_identity(principal.tenant_id, device_id) is None:
            raise ProvisioningError("device identity does not exist")
        handles = self.repository.mark_factory_reset(
            principal.tenant_id, device_id, float(self.clock())
        )
        failures = 0
        for provider_id, handle_id in handles:
            if provider_id != self.key_provider.provider_id:
                failures += 1
                continue
            try:
                self.key_provider.revoke_key(handle_id)
                self.key_provider.destroy_key(handle_id)
                self.repository.set_key_state(
                    principal.tenant_id, device_id, handle_id, "destroyed", float(self.clock())
                )
            except Exception:
                failures += 1
        self._audit(
            principal,
            "device_factory_reset",
            device_id,
            "accepted" if failures else "success",
        )
        return self.repository.get_identity(principal.tenant_id, device_id) or {}

    def get_identity(self, principal: Any, device_id: str) -> dict[str, Any] | None:
        self._authorize(principal)
        self._validate_device_id(device_id)
        return self.repository.get_identity(principal.tenant_id, device_id)

    def is_current_key(
        self,
        tenant_id: str,
        device_id: str,
        key_epoch: int,
        provider_id: str,
        handle_id: str,
    ) -> bool:
        try:
            self._validate_device_id(device_id)
        except ProvisioningError:
            return False
        return self.repository.is_current_key(
            tenant_id, device_id, key_epoch, provider_id, handle_id
        )
