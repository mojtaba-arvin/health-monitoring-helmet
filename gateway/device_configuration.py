"""Hash-bound, tenant-scoped device configuration rollout and rollback.

Only non-clinical operator settings are accepted. Medical thresholds, algorithm
selection, sampling calibration, and safety policy are deliberately excluded.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Mapping

from gateway.device_registry import BINDABLE_PROFILE_STATUSES, DeviceRegistry
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA = re.compile(r"^[a-f0-9]{64}$")
_STATES = {
    "DRAFT", "VALIDATED", "STAGED", "APPLYING", "APPLIED",
    "PARTIALLY_APPLIED", "FAILED", "ROLLING_BACK", "ROLLED_BACK", "EXPIRED",
}
_TARGET_STATES = {
    "PENDING", "ACKNOWLEDGED", "FAILED", "ROLLBACK_PENDING",
    "ROLLED_BACK", "ROLLBACK_FAILED", "ROLLBACK_UNAVAILABLE",
}


class ConfigurationError(RuntimeError):
    """Base error for configuration rollout operations."""


class ConfigurationValidationError(ConfigurationError, ValueError):
    """A configuration or rollout target violates the schema."""


class ConfigurationConflictError(ConfigurationError):
    """An idempotency, concurrency, or state transition conflicts."""


class ConfigurationNotFoundError(ConfigurationError):
    """A tenant-scoped rollout or target does not exist."""


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ConfigurationValidationError("configuration must be finite JSON") from exc


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def validate_settings(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the deliberately narrow, non-clinical configuration surface."""
    if not isinstance(value, Mapping) or set(value) != {
        "telemetry_enabled", "telemetry_batch_size", "display_locale", "status_refresh_seconds"
    }:
        raise ConfigurationValidationError("settings must contain only the four supported non-clinical fields")
    if type(value["telemetry_enabled"]) is not bool:
        raise ConfigurationValidationError("telemetry_enabled must be boolean")
    if type(value["telemetry_batch_size"]) is not int or not 1 <= value["telemetry_batch_size"] <= 100:
        raise ConfigurationValidationError("telemetry_batch_size must be an integer from 1 through 100")
    if not isinstance(value["display_locale"], str) or value["display_locale"] not in {"en", "fa"}:
        raise ConfigurationValidationError("display_locale must be en or fa")
    if type(value["status_refresh_seconds"]) is not int or not 1 <= value["status_refresh_seconds"] <= 300:
        raise ConfigurationValidationError("status_refresh_seconds must be an integer from 1 through 300")
    return {
        "telemetry_enabled": value["telemetry_enabled"],
        "telemetry_batch_size": value["telemetry_batch_size"],
        "display_locale": value["display_locale"],
        "status_refresh_seconds": value["status_refresh_seconds"],
    }


class DeviceConfigurationManager:
    """Persist staged configuration and exact per-device acknowledgement state."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        service: GatewayService,
        devices: DeviceRegistry,
        profiles: ProfileRegistry,
        path: str | Path,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.service = service
        self.devices = devices
        self.profiles = profiles
        self.path = str(path)
        self.clock = clock
        database = Path(self.path)
        parent = database.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if (
            parent.is_symlink() or not parent.is_dir()
            or stat.S_IMODE(parent.stat().st_mode) & 0o077
            or database.is_symlink()
            or (database.exists() and not database.is_file())
        ):
            raise ConfigurationError("configuration database requires a private real directory and regular file")
        self._initialize()
        os.chmod(self.path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            if db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() != "wal":
                raise ConfigurationError("configuration store requires SQLite WAL")
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if version == 0:
                if tables:
                    raise ConfigurationError("unversioned non-empty configuration store requires reconciliation")
                db.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE rollouts (
                        tenant_id TEXT NOT NULL,
                        rollout_id TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL,
                        request_sha256 TEXT NOT NULL,
                        settings_json TEXT NOT NULL,
                        settings_sha256 TEXT NOT NULL,
                        state TEXT NOT NULL CHECK(state IN
                            ('DRAFT','VALIDATED','STAGED','APPLYING','APPLIED',
                             'PARTIALLY_APPLIED','FAILED','ROLLING_BACK','ROLLED_BACK','EXPIRED')),
                        created_by TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        revision INTEGER NOT NULL CHECK(revision >= 1),
                        PRIMARY KEY(tenant_id, rollout_id),
                        UNIQUE(tenant_id, idempotency_key)
                    );
                    CREATE TABLE rollout_targets (
                        tenant_id TEXT NOT NULL,
                        rollout_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        expected_device_revision INTEGER NOT NULL,
                        binding_json TEXT,
                        binding_sha256 TEXT,
                        state TEXT NOT NULL CHECK(state IN
                            ('PENDING','ACKNOWLEDGED','FAILED','ROLLBACK_PENDING',
                             'ROLLED_BACK','ROLLBACK_FAILED','ROLLBACK_UNAVAILABLE')),
                        applied_at REAL,
                        error_code TEXT,
                        previous_settings_json TEXT,
                        previous_settings_sha256 TEXT,
                        PRIMARY KEY(tenant_id, rollout_id, device_id),
                        FOREIGN KEY(tenant_id, rollout_id) REFERENCES rollouts(tenant_id, rollout_id)
                            ON DELETE CASCADE
                    );
                    CREATE TABLE current_device_configurations (
                        tenant_id TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        settings_json TEXT NOT NULL,
                        settings_sha256 TEXT NOT NULL,
                        binding_json TEXT NOT NULL,
                        updated_at REAL NOT NULL,
                        rollout_id TEXT NOT NULL,
                        PRIMARY KEY(tenant_id, device_id)
                    );
                    CREATE INDEX rollout_targets_state
                        ON rollout_targets(tenant_id, rollout_id, state);
                    PRAGMA user_version=1;
                    COMMIT;
                """)
            elif version != self.SCHEMA_VERSION:
                raise ConfigurationError(f"unsupported configuration store schema version: {version}")

    def _authorize(self, token: str, tenant_id: str, device_id: str):
        principal = self.service.authenticate(
            token, role="operator", purpose="manage_device_inventory", device_id=device_id
        )
        if principal.tenant_id != tenant_id:
            raise PermissionError("access denied")
        return principal

    def _binding(self, tenant_id: str, device_id: str, expected_revision: int) -> dict[str, Any]:
        device = self.devices.get_device(tenant_id, device_id)
        if device.get("revision") != expected_revision:
            raise ConfigurationConflictError("device inventory revision changed")
        if device.get("lifecycle_state") not in {"ENROLLED", "ACTIVE"}:
            raise ConfigurationConflictError("only enrolled or active devices can receive configuration")
        if device.get("profile_binding_state") != "ASSIGNED" or not isinstance(device.get("profile_ref"), dict):
            raise ConfigurationConflictError("device requires an assigned immutable hardware profile")
        ref = device["profile_ref"]
        profile = self.profiles.get(
            ref.get("profile_id"), ref.get("revision"), tenant_id=tenant_id,
        )
        if (
            profile.sha256 != ref.get("sha256")
            or profile.status not in BINDABLE_PROFILE_STATUSES
        ):
            raise ConfigurationConflictError("device profile binding is not compatible or has changed")
        return {
            "device_instance_id": device_id,
            "device_revision": expected_revision,
            "profile_id": ref["profile_id"],
            "profile_revision": ref["revision"],
            "profile_sha256": ref["sha256"],
            "firmware_version": device.get("firmware_version"),
            "driver_versions": device.get("driver_versions", {}),
            "calibration_refs": [
                {
                    "device_id": item.get("device_id"),
                    "references": item.get("calibration", {}).get("references", []),
                }
                for item in profile.profile.get("devices", [])
                if isinstance(item, dict)
            ],
        }

    def create_draft(
        self,
        token: str,
        *,
        tenant_id: str,
        rollout_id: str,
        device_ids: list[str],
        expected_revisions: Mapping[str, int],
        settings: Mapping[str, Any],
        idempotency_key: str,
        expires_at: float,
    ) -> dict[str, Any]:
        if any(not isinstance(value, str) or not _ID.fullmatch(value) for value in (tenant_id, rollout_id, idempotency_key)):
            raise ConfigurationValidationError("tenant, rollout, and idempotency identifiers must be bounded")
        if not isinstance(device_ids, list) or not device_ids or len(device_ids) > 100:
            raise ConfigurationValidationError("rollout requires between 1 and 100 device targets")
        if any(not isinstance(x, str) or not _ID.fullmatch(x) for x in device_ids) or len(set(device_ids)) != len(device_ids):
            raise ConfigurationValidationError("device targets must be unique opaque identifiers")
        if not isinstance(expected_revisions, Mapping) or set(expected_revisions) != set(device_ids):
            raise ConfigurationValidationError("expected_revisions must exactly cover the device targets")
        if any(type(v) is not int or v < 1 for v in expected_revisions.values()):
            raise ConfigurationValidationError("expected device revisions must be positive integers")
        if type(expires_at) not in (int, float) or not math.isfinite(expires_at) or expires_at <= self.clock():
            raise ConfigurationValidationError("rollout expiry must be a future finite timestamp")
        settings_json = _canonical(dict(settings))
        request = {
            "device_ids": sorted(device_ids),
            "expected_revisions": {key: expected_revisions[key] for key in sorted(expected_revisions)},
            "settings": json.loads(settings_json),
            "expires_at": float(expires_at),
        }
        request_sha = _sha(_canonical(request))
        principal = self._authorize(token, tenant_id, device_ids[0])
        for device_id in device_ids[1:]:
            self._authorize(token, tenant_id, device_id)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                existing = db.execute(
                    "SELECT * FROM rollouts WHERE tenant_id=? AND idempotency_key=?",
                    (tenant_id, idempotency_key),
                ).fetchone()
                duplicate_id = db.execute(
                    "SELECT 1 FROM rollouts WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchone()
                if existing is None and duplicate_id is not None:
                    raise ConfigurationConflictError("rollout_id already exists in this tenant")
                if existing is not None:
                    if existing["request_sha256"] != request_sha:
                        raise ConfigurationConflictError("idempotency key was already used for a different rollout")
                    db.commit()
                    return self.get_rollout(tenant_id, existing["rollout_id"])
                now = float(self.clock())
                db.execute("""
                    INSERT INTO rollouts(
                        tenant_id, rollout_id, idempotency_key, request_sha256,
                        settings_json, settings_sha256, state, created_by,
                        created_at, expires_at, revision
                    ) VALUES (?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, 1)
                """, (
                    tenant_id, rollout_id, idempotency_key, request_sha,
                    settings_json, _sha(settings_json), principal.user_id or "local-operator",
                    now, float(expires_at),
                ))
                for device_id in sorted(device_ids):
                    db.execute("""
                        INSERT INTO rollout_targets(
                            tenant_id, rollout_id, device_id, expected_device_revision, state
                        ) VALUES (?, ?, ?, ?, 'PENDING')
                    """, (tenant_id, rollout_id, device_id, expected_revisions[device_id]))
                db.commit()
            except Exception:
                db.rollback()
                raise
        self.service.audit_writer.record(
            principal, action="device_update", resource_type="device",
            resource_id=rollout_id, purpose="manage_device_inventory", outcome="accepted",
        )
        return self.get_rollout(tenant_id, rollout_id)

    def validate(self, token: str, tenant_id: str, rollout_id: str) -> dict[str, Any]:
        rollout = self.get_rollout(tenant_id, rollout_id)
        if rollout["state"] not in {"DRAFT", "VALIDATED"}:
            raise ConfigurationConflictError("only draft rollouts can be validated")
        if rollout["expires_at"] <= self.clock():
            self._set_state(tenant_id, rollout_id, "EXPIRED")
            raise ConfigurationConflictError("rollout expired before validation")
        settings = validate_settings(rollout["settings"])
        bindings = {}
        for target in rollout["targets"]:
            principal = self._authorize(token, tenant_id, target["device_id"])
            binding = self._binding(tenant_id, target["device_id"], target["expected_device_revision"])
            bindings[target["device_id"]] = binding
            self.service.audit_writer.record(
                principal, action="device_update", resource_type="device",
                resource_id=target["device_id"], purpose="manage_device_inventory", outcome="accepted",
            )
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                for device_id, binding in bindings.items():
                    db.execute("""
                        UPDATE rollout_targets SET binding_json=?, binding_sha256=?
                        WHERE tenant_id=? AND rollout_id=? AND device_id=? AND state='PENDING'
                    """, (_canonical(binding), _sha(_canonical(binding)), tenant_id, rollout_id, device_id))
                cursor = db.execute("""
                    UPDATE rollouts SET settings_json=?, settings_sha256=?, state='VALIDATED', revision=revision+1
                    WHERE tenant_id=? AND rollout_id=? AND state IN ('DRAFT','VALIDATED')
                """, (_canonical(settings), _sha(_canonical(settings)), tenant_id, rollout_id))
                if cursor.rowcount != 1:
                    raise ConfigurationConflictError("rollout state changed during validation")
                db.commit()
            except Exception:
                db.rollback()
                raise
        return self.get_rollout(tenant_id, rollout_id)

    def stage(self, token: str, tenant_id: str, rollout_id: str) -> dict[str, Any]:
        rollout = self.get_rollout(tenant_id, rollout_id)
        if rollout["state"] != "VALIDATED" or rollout["expires_at"] <= self.clock():
            raise ConfigurationConflictError("only unexpired validated rollouts can be staged")
        for target in rollout["targets"]:
            self._authorize(token, tenant_id, target["device_id"])
            binding = self._binding(tenant_id, target["device_id"], target["expected_device_revision"])
            if _sha(_canonical(binding)) != target["binding_sha256"]:
                raise ConfigurationConflictError("device/profile/firmware binding changed after validation")
        with closing(self._connect()) as db:
            cursor = db.execute("""
                UPDATE rollouts SET state='STAGED', revision=revision+1
                WHERE tenant_id=? AND rollout_id=? AND state='VALIDATED' AND expires_at>?
            """, (tenant_id, rollout_id, float(self.clock())))
            if cursor.rowcount != 1:
                raise ConfigurationConflictError("rollout state changed or expired before staging")
        return self.get_rollout(tenant_id, rollout_id)

    def apply(self, token: str, tenant_id: str, rollout_id: str) -> list[dict[str, Any]]:
        rollout = self.get_rollout(tenant_id, rollout_id)
        if rollout["state"] not in {"STAGED", "APPLYING"} or rollout["expires_at"] <= self.clock():
            raise ConfigurationConflictError("only unexpired staged rollouts can be applied")
        commands = []
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                for target in rollout["targets"]:
                    principal = self._authorize(token, tenant_id, target["device_id"])
                    if target["state"] not in {"PENDING"}:
                        continue
                    binding = self._binding(tenant_id, target["device_id"], target["expected_device_revision"])
                    if _sha(_canonical(binding)) != target["binding_sha256"]:
                        raise ConfigurationConflictError("device/profile binding changed after staging")
                    payload = {
                        "schema_version": 1,
                        "rollout_id": rollout_id,
                        "command_id": f"{rollout_id}:{target['device_id']}:{rollout['settings_sha256']}",
                        "device_instance_id": target["device_id"],
                        "settings": rollout["settings"],
                        "settings_sha256": rollout["settings_sha256"],
                        "binding": binding,
                        "binding_sha256": target["binding_sha256"],
                    }
                    commands.append(payload)
                    self.service.audit_writer.record(
                        principal, action="device_update", resource_type="device",
                        resource_id=target["device_id"], purpose="manage_device_inventory", outcome="accepted",
                    )
                cursor = db.execute("""
                    UPDATE rollouts SET state='APPLYING', revision=revision+1
                    WHERE tenant_id=? AND rollout_id=? AND state IN ('STAGED','APPLYING') AND expires_at>?
                """, (tenant_id, rollout_id, float(self.clock())))
                if cursor.rowcount != 1:
                    raise ConfigurationConflictError("rollout expired or changed before dispatch")
                db.commit()
            except Exception:
                db.rollback()
                raise
        return commands

    def acknowledge(
        self,
        token: str,
        tenant_id: str,
        rollout_id: str,
        device_id: str,
        *,
        settings_sha256: str,
        success: bool,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        if not _SHA.fullmatch(settings_sha256) or type(success) is not bool:
            raise ConfigurationValidationError("acknowledgement requires a SHA-256 and boolean result")
        if error_code is not None and (not isinstance(error_code, str) or not _ID.fullmatch(error_code)):
            raise ConfigurationValidationError("error_code must be a bounded opaque identifier")
        principal = self._authorize(token, tenant_id, device_id)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rollout = db.execute(
                    "SELECT * FROM rollouts WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchone()
                target = db.execute("""
                    SELECT * FROM rollout_targets
                    WHERE tenant_id=? AND rollout_id=? AND device_id=?
                """, (tenant_id, rollout_id, device_id)).fetchone()
                if rollout is None or target is None:
                    raise ConfigurationNotFoundError("rollout target not found")
                if rollout["state"] not in {"APPLYING", "PARTIALLY_APPLIED"}:
                    raise ConfigurationConflictError("rollout is not awaiting acknowledgements")
                if settings_sha256 != rollout["settings_sha256"]:
                    raise ConfigurationConflictError("acknowledgement hash does not match the staged settings")
                desired = "ACKNOWLEDGED" if success else "FAILED"
                if target["state"] == desired:
                    db.commit()
                    return self.get_rollout(tenant_id, rollout_id)
                if target["state"] != "PENDING":
                    raise ConfigurationConflictError("target acknowledgement is already terminal")
                binding = json.loads(target["binding_json"])
                current_device = self._binding(tenant_id, device_id, target["expected_device_revision"])
                if _sha(_canonical(current_device)) != target["binding_sha256"]:
                    raise ConfigurationConflictError("device/profile binding changed before acknowledgement")
                if success:
                    previous = db.execute("""
                        SELECT settings_json, settings_sha256 FROM current_device_configurations
                        WHERE tenant_id=? AND device_id=?
                    """, (tenant_id, device_id)).fetchone()
                    previous_json = previous["settings_json"] if previous else None
                    previous_sha = previous["settings_sha256"] if previous else None
                    db.execute("""
                        INSERT INTO current_device_configurations(
                            tenant_id, device_id, settings_json, settings_sha256,
                            binding_json, updated_at, rollout_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(tenant_id, device_id) DO UPDATE SET
                            settings_json=excluded.settings_json,
                            settings_sha256=excluded.settings_sha256,
                            binding_json=excluded.binding_json,
                            updated_at=excluded.updated_at,
                            rollout_id=excluded.rollout_id
                    """, (
                        tenant_id, device_id, rollout["settings_json"], rollout["settings_sha256"],
                        target["binding_json"], float(self.clock()), rollout_id,
                    ))
                else:
                    previous_json = previous_sha = None
                db.execute("""
                    UPDATE rollout_targets SET state=?, applied_at=?, error_code=?,
                        previous_settings_json=?, previous_settings_sha256=?
                    WHERE tenant_id=? AND rollout_id=? AND device_id=? AND state='PENDING'
                """, (
                    desired, float(self.clock()) if success else None, error_code,
                    previous_json, previous_sha, tenant_id, rollout_id, device_id,
                ))
                rows = db.execute(
                    "SELECT state FROM rollout_targets WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchall()
                states = [row["state"] for row in rows]
                if all(state == "ACKNOWLEDGED" for state in states):
                    state = "APPLIED"
                elif all(state in {"FAILED"} for state in states):
                    state = "FAILED"
                elif all(state in {"ACKNOWLEDGED", "FAILED"} for state in states):
                    state = "PARTIALLY_APPLIED"
                else:
                    state = "APPLYING"
                db.execute("""
                    UPDATE rollouts SET state=?, revision=revision+1
                    WHERE tenant_id=? AND rollout_id=?
                """, (state, tenant_id, rollout_id))
                db.commit()
            except Exception:
                db.rollback()
                raise
        self.service.audit_writer.record(
            principal, action="device_update", resource_type="device",
            resource_id=device_id, purpose="manage_device_inventory",
            outcome="success" if success else "denied",
        )
        return self.get_rollout(tenant_id, rollout_id)

    def rollback(self, token: str, tenant_id: str, rollout_id: str) -> list[dict[str, Any]]:
        rollout = self.get_rollout(tenant_id, rollout_id)
        if rollout["state"] not in {"APPLIED", "PARTIALLY_APPLIED"}:
            raise ConfigurationConflictError("only applied or partially applied rollouts can be rolled back")
        commands = []
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                current = db.execute(
                    "SELECT state FROM rollouts WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchone()
                if current is None or current["state"] not in {"APPLIED", "PARTIALLY_APPLIED"}:
                    raise ConfigurationConflictError("rollout state changed before rollback")
                for target in rollout["targets"]:
                    if target["state"] != "ACKNOWLEDGED":
                        continue
                    principal = self._authorize(token, tenant_id, target["device_id"])
                    current_binding = self._binding(tenant_id, target["device_id"], target["expected_device_revision"])
                    if _sha(_canonical(current_binding)) != target["binding_sha256"]:
                        raise ConfigurationConflictError("device/profile binding changed before rollback")
                    if target["previous_settings"] is None:
                        db.execute("""
                            UPDATE rollout_targets SET state='ROLLBACK_UNAVAILABLE'
                            WHERE tenant_id=? AND rollout_id=? AND device_id=?
                        """, (tenant_id, rollout_id, target["device_id"]))
                        continue
                    commands.append({
                        "schema_version": 1,
                        "rollout_id": rollout_id,
                        "command_id": f"{rollout_id}:{target['device_id']}:rollback:{target['previous_settings_sha256']}",
                        "device_instance_id": target["device_id"],
                        "settings": target["previous_settings"],
                        "settings_sha256": target["previous_settings_sha256"],
                        "binding": target["binding"],
                        "binding_sha256": target["binding_sha256"],
                        "operation": "rollback",
                    })
                    db.execute("""
                        UPDATE rollout_targets SET state='ROLLBACK_PENDING'
                        WHERE tenant_id=? AND rollout_id=? AND device_id=?
                    """, (tenant_id, rollout_id, target["device_id"]))
                    self.service.audit_writer.record(
                        principal, action="device_update", resource_type="device",
                        resource_id=target["device_id"], purpose="manage_device_inventory", outcome="accepted",
                    )
                if not commands:
                    raise ConfigurationConflictError("no previously configured target is available for rollback")
                db.execute("""
                    UPDATE rollouts SET state='ROLLING_BACK', revision=revision+1
                    WHERE tenant_id=? AND rollout_id=?
                """, (tenant_id, rollout_id))
                db.commit()
            except Exception:
                db.rollback()
                raise
        return commands

    def acknowledge_rollback(
        self, token: str, tenant_id: str, rollout_id: str, device_id: str,
        *, settings_sha256: str, success: bool,
    ) -> dict[str, Any]:
        if not _SHA.fullmatch(settings_sha256) or type(success) is not bool:
            raise ConfigurationValidationError("rollback acknowledgement requires SHA-256 and boolean result")
        principal = self._authorize(token, tenant_id, device_id)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rollout = db.execute(
                    "SELECT * FROM rollouts WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchone()
                target = db.execute("""
                    SELECT * FROM rollout_targets
                    WHERE tenant_id=? AND rollout_id=? AND device_id=?
                """, (tenant_id, rollout_id, device_id)).fetchone()
                if rollout is None or target is None:
                    raise ConfigurationNotFoundError("rollback target not found")
                if rollout["state"] != "ROLLING_BACK" or target["state"] != "ROLLBACK_PENDING":
                    raise ConfigurationConflictError("target is not awaiting rollback acknowledgement")
                if settings_sha256 != target["previous_settings_sha256"]:
                    raise ConfigurationConflictError("rollback hash does not match the previous configuration")
                current_binding = self._binding(tenant_id, device_id, target["expected_device_revision"])
                if _sha(_canonical(current_binding)) != target["binding_sha256"]:
                    raise ConfigurationConflictError("device/profile binding changed before rollback acknowledgement")
                if success:
                    db.execute("""
                        UPDATE current_device_configurations
                        SET settings_json=?, settings_sha256=?, binding_json=?, updated_at=?
                        WHERE tenant_id=? AND device_id=?
                    """, (
                        target["previous_settings_json"], target["previous_settings_sha256"],
                        target["binding_json"], float(self.clock()), tenant_id, device_id,
                    ))
                    state = "ROLLED_BACK"
                else:
                    state = "ROLLBACK_FAILED"
                db.execute("""
                    UPDATE rollout_targets SET state=?
                    WHERE tenant_id=? AND rollout_id=? AND device_id=?
                """, (state, tenant_id, rollout_id, device_id))
                rows = db.execute(
                    "SELECT state FROM rollout_targets WHERE tenant_id=? AND rollout_id=?",
                    (tenant_id, rollout_id),
                ).fetchall()
                terminal = {"ROLLED_BACK", "ROLLBACK_FAILED", "ROLLBACK_UNAVAILABLE", "FAILED"}
                if all(row["state"] in terminal for row in rows):
                    if any(row["state"] == "ROLLBACK_FAILED" for row in rows):
                        rollout_state = "PARTIALLY_APPLIED"
                    else:
                        rollout_state = "ROLLED_BACK"
                else:
                    rollout_state = "ROLLING_BACK"
                db.execute(
                    "UPDATE rollouts SET state=?, revision=revision+1 WHERE tenant_id=? AND rollout_id=?",
                    (rollout_state, tenant_id, rollout_id),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
        self.service.audit_writer.record(
            principal, action="device_update", resource_type="device",
            resource_id=device_id, purpose="manage_device_inventory",
            outcome="success" if success else "denied",
        )
        return self.get_rollout(tenant_id, rollout_id)

    def get_rollout(self, tenant_id: str, rollout_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM rollouts WHERE tenant_id=? AND rollout_id=?",
                (tenant_id, rollout_id),
            ).fetchone()
            if row is None:
                raise ConfigurationNotFoundError("rollout not found")
            targets = db.execute("""
                SELECT * FROM rollout_targets WHERE tenant_id=? AND rollout_id=?
                ORDER BY device_id
            """, (tenant_id, rollout_id)).fetchall()
        result = dict(row)
        result["settings"] = json.loads(result.pop("settings_json"))
        result["targets"] = []
        for target in targets:
            item = dict(target)
            item["binding"] = json.loads(item.pop("binding_json")) if item["binding_json"] else None
            item["previous_settings"] = json.loads(item.pop("previous_settings_json")) if item["previous_settings_json"] else None
            result["targets"].append(item)
        return result

    def expire_unapplied(self) -> int:
        """Expire only drafts/validated/staged rollouts that were never dispatched."""
        now = float(self.clock())
        with closing(self._connect()) as db:
            cursor = db.execute("""
                UPDATE rollouts SET state='EXPIRED', revision=revision+1
                WHERE state IN ('DRAFT','VALIDATED','STAGED') AND expires_at <= ?
            """, (now,))
            return cursor.rowcount

    def _set_state(self, tenant_id: str, rollout_id: str, state: str) -> None:
        if state not in _STATES:
            raise ConfigurationValidationError("unknown rollout state")
        with closing(self._connect()) as db:
            cursor = db.execute("""
                UPDATE rollouts SET state=?, revision=revision+1
                WHERE tenant_id=? AND rollout_id=?
            """, (state, tenant_id, rollout_id))
            if cursor.rowcount != 1:
                raise ConfigurationNotFoundError("rollout not found")
