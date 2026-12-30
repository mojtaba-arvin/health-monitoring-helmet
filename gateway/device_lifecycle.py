"""Versioned device lifecycle orchestration with fail-closed enrollment and retirement."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from gateway.device_registry import DeviceRegistry, DeviceRegistryError
from gateway.profile_registry import ProfileRegistry, ProfileRegistryError
from gateway.provisioning import DeviceBinding, ProvisioningService

LIFECYCLE_STATES = frozenset({"PROVISIONED", "ACTIVE", "SUSPENDED", "RETIRED"})
ENROLLMENT_METHODS = frozenset({"qr", "ble", "usb", "factory_token"})
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DEVICE_INSTANCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_PROFILE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_SAFE_METADATA_KEYS = frozenset(
    {
        "enrollment_method",
        "profile_id",
        "profile_revision",
        "key_epoch",
        "pending_key_count",
        "reason_code",
        "delivery_restricted",
        "wipe_complete",
    }
)


class DeviceLifecycleError(RuntimeError):
    """Base error for device lifecycle operations."""


class DeviceLifecycleValidationError(DeviceLifecycleError, ValueError):
    """A lifecycle request is malformed or outside the supported contract."""


class DeviceLifecycleConflictError(DeviceLifecycleError):
    """A lifecycle revision or enrollment request conflicts with stored state."""


class DeviceLifecycleNotFoundError(DeviceLifecycleError):
    """A tenant-scoped lifecycle record or enrollment challenge does not exist."""


class DeviceLifecycleStateError(DeviceLifecycleError):
    """A lifecycle transition is not permitted."""


class EnrollmentProofVerifier(Protocol):
    """Verify a channel-specific proof over a one-time provisioning challenge."""

    def verify(
        self,
        method: str,
        binding: DeviceBinding,
        challenge_id: str,
        nonce: str,
        proof: str,
    ) -> bool:
        """Return true only for a valid, channel-bound proof."""


class HMACEnrollmentProofVerifier:
    """HMAC verifier for QR, BLE, USB, and factory-token channel adapters."""

    def __init__(self, secrets_by_method: Mapping[str, bytes]) -> None:
        if (
            not isinstance(secrets_by_method, Mapping)
            or set(secrets_by_method) != ENROLLMENT_METHODS
        ):
            raise DeviceLifecycleValidationError(
                "one secret is required for every enrollment method"
            )
        normalized: dict[str, bytes] = {}
        for method, secret in secrets_by_method.items():
            if not isinstance(secret, bytes) or len(secret) < 32:
                raise DeviceLifecycleValidationError(
                    "enrollment channel secrets must be at least 32 bytes"
                )
            normalized[method] = bytes(secret)
        self._secrets = normalized

    @staticmethod
    def _message(
        method: str,
        binding: DeviceBinding,
        challenge_id: str,
        nonce: str,
    ) -> bytes:
        fields = (
            method,
            binding.tenant_id,
            binding.device_instance_id,
            binding.device_id,
            binding.profile_device_id,
            binding.profile_id,
            str(binding.profile_revision),
            binding.profile_revision_sha256,
            binding.assembly_id,
            challenge_id,
            nonce,
        )
        return "\x00".join(fields).encode("utf-8")

    def sign(
        self,
        method: str,
        binding: DeviceBinding,
        challenge_id: str,
        nonce: str,
    ) -> str:
        if method not in ENROLLMENT_METHODS:
            raise DeviceLifecycleValidationError("enrollment method is not supported")
        message = self._message(method, binding, challenge_id, nonce)
        return hmac.new(self._secrets[method], message, hashlib.sha256).hexdigest()

    def verify(
        self,
        method: str,
        binding: DeviceBinding,
        challenge_id: str,
        nonce: str,
        proof: str,
    ) -> bool:
        if (
            method not in ENROLLMENT_METHODS
            or not isinstance(proof, str)
            or _SHA256.fullmatch(proof) is None
        ):
            return False
        return hmac.compare_digest(self.sign(method, binding, challenge_id, nonce), proof)


@dataclass(frozen=True)
class LifecycleEnrollmentChallenge:
    """One-time enrollment challenge; nonce is returned once and never persisted here."""

    challenge_id: str
    nonce: str
    method: str
    expires_at: float


class DeviceLifecycleRepository:
    """SQLite lifecycle state and minimized transition audit repository."""

    def __init__(self, store: Any, *, clock=time.time) -> None:
        self.store = store
        self.clock = clock
        self._initialize()

    def _initialize(self) -> None:
        with closing(self.store._connect()) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS device_lifecycle (
                    tenant_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    lifecycle_state TEXT NOT NULL
                        CHECK (lifecycle_state IN ('PROVISIONED','ACTIVE','SUSPENDED','RETIRED')),
                    enrollment_method TEXT NOT NULL
                        CHECK (enrollment_method IN ('qr','ble','usb','factory_token')),
                    profile_id TEXT NOT NULL,
                    profile_revision INTEGER NOT NULL,
                    profile_sha256 TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    retired_at REAL,
                    last_outcome TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, device_instance_id)
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS device_lifecycle_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    method TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS device_lifecycle_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tenant_id TEXT NOT NULL,
                    device_instance_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    from_state TEXT,
                    to_state TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    occurred_at REAL NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def _record(row: Any) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "tenant_id": row["tenant_id"],
            "device_instance_id": row["device_instance_id"],
            "device_id": row["device_id"],
            "revision": row["revision"],
            "lifecycle_state": row["lifecycle_state"],
            "enrollment_method": row["enrollment_method"],
            "profile_ref": {
                "profile_id": row["profile_id"],
                "revision": row["profile_revision"],
                "sha256": row["profile_sha256"],
            },
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "retired_at": row["retired_at"],
            "last_outcome": row["last_outcome"],
        }

    @staticmethod
    def _metadata(value: Mapping[str, Any] | None) -> str:
        metadata = {} if value is None else dict(value)
        if set(metadata) - _SAFE_METADATA_KEYS:
            raise DeviceLifecycleValidationError(
                "lifecycle audit metadata contains unsupported fields"
            )
        if any(
            not isinstance(item, (str, int, float, bool)) and item is not None
            for item in metadata.values()
        ):
            raise DeviceLifecycleValidationError("lifecycle audit metadata must be scalar")
        if any(isinstance(item, float) and not math.isfinite(item) for item in metadata.values()):
            raise DeviceLifecycleValidationError("lifecycle audit numbers must be finite")
        return json.dumps(metadata, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def get(self, tenant_id: str, device_instance_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                """
                SELECT * FROM device_lifecycle
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant_id, device_instance_id),
            ).fetchone()
        return self._record(row) if row else None

    def list_key_states(self, tenant_id: str, device_id: str) -> list[dict[str, Any]]:
        """Read only non-secret key-state fields from the existing provisioning store."""
        if (
            not isinstance(tenant_id, str)
            or _IDENTIFIER.fullmatch(tenant_id) is None
            or not isinstance(device_id, str)
            or _IDENTIFIER.fullmatch(device_id) is None
        ):
            raise DeviceLifecycleValidationError(
                "tenant and device identity identifiers are invalid"
            )
        with closing(self.store._connect()) as db:
            rows = db.execute(
                """
                SELECT key_epoch, provider_id, state
                FROM device_identity_keys
                WHERE tenant_id=? AND device_id=?
                ORDER BY key_epoch ASC, provider_id ASC
                """,
                (tenant_id, device_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_challenge(
        self,
        *,
        challenge_id: str,
        tenant_id: str,
        device_instance_id: str,
        method: str,
        actor_id: str,
        expires_at: float,
    ) -> None:
        with closing(self.store._connect()) as db:
            db.execute(
                "DELETE FROM device_lifecycle_challenges WHERE expires_at<=?",
                (float(self.clock()),),
            )
            try:
                db.execute(
                    """
                    INSERT INTO device_lifecycle_challenges(
                        challenge_id, tenant_id, device_instance_id, method, actor_id, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (challenge_id, tenant_id, device_instance_id, method, actor_id, expires_at),
                )
            except sqlite3.IntegrityError as exc:
                raise DeviceLifecycleConflictError(
                    "lifecycle enrollment challenge already exists"
                ) from exc

    def get_challenge(self, challenge_id: str) -> dict[str, Any] | None:
        with closing(self.store._connect()) as db:
            row = db.execute(
                "SELECT * FROM device_lifecycle_challenges WHERE challenge_id=?",
                (challenge_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_challenge(self, challenge_id: str) -> None:
        with closing(self.store._connect()) as db:
            db.execute(
                "DELETE FROM device_lifecycle_challenges WHERE challenge_id=?",
                (challenge_id,),
            )

    def record_enrollment_attempt(
        self,
        *,
        tenant_id: str,
        device_instance_id: str,
        method: str,
        actor_id: str,
        reason_code: str,
    ) -> None:
        with closing(self.store._connect()) as db:
            self._insert_event(
                db,
                tenant_id=tenant_id,
                device_instance_id=device_instance_id,
                revision=1,
                action="enroll",
                from_state=None,
                to_state="PROVISIONED",
                actor_id=actor_id,
                outcome="denied",
                occurred_at=float(self.clock()),
                metadata={"enrollment_method": method, "reason_code": reason_code},
            )

    def create_record(
        self,
        *,
        tenant_id: str,
        device_instance_id: str,
        device_id: str,
        enrollment_method: str,
        profile_id: str,
        profile_revision: int,
        profile_sha256: str,
        actor_id: str,
    ) -> dict[str, Any]:
        now = float(self.clock())
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    """
                    INSERT INTO device_lifecycle(
                        tenant_id, device_instance_id, device_id, revision, lifecycle_state,
                        enrollment_method, profile_id, profile_revision, profile_sha256,
                        created_at, updated_at, retired_at, last_outcome
                    ) VALUES (?, ?, ?, 1, 'PROVISIONED', ?, ?, ?, ?, ?, ?, NULL, 'success')
                    """,
                    (
                        tenant_id,
                        device_instance_id,
                        device_id,
                        enrollment_method,
                        profile_id,
                        profile_revision,
                        profile_sha256,
                        now,
                        now,
                    ),
                )
                self._insert_event(
                    db,
                    tenant_id=tenant_id,
                    device_instance_id=device_instance_id,
                    revision=1,
                    action="enroll",
                    from_state=None,
                    to_state="PROVISIONED",
                    actor_id=actor_id,
                    outcome="success",
                    occurred_at=now,
                    metadata={
                        "enrollment_method": enrollment_method,
                        "profile_id": profile_id,
                        "profile_revision": profile_revision,
                    },
                )
                row = db.execute(
                    """
                    SELECT * FROM device_lifecycle
                    WHERE tenant_id=? AND device_instance_id=?
                    """,
                    (tenant_id, device_instance_id),
                ).fetchone()
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return self._record(row)

    @staticmethod
    def _validate_transition_request(
        to_state: str,
        action: str,
        metadata: Mapping[str, Any] | None,
    ) -> None:
        if to_state not in LIFECYCLE_STATES:
            raise DeviceLifecycleValidationError("target lifecycle state is not supported")
        if action not in {"activate", "suspend", "retire"}:
            raise DeviceLifecycleValidationError("lifecycle transition action is not supported")
        if to_state == "RETIRED" and (
            not isinstance(metadata, Mapping) or metadata.get("wipe_complete") is not True
        ):
            raise DeviceLifecycleStateError(
                "retirement requires verified completion of every key wipe"
            )

    def _transition_in_transaction(
        self,
        db: Any,
        tenant_id: str,
        device_instance_id: str,
        *,
        expected_revision: int,
        to_state: str,
        action: str,
        actor_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None,
    ) -> Any:
        allowed = {
            "PROVISIONED": {"ACTIVE", "SUSPENDED", "RETIRED"},
            "ACTIVE": {"SUSPENDED", "RETIRED"},
            "SUSPENDED": {"ACTIVE", "RETIRED"},
            "RETIRED": set(),
        }
        row = db.execute(
            """
            SELECT * FROM device_lifecycle
            WHERE tenant_id=? AND device_instance_id=?
            """,
            (tenant_id, device_instance_id),
        ).fetchone()
        if row is None:
            raise DeviceLifecycleNotFoundError("device lifecycle record not found")
        if row["revision"] != expected_revision:
            raise DeviceLifecycleConflictError(
                "lifecycle record changed since the caller's read"
            )
        current = row["lifecycle_state"]
        if to_state not in allowed[current]:
            raise DeviceLifecycleStateError(
                f"lifecycle transition {current} -> {to_state} is not permitted"
            )
        now = float(self.clock())
        revision = int(row["revision"]) + 1
        retired_at = now if to_state == "RETIRED" else None
        db.execute(
            """
            UPDATE device_lifecycle
            SET revision=?, lifecycle_state=?, updated_at=?, retired_at=?, last_outcome=?
            WHERE tenant_id=? AND device_instance_id=? AND revision=?
            """,
            (
                revision,
                to_state,
                now,
                retired_at,
                outcome,
                tenant_id,
                device_instance_id,
                expected_revision,
            ),
        )
        self._insert_event(
            db,
            tenant_id=tenant_id,
            device_instance_id=device_instance_id,
            revision=revision,
            action=action,
            from_state=current,
            to_state=to_state,
            actor_id=actor_id,
            outcome=outcome,
            occurred_at=now,
            metadata=metadata,
        )
        return db.execute(
            """
            SELECT * FROM device_lifecycle
            WHERE tenant_id=? AND device_instance_id=?
            """,
            (tenant_id, device_instance_id),
        ).fetchone()

    def transition(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        expected_revision: int,
        to_state: str,
        action: str,
        actor_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_transition_request(to_state, action, metadata)
        with closing(self.store._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                updated = self._transition_in_transaction(
                    db,
                    tenant_id,
                    device_instance_id,
                    expected_revision=expected_revision,
                    to_state=to_state,
                    action=action,
                    actor_id=actor_id,
                    outcome=outcome,
                    metadata=metadata,
                )
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return self._record(updated)

    def append_event(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        action: str,
        actor_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        record = self.get(tenant_id, device_instance_id)
        if record is None:
            raise DeviceLifecycleNotFoundError("device lifecycle record not found")
        now = float(self.clock())
        with closing(self.store._connect()) as db:
            self._insert_event(
                db,
                tenant_id=tenant_id,
                device_instance_id=device_instance_id,
                revision=record["revision"],
                action=action,
                from_state=record["lifecycle_state"],
                to_state=record["lifecycle_state"],
                actor_id=actor_id,
                outcome=outcome,
                occurred_at=now,
                metadata=metadata,
            )

    def _insert_event(
        self,
        db: Any,
        *,
        tenant_id: str,
        device_instance_id: str,
        revision: int,
        action: str,
        from_state: str | None,
        to_state: str,
        actor_id: str,
        outcome: str,
        occurred_at: float,
        metadata: Mapping[str, Any] | None,
    ) -> None:
        db.execute(
            """
            INSERT INTO device_lifecycle_events(
                tenant_id, device_instance_id, revision, action, from_state, to_state,
                actor_id, outcome, occurred_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                device_instance_id,
                revision,
                action,
                from_state,
                to_state,
                actor_id,
                outcome,
                occurred_at,
                self._metadata(metadata),
            ),
        )

    def list_events(
        self, tenant_id: str, device_instance_id: str, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise DeviceLifecycleValidationError("event limit must be between 1 and 1000")
        with closing(self.store._connect()) as db:
            rows = db.execute(
                """
                SELECT * FROM device_lifecycle_events
                WHERE tenant_id=? AND device_instance_id=?
                ORDER BY event_id DESC LIMIT ?
                """,
                (tenant_id, device_instance_id, limit),
            ).fetchall()
        return [
            {
                "event_id": row["event_id"],
                "tenant_id": row["tenant_id"],
                "device_instance_id": row["device_instance_id"],
                "revision": row["revision"],
                "action": row["action"],
                "from_state": row["from_state"],
                "to_state": row["to_state"],
                "actor_id": row["actor_id"],
                "outcome": row["outcome"],
                "occurred_at": row["occurred_at"],
                "metadata": json.loads(row["metadata_json"]),
            }
            for row in rows
        ]


class DeviceLifecycleService:
    """Compose inventory, identity provisioning, profile binding, and lifecycle state."""

    def __init__(
        self,
        store: Any,
        device_registry: DeviceRegistry,
        provisioning: ProvisioningService,
        profile_registry: ProfileRegistry,
        enrollment_verifier: EnrollmentProofVerifier,
        *,
        clock=time.time,
    ) -> None:
        self.repository = DeviceLifecycleRepository(store, clock=clock)
        self.device_registry = device_registry
        self.provisioning = provisioning
        self.profile_registry = profile_registry
        self.enrollment_verifier = enrollment_verifier
        self.clock = clock

    def _authorize_identity_admin(self, principal: Any) -> None:
        self.provisioning.authorization.authorize(
            principal, role="identity_admin", purpose="manage_identities"
        )

    @staticmethod
    def _actor_id(principal: Any) -> str:
        actor = getattr(principal, "user_id", None) or f"role:{principal.role}"
        if not isinstance(actor, str) or not actor:
            raise DeviceLifecycleValidationError("actor identifier is invalid")
        digest = hashlib.sha256(actor.encode("utf-8")).hexdigest()[:24]
        return f"actor-{digest}"

    def _inventory(self, tenant_id: str, device_instance_id: str) -> dict[str, Any]:
        records = self.device_registry.list_devices(
            tenant_id, device_ids={device_instance_id}, include_decommissioned=True
        )
        if not records:
            raise DeviceLifecycleNotFoundError("device inventory record not found")
        return records[0]

    @staticmethod
    def _binding_from_challenge(challenge: Mapping[str, Any]) -> DeviceBinding:
        return DeviceBinding(
            tenant_id=challenge["tenant_id"],
            device_id=challenge["device_id"],
            device_instance_id=challenge["device_instance_id"],
            profile_device_id=challenge["profile_device_id"],
            profile_id=challenge["profile_id"],
            profile_revision=challenge["profile_revision"],
            profile_revision_sha256=challenge["profile_revision_sha256"],
            assembly_id=challenge["assembly_id"],
        )

    def begin_enrollment(
        self,
        principal: Any,
        binding: DeviceBinding,
        *,
        method: str,
    ) -> LifecycleEnrollmentChallenge:
        self._authorize_identity_admin(principal)
        if method not in ENROLLMENT_METHODS:
            raise DeviceLifecycleValidationError("enrollment method is not supported")
        if not isinstance(binding, DeviceBinding):
            raise DeviceLifecycleValidationError("device binding is required")
        if binding.tenant_id != principal.tenant_id:
            raise PermissionError("access denied")
        inventory = self._inventory(binding.tenant_id, binding.device_instance_id)
        if inventory["lifecycle_state"] in {"DECOMMISSIONED", "QUARANTINED"}:
            raise DeviceLifecycleStateError(
                "quarantined or retired inventory cannot be re-enrolled"
            )
        if self.repository.get(binding.tenant_id, binding.device_instance_id):
            raise DeviceLifecycleConflictError("device lifecycle record already exists")
        challenge = self.provisioning.begin_enrollment(principal, binding)
        actor_id = self._actor_id(principal)
        try:
            self.repository.create_challenge(
                challenge_id=challenge.challenge_id,
                tenant_id=binding.tenant_id,
                device_instance_id=binding.device_instance_id,
                method=method,
                actor_id=actor_id,
                expires_at=challenge.expires_at,
            )
        except Exception:
            self.provisioning.repository.delete_challenge(challenge.challenge_id)
            raise
        return LifecycleEnrollmentChallenge(
            challenge.challenge_id, challenge.nonce, method, challenge.expires_at
        )

    def complete_enrollment(
        self,
        principal: Any,
        challenge_id: str,
        nonce: str,
        proof: str,
    ) -> dict[str, Any]:
        self._authorize_identity_admin(principal)
        if not all(isinstance(value, str) and value for value in (challenge_id, nonce, proof)):
            raise DeviceLifecycleValidationError("challenge, nonce, and proof are required")
        pending = self.repository.get_challenge(challenge_id)
        if (
            pending is None
            or pending["tenant_id"] != principal.tenant_id
            or pending["actor_id"] != self._actor_id(principal)
        ):
            raise DeviceLifecycleNotFoundError("lifecycle enrollment challenge not found")
        source = self.provisioning.repository.get_challenge(challenge_id)
        if source is None:
            self.repository.delete_challenge(challenge_id)
            raise DeviceLifecycleNotFoundError("provisioning enrollment challenge not found")
        binding = self._binding_from_challenge(source)
        inventory = self._inventory(binding.tenant_id, binding.device_instance_id)
        if inventory["lifecycle_state"] in {"DECOMMISSIONED", "QUARANTINED"}:
            self.provisioning.repository.delete_challenge(challenge_id)
            self.repository.delete_challenge(challenge_id)
            raise DeviceLifecycleStateError(
                "quarantined or retired inventory cannot complete enrollment"
            )
        if not self.enrollment_verifier.verify(
            pending["method"], binding, challenge_id, nonce, proof
        ):
            try:
                self.repository.record_enrollment_attempt(
                    tenant_id=pending["tenant_id"],
                    device_instance_id=pending["device_instance_id"],
                    method=pending["method"],
                    actor_id=pending["actor_id"],
                    reason_code="invalid_channel_proof",
                )
            finally:
                try:
                    self.provisioning.repository.delete_challenge(challenge_id)
                finally:
                    self.repository.delete_challenge(challenge_id)
            raise PermissionError("enrollment channel proof is invalid")
        try:
            identity = self.provisioning.complete_enrollment(principal, challenge_id, nonce)
        except Exception:
            self.provisioning.repository.delete_challenge(challenge_id)
            self.repository.delete_challenge(challenge_id)
            raise
        try:
            record = self.repository.create_record(
                tenant_id=binding.tenant_id,
                device_instance_id=binding.device_instance_id,
                device_id=identity["device_id"],
                enrollment_method=pending["method"],
                profile_id=binding.profile_id,
                profile_revision=binding.profile_revision,
                profile_sha256=binding.profile_revision_sha256,
                actor_id=self._actor_id(principal),
            )
        except Exception:
            try:
                self.provisioning.revoke_device(principal, identity["device_id"])
            finally:
                self.repository.delete_challenge(challenge_id)
            raise
        self.repository.delete_challenge(challenge_id)
        return record

    def _identity_is_current(
        self, principal: Any, record: dict[str, Any], identity: dict[str, Any] | None
    ) -> bool:
        return bool(
            identity
            and identity.get("state") in {"active", "rotation_pending"}
            and self.provisioning.is_current_key(
                principal.tenant_id,
                record["device_id"],
                identity["current_key_epoch"],
                identity["key_provider_id"],
                identity["key_handle_id"],
            )
        )

    def _identity_for_activation(
        self, principal: Any, record: dict[str, Any], state: str
    ) -> dict[str, Any] | None:
        identity = self.provisioning.get_identity(principal, record["device_id"])
        if state != "SUSPENDED":
            return identity
        key_states = self.repository.list_key_states(
            principal.tenant_id, record["device_id"]
        )
        current_states = [
            item["state"]
            for item in key_states
            if item["key_epoch"] == identity.get("current_key_epoch")
        ] if identity else []
        if (
            identity is None
            or identity.get("state") != "revoked"
            or not current_states
            or any(key_state != "revoked" for key_state in current_states)
            or any(
                item["state"] not in {"revoked", "destroyed"} for item in key_states
            )
        ):
            raise DeviceLifecycleStateError(
                "pending key revocation or wipe must be resolved before reactivation"
            )
        return self.provisioning.recover_device(principal, record["device_id"])

    def _commit_activation(
        self,
        principal: Any,
        record: dict[str, Any],
        inventory: dict[str, Any],
        identity: dict[str, Any],
        expected_revision: int,
    ) -> dict[str, Any]:
        device_instance_id = record["device_instance_id"]
        try:
            self.device_registry.mark_seen(
                principal.tenant_id,
                device_instance_id,
                expected_revision=inventory["revision"],
                actor_id=self._actor_id(principal),
            )
            return self.repository.transition(
                principal.tenant_id,
                device_instance_id,
                expected_revision=expected_revision,
                to_state="ACTIVE",
                action="activate",
                actor_id=self._actor_id(principal),
                outcome="success",
                metadata={"key_epoch": identity["current_key_epoch"]},
            )
        except Exception:
            latest = self.repository.get(principal.tenant_id, device_instance_id)
            if latest and latest["lifecycle_state"] in {"PROVISIONED", "SUSPENDED"}:
                try:
                    self.provisioning.revoke_device(principal, record["device_id"])
                except Exception as revoke_error:
                    raise DeviceLifecycleError(
                        "activation failed and delivery credentials could not be re-revoked"
                    ) from revoke_error
            raise

    def activate(
        self,
        principal: Any,
        device_instance_id: str,
        *,
        expected_revision: int,
    ) -> dict[str, Any]:
        self._authorize_identity_admin(principal)
        record = self.repository.get(principal.tenant_id, device_instance_id)
        if record is None:
            raise DeviceLifecycleNotFoundError("device lifecycle record not found")
        if record["revision"] != expected_revision:
            raise DeviceLifecycleConflictError(
                "lifecycle record changed since the caller's read"
            )
        state = record["lifecycle_state"]
        if state == "RETIRED":
            raise DeviceLifecycleStateError("retired devices cannot be reactivated")
        inventory = self._inventory(principal.tenant_id, device_instance_id)
        if inventory["lifecycle_state"] in {"DECOMMISSIONED", "QUARANTINED"}:
            raise DeviceLifecycleStateError(
                "quarantined or retired inventory cannot be activated"
            )
        if state == "ACTIVE":
            identity = self.provisioning.get_identity(principal, record["device_id"])
            if self._identity_is_current(principal, record, identity):
                return record
            if identity is not None and identity.get("state") in {"active", "rotation_pending"}:
                identity = self.provisioning.revoke_device(principal, record["device_id"])
                if identity.get("state") != "revoked":
                    raise DeviceLifecycleStateError("identity revocation did not complete")
            return self.repository.transition(
                principal.tenant_id,
                device_instance_id,
                expected_revision=expected_revision,
                to_state="SUSPENDED",
                action="suspend",
                actor_id=self._actor_id(principal),
                outcome="restricted",
                metadata={"delivery_restricted": True, "reason_code": "identity_not_current"},
            )
        identity = self._identity_for_activation(principal, record, state)
        if not self._identity_is_current(principal, record, identity):
            raise DeviceLifecycleStateError("active identity and current key are required")
        return self._commit_activation(
            principal, record, inventory, identity, expected_revision
        )

    def suspend(
        self,
        principal: Any,
        device_instance_id: str,
        *,
        expected_revision: int,
    ) -> dict[str, Any]:
        self._authorize_identity_admin(principal)
        record = self.repository.get(principal.tenant_id, device_instance_id)
        if record is None:
            raise DeviceLifecycleNotFoundError("device lifecycle record not found")
        if record["revision"] != expected_revision:
            raise DeviceLifecycleConflictError("lifecycle record changed since the caller's read")
        if record["lifecycle_state"] == "RETIRED":
            raise DeviceLifecycleStateError("retired devices cannot be suspended")
        if record["lifecycle_state"] == "SUSPENDED":
            identity = self.provisioning.get_identity(principal, record["device_id"])
            if identity is not None and identity.get("state") not in {"revoked", "factory_reset"}:
                identity = self.provisioning.revoke_device(principal, record["device_id"])
                if identity.get("state") != "revoked":
                    raise DeviceLifecycleStateError("identity revocation did not complete")
            return record
        identity = self.provisioning.revoke_device(principal, record["device_id"])
        if identity.get("state") != "revoked":
            raise DeviceLifecycleStateError("identity revocation did not complete")
        try:
            return self.repository.transition(
                principal.tenant_id,
                device_instance_id,
                expected_revision=expected_revision,
                to_state="SUSPENDED",
                action="suspend",
                actor_id=self._actor_id(principal),
                outcome="restricted",
                metadata={"delivery_restricted": True, "reason_code": "identity_revoked"},
            )
        except DeviceLifecycleConflictError:
            latest = self.repository.get(principal.tenant_id, device_instance_id)
            if latest is None:
                raise
            if latest["lifecycle_state"] in {"SUSPENDED", "RETIRED"}:
                return latest
            return self.repository.transition(
                principal.tenant_id,
                device_instance_id,
                expected_revision=latest["revision"],
                to_state="SUSPENDED",
                action="suspend",
                actor_id=self._actor_id(principal),
                outcome="restricted",
                metadata={"delivery_restricted": True, "reason_code": "identity_revoked"},
            )

    def retire(
        self,
        principal: Any,
        device_instance_id: str,
        *,
        expected_revision: int,
    ) -> dict[str, Any]:
        self._authorize_identity_admin(principal)
        record = self.repository.get(principal.tenant_id, device_instance_id)
        if record is None:
            raise DeviceLifecycleNotFoundError("device lifecycle record not found")
        if record["revision"] != expected_revision:
            raise DeviceLifecycleConflictError("lifecycle record changed since the caller's read")
        if record["lifecycle_state"] == "RETIRED":
            return {
                "retired": True,
                "state": "RETIRED",
                "wipe_complete": True,
                "record": record,
                "pending_key_epochs": [],
            }
        try:
            self.provisioning.factory_reset(principal, record["device_id"])
        except PermissionError:
            raise
        except Exception:
            identity = self.provisioning.get_identity(principal, record["device_id"])
            if identity is not None and identity.get("state") == "active":
                identity = self.provisioning.revoke_device(principal, record["device_id"])
            if identity is None or identity.get("state") not in {"revoked", "factory_reset"}:
                raise DeviceLifecycleStateError(
                    "retirement cannot proceed until delivery credentials are restricted"
                )
            return self._retirement_pending(principal, record)
        key_states = self.repository.list_key_states(
            principal.tenant_id, record["device_id"]
        )
        if not key_states or any(item["state"] != "destroyed" for item in key_states):
            return self._retirement_pending(principal, record)
        inventory = self._inventory(principal.tenant_id, device_instance_id)
        if inventory["lifecycle_state"] != "DECOMMISSIONED":
            self.device_registry.decommission_device(
                principal.tenant_id,
                device_instance_id,
                expected_revision=inventory["revision"],
                actor_id=self._actor_id(principal),
            )
        try:
            retired = self.repository.transition(
                principal.tenant_id,
                device_instance_id,
                expected_revision=expected_revision,
                to_state="RETIRED",
                action="retire",
                actor_id=self._actor_id(principal),
                outcome="success",
                metadata={"wipe_complete": True},
            )
        except DeviceLifecycleConflictError:
            latest = self.repository.get(principal.tenant_id, device_instance_id)
            if latest is None:
                raise
            if latest["lifecycle_state"] == "RETIRED":
                retired = latest
            else:
                retired = self.repository.transition(
                    principal.tenant_id,
                    device_instance_id,
                    expected_revision=latest["revision"],
                    to_state="RETIRED",
                    action="retire",
                    actor_id=self._actor_id(principal),
                    outcome="success",
                    metadata={"wipe_complete": True},
                )
        return {
            "retired": True,
            "state": "RETIRED",
            "wipe_complete": True,
            "record": retired,
            "pending_key_epochs": [],
        }

    def _retirement_pending(
        self, principal: Any, record: dict[str, Any]
    ) -> dict[str, Any]:
        key_states = self.repository.list_key_states(
            principal.tenant_id, record["device_id"]
        )
        pending_handles = [item for item in key_states if item["state"] != "destroyed"]
        pending = sorted({item["key_epoch"] for item in pending_handles})
        if record["lifecycle_state"] == "RETIRED":
            return {
                "retired": True,
                "state": "RETIRED",
                "wipe_complete": True,
                "record": record,
                "pending_key_epochs": [],
            }
        if record["lifecycle_state"] != "SUSPENDED":
            try:
                record = self.repository.transition(
                    principal.tenant_id,
                    record["device_instance_id"],
                    expected_revision=record["revision"],
                    to_state="SUSPENDED",
                    action="retire",
                    actor_id=self._actor_id(principal),
                    outcome="wipe_pending",
                    metadata={
                        "pending_key_count": len(pending_handles),
                        "reason_code": "key_wipe_incomplete",
                    },
                )
            except DeviceLifecycleConflictError:
                latest = self.repository.get(
                    principal.tenant_id, record["device_instance_id"]
                )
                if latest is None:
                    raise
                if latest["lifecycle_state"] == "RETIRED":
                    return {
                        "retired": True,
                        "state": "RETIRED",
                        "wipe_complete": True,
                        "record": latest,
                        "pending_key_epochs": [],
                    }
                if latest["lifecycle_state"] == "SUSPENDED":
                    record = latest
                else:
                    record = self.repository.transition(
                        principal.tenant_id,
                        record["device_instance_id"],
                        expected_revision=latest["revision"],
                        to_state="SUSPENDED",
                        action="retire",
                        actor_id=self._actor_id(principal),
                        outcome="wipe_pending",
                        metadata={
                            "pending_key_count": len(pending_handles),
                            "reason_code": "key_wipe_incomplete",
                        },
                    )
        else:
            self.repository.append_event(
                principal.tenant_id,
                record["device_instance_id"],
                action="retire",
                actor_id=self._actor_id(principal),
                outcome="wipe_pending",
                metadata={
                    "pending_key_count": len(pending_handles),
                    "reason_code": "key_wipe_incomplete",
                },
            )
        return {
            "retired": False,
            "state": "SUSPENDED",
            "wipe_complete": False,
            "record": record,
            "pending_key_epochs": pending,
        }

    def bulk_update_profile(
        self,
        principal: Any,
        device_instance_ids: list[str],
        *,
        profile_id: str,
        profile_revision: int,
        profile_sha256: str,
    ) -> dict[str, Any]:
        self.provisioning.authorization.authorize(
            principal,
            role="operator",
            purpose="manage_device_profile_binding",
            profile_id=profile_id,
        )
        if (
            not isinstance(device_instance_ids, list)
            or not 1 <= len(device_instance_ids) <= 100
            or any(
                not isinstance(item, str) or _DEVICE_INSTANCE.fullmatch(item) is None
                for item in device_instance_ids
            )
            or len(device_instance_ids) != len(set(device_instance_ids))
        ):
            raise DeviceLifecycleValidationError(
                "bulk update requires 1 to 100 unique device instances"
            )
        if (
            not isinstance(profile_id, str)
            or _PROFILE_ID.fullmatch(profile_id) is None
            or type(profile_revision) is not int
            or profile_revision < 1
            or not isinstance(profile_sha256, str)
            or _SHA256.fullmatch(profile_sha256) is None
        ):
            raise DeviceLifecycleValidationError("immutable profile reference is malformed")
        results = [
            self._bind_one(
                principal,
                device_instance_id,
                profile_id=profile_id,
                profile_revision=profile_revision,
                profile_sha256=profile_sha256,
            )
            for device_instance_id in device_instance_ids
        ]
        accepted = sum(item["status"] == "accepted" for item in results)
        return {
            "requested": len(results),
            "accepted": accepted,
            "rejected": len(results) - accepted,
            "results": results,
        }

    def _bind_one(
        self,
        principal: Any,
        device_instance_id: str,
        *,
        profile_id: str,
        profile_revision: int,
        profile_sha256: str,
    ) -> dict[str, Any]:
        if device_instance_id not in principal.device_ids:
            return self._bulk_reject(
                principal, device_instance_id, "device_scope_denied", record_event=False
            )
        self.provisioning.authorization.authorize(
            principal,
            role="operator",
            purpose="manage_device_profile_binding",
            device_id=device_instance_id,
            profile_id=profile_id,
        )
        record = self.repository.get(principal.tenant_id, device_instance_id)
        if record is None or record["lifecycle_state"] != "ACTIVE":
            return self._bulk_reject(principal, device_instance_id, "device_not_active")
        try:
            inventory = self._inventory(principal.tenant_id, device_instance_id)
            if inventory["lifecycle_state"] in {"QUARANTINED", "DECOMMISSIONED"}:
                return self._bulk_reject(principal, device_instance_id, "inventory_not_updateable")
            bound = self.device_registry.bind_profile(
                principal.tenant_id,
                device_instance_id,
                self.profile_registry,
                profile_id=profile_id,
                profile_revision=profile_revision,
                profile_sha256=profile_sha256,
                expected_revision=inventory["revision"],
                actor_id=self._actor_id(principal),
            )
        except (DeviceLifecycleNotFoundError, DeviceRegistryError, ProfileRegistryError):
            return self._bulk_reject(principal, device_instance_id, "profile_incompatible_or_stale")
        self.repository.append_event(
            principal.tenant_id,
            device_instance_id,
            action="bulk_profile_update",
            actor_id=self._actor_id(principal),
            outcome="success",
            metadata={"profile_id": profile_id, "profile_revision": profile_revision},
        )
        return {
            "device_instance_id": device_instance_id,
            "status": "accepted",
            "reason_code": "profile_bound",
            "inventory_revision": bound["revision"],
        }

    def _bulk_reject(
        self,
        principal: Any,
        device_instance_id: str,
        reason_code: str,
        *,
        record_event: bool = True,
    ) -> dict[str, Any]:
        if record_event and self.repository.get(principal.tenant_id, device_instance_id):
            self.repository.append_event(
                principal.tenant_id,
                device_instance_id,
                action="bulk_profile_update",
                actor_id=self._actor_id(principal),
                outcome="denied",
                metadata={"reason_code": reason_code},
            )
        return {
            "device_instance_id": device_instance_id,
            "status": "rejected",
            "reason_code": reason_code,
        }

    def fleet_projection(self, principal: Any) -> list[dict[str, Any]]:
        self.provisioning.authorization.authorize(
            principal, role="operator", purpose="view_device_inventory"
        )
        inventory = self.device_registry.list_devices(
            principal.tenant_id,
            device_ids=set(principal.device_ids),
            include_decommissioned=True,
        )
        projection = []
        for device in inventory:
            lifecycle = self.repository.get(
                principal.tenant_id, device["device_instance_id"]
            )
            if device["lifecycle_state"] == "QUARANTINED":
                state = "SUSPENDED"
            elif device["lifecycle_state"] == "DECOMMISSIONED":
                state = "RETIRED"
            else:
                state = (
                    lifecycle["lifecycle_state"]
                    if lifecycle is not None
                    else self._map_inventory_state(device["lifecycle_state"])
                )
            projection.append(
                {
                    "device_instance_id": device["device_instance_id"],
                    "lifecycle_state": state,
                    "lifecycle_revision": (
                        lifecycle["revision"] if lifecycle is not None else device["revision"]
                    ),
                    "enrollment_method": (
                        lifecycle["enrollment_method"] if lifecycle is not None else None
                    ),
                    "profile_ref": device["profile_ref"],
                    "validation_state": device["validation_state"],
                    "last_seen_at": device["last_seen_at"],
                    "board": device["board"],
                    "components": device["components"],
                    "groups": device["groups"],
                }
            )
        return projection

    def list_events(
        self, principal: Any, device_instance_id: str, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        self.provisioning.authorization.authorize(
            principal,
            role="operator",
            purpose="view_device_inventory",
            device_id=device_instance_id,
        )
        return self.repository.list_events(
            principal.tenant_id, device_instance_id, limit=limit
        )

    @staticmethod
    def _map_inventory_state(state: str) -> str:
        return {
            "ENROLLED": "PROVISIONED",
            "ACTIVE": "ACTIVE",
            "STALE": "ACTIVE",
            "QUARANTINED": "SUSPENDED",
            "DECOMMISSIONED": "RETIRED",
        }.get(state, "SUSPENDED")
