"""Tenant-scoped pseudonymous inventory for manually enrolled hardware instances."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from gateway.profile_registry import ProfileRegistry, ProfileRegistryError

DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
TENANT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
ACTOR_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
GROUP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
COMPONENT_ROLES = {
    "processor", "imu", "ppg", "power", "radio", "storage", "display", "other",
}
VALIDATION_STATES = {
    "UNKNOWN", "UNVERIFIED", "COMPATIBLE", "INCOMPATIBLE", "REQUIRES_REVIEW", "FAULTED",
}
LIFECYCLE_STATES = {
    "ENROLLED", "ACTIVE", "STALE", "QUARANTINED", "DECOMMISSIONED",
}
BINDABLE_PROFILE_STATUSES = {
    "CAPABILITY_COMPATIBLE", "DRIVER_IMPLEMENTED", "HOST_CONFORMANT",
    "TARGET_BUILD_VERIFIED", "SIMULATOR_VERIFIED",
}


class DeviceRegistryError(RuntimeError):
    """Base error for device-inventory operations."""


class DeviceRegistryValidationError(DeviceRegistryError, ValueError):
    """Device metadata violates the inventory contract or privacy boundary."""


class DeviceRegistryConflictError(DeviceRegistryError):
    """An identity or optimistic-concurrency precondition conflicts."""


class DeviceRegistryNotFoundError(DeviceRegistryError):
    """The tenant-scoped device instance does not exist."""


class DeviceRegistryStateError(DeviceRegistryError):
    """A device lifecycle or profile-assignment transition is not permitted."""


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise DeviceRegistryValidationError("device metadata must be finite JSON values") from exc


def _identifier(value: Any, pattern: re.Pattern[str], field: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise DeviceRegistryValidationError(f"{field} must be a bounded opaque identifier")
    return value


def _optional_text(value: Any, field: str, *, maximum: int = 128) -> str | None:
    if value is None or value == "":
        return None
    if (
        not isinstance(value, str)
        or value != value.strip()
        or len(value) > maximum
        or any(ord(char) < 32 for char in value)
    ):
        raise DeviceRegistryValidationError(f"{field} must be bounded printable text")
    return value


def _validate_board(value: Mapping[str, Any]) -> dict[str, str | None]:
    if not isinstance(value, Mapping) or set(value) - {"vendor", "model", "revision"}:
        raise DeviceRegistryValidationError("board must contain only vendor, model and revision")
    vendor = _optional_text(value.get("vendor"), "board.vendor")
    model = _optional_text(value.get("model"), "board.model")
    revision = _optional_text(value.get("revision"), "board.revision")
    if vendor is None or model is None:
        raise DeviceRegistryValidationError("board vendor and model must be explicit or UNSPECIFIED")
    return {"vendor": vendor, "model": model, "revision": revision}


def _validate_components(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value or len(value) > 64:
        raise DeviceRegistryValidationError("components must contain between 1 and 64 entries")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    allowed = {
        "component_id", "descriptor_id", "role", "vendor", "model", "revision",
        "driver_id", "driver_version", "installed",
    }
    for index, item in enumerate(value):
        if not isinstance(item, Mapping) or set(item) - allowed:
            raise DeviceRegistryValidationError(f"components[{index}] contains unsupported fields")
        component_id = _identifier(item.get("component_id"), DEVICE_ID, "component_id")
        if component_id in seen:
            raise DeviceRegistryConflictError("component identifiers must be unique within a device")
        seen.add(component_id)
        role = item.get("role")
        if not isinstance(role, str) or role not in COMPONENT_ROLES:
            raise DeviceRegistryValidationError(f"components[{index}].role is not supported")
        descriptor_id = item.get("descriptor_id")
        if descriptor_id is not None:
            descriptor_id = _identifier(descriptor_id, DEVICE_ID, "descriptor_id")
        installed = item.get("installed", True)
        if type(installed) is not bool:
            raise DeviceRegistryValidationError(f"components[{index}].installed must be boolean")
        result.append(
            {
                "component_id": component_id,
                "descriptor_id": descriptor_id,
                "role": role,
                "vendor": _optional_text(item.get("vendor"), "component.vendor"),
                "model": _optional_text(item.get("model"), "component.model"),
                "revision": _optional_text(item.get("revision"), "component.revision"),
                "driver_id": _optional_text(item.get("driver_id"), "component.driver_id"),
                "driver_version": _optional_text(item.get("driver_version"), "component.driver_version"),
                "installed": installed,
            }
        )
    return result


def _validate_driver_versions(value: Any, component_ids: set[str]) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping) or len(value) > 64:
        raise DeviceRegistryValidationError("driver_versions must be a bounded object")
    result: dict[str, str] = {}
    for component_id, version in value.items():
        _identifier(component_id, DEVICE_ID, "driver_versions component_id")
        if component_id not in component_ids:
            raise DeviceRegistryValidationError("driver_versions references an unknown component")
        rendered = _optional_text(version, "driver version")
        if rendered is None:
            raise DeviceRegistryValidationError("driver versions must be explicit non-empty strings")
        result[component_id] = rendered
    return result


def _validate_groups(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 64:
        raise DeviceRegistryValidationError("groups must be a bounded array")
    result = [_identifier(item, GROUP_ID, "group_id") for item in value]
    if len(set(result)) != len(result):
        raise DeviceRegistryConflictError("group identifiers must be unique")
    return sorted(result)


class DeviceRegistry:
    """File-backed WAL inventory with tenant isolation and immutable decommission tombstones."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Callable[[], float | datetime] = time.time,
        allow_location: bool = False,
    ) -> None:
        if str(path) == ":memory:":
            raise DeviceRegistryError("device inventory requires a durable file-backed WAL database")
        if type(allow_location) is not bool:
            raise DeviceRegistryValidationError("allow_location must be an explicit boolean")
        self.path = str(path)
        self.clock = clock
        self.allow_location = allow_location
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        return db

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise DeviceRegistryError("SQLite refused WAL journal mode")
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if version == 0:
                if tables:
                    raise DeviceRegistryError(
                        "unversioned non-empty device database requires explicit reconciliation"
                    )
                db.executescript(
                    """
                    BEGIN IMMEDIATE;
                    CREATE TABLE device_instances (
                        tenant_id TEXT NOT NULL,
                        device_instance_id TEXT NOT NULL,
                        revision INTEGER NOT NULL CHECK(revision >= 1),
                        record_json TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        decommissioned_at TEXT,
                        PRIMARY KEY(tenant_id, device_instance_id)
                    );
                    CREATE INDEX device_instances_tenant_updated
                        ON device_instances(tenant_id, updated_at);
                    CREATE TABLE registry_audit (
                        audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        tenant_id TEXT NOT NULL,
                        actor_id TEXT NOT NULL,
                        action TEXT NOT NULL,
                        device_instance_id TEXT NOT NULL,
                        occurred_at TEXT NOT NULL
                    );
                    PRAGMA user_version=1;
                    COMMIT;
                    """
                )
            elif version != self.SCHEMA_VERSION:
                raise DeviceRegistryError(f"unsupported device database schema version: {version}")

    def _now(self) -> str:
        value = self.clock()
        if isinstance(value, datetime):
            if value.tzinfo is None:
                raise DeviceRegistryError("device registry clock must be timezone-aware")
            instant = value.astimezone(timezone.utc)
        else:
            instant = datetime.fromtimestamp(float(value), timezone.utc)
        return instant.isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _tenant(value: str) -> str:
        return _identifier(value, TENANT_ID, "tenant_id")

    @staticmethod
    def _actor(value: str) -> str:
        return _identifier(value, ACTOR_ID, "actor_id")

    @staticmethod
    def _device(value: str) -> str:
        return _identifier(value, DEVICE_ID, "device_instance_id")

    @staticmethod
    def _audit(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        actor_id: str,
        action: str,
        device_instance_id: str,
        occurred_at: str,
    ) -> None:
        db.execute(
            """
            INSERT INTO registry_audit(
                tenant_id, actor_id, action, device_instance_id, occurred_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (tenant_id, actor_id, action, device_instance_id, occurred_at),
        )

    @staticmethod
    def _row_record(row: sqlite3.Row) -> dict[str, Any]:
        return json.loads(row["record_json"])

    def enroll_device(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        board: Mapping[str, Any],
        components: Any,
        actor_id: str,
        firmware_version: str | None = None,
        driver_versions: Mapping[str, Any] | None = None,
        groups: Any = None,
        location: str | None = None,
        location_approval_ref: str | None = None,
    ) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        actor = self._actor(actor_id)
        normalized_board = _validate_board(board)
        normalized_components = _validate_components(components)
        component_ids = {item["component_id"] for item in normalized_components}
        normalized_drivers = _validate_driver_versions(driver_versions, component_ids)
        normalized_groups = _validate_groups(groups)
        normalized_firmware = _optional_text(firmware_version, "firmware_version")
        normalized_location = _optional_text(location, "location", maximum=256)
        normalized_approval = _optional_text(location_approval_ref, "location_approval_ref")
        if normalized_location is not None:
            if not self.allow_location or normalized_approval is None:
                raise DeviceRegistryValidationError(
                    "location requires explicit location enablement and an approval reference"
                )
        elif normalized_approval is not None:
            raise DeviceRegistryValidationError("location approval cannot be supplied without location")

        now = self._now()
        record = {
            "schema_version": 1,
            "device_instance_id": device_id,
            "revision": 1,
            "lifecycle_state": "ENROLLED",
            "validation_state": "UNVERIFIED",
            "board": normalized_board,
            "components": normalized_components,
            "firmware_version": normalized_firmware,
            "driver_versions": normalized_drivers,
            "groups": normalized_groups,
            "profile_ref": None,
            "profile_binding_state": "UNASSIGNED",
            "last_seen_at": None,
            "location": normalized_location,
            "location_approval_ref": normalized_approval,
            "created_at": now,
            "updated_at": now,
            "created_by": actor,
            "updated_by": actor,
            "decommissioned_at": None,
        }
        with self._transaction() as db:
            exists = db.execute(
                "SELECT 1 FROM device_instances WHERE tenant_id=? AND device_instance_id=?",
                (tenant, device_id),
            ).fetchone()
            if exists is not None:
                raise DeviceRegistryConflictError("device instance already exists in this tenant")
            db.execute(
                """
                INSERT INTO device_instances(
                    tenant_id, device_instance_id, revision, record_json,
                    created_at, updated_at, decommissioned_at
                ) VALUES (?, ?, 1, ?, ?, ?, NULL)
                """,
                (tenant, device_id, _canonical_json(record), now, now),
            )
            self._audit(
                db,
                tenant_id=tenant,
                actor_id=actor,
                action="enroll",
                device_instance_id=device_id,
                occurred_at=now,
            )
        return record

    def get_device(self, tenant_id: str, device_instance_id: str) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        with closing(self._connect()) as db:
            row = db.execute(
                """
                SELECT record_json FROM device_instances
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant, device_id),
            ).fetchone()
        if row is None:
            raise DeviceRegistryNotFoundError("device instance not found")
        return json.loads(row["record_json"])

    def list_devices(
        self,
        tenant_id: str,
        *,
        device_ids: set[str] | frozenset[str] | None = None,
        group_id: str | None = None,
        include_decommissioned: bool = True,
    ) -> list[dict[str, Any]]:
        tenant = self._tenant(tenant_id)
        if type(include_decommissioned) is not bool:
            raise DeviceRegistryValidationError("include_decommissioned must be boolean")
        allowed = None if device_ids is None else {
            self._device(item) for item in device_ids
        }
        group = _identifier(group_id, GROUP_ID, "group_id") if group_id is not None else None
        if allowed == set():
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT record_json FROM device_instances
                WHERE tenant_id=?
                ORDER BY device_instance_id
                """,
                (tenant,),
            ).fetchall()
        records = [json.loads(row["record_json"]) for row in rows]
        return [
            record
            for record in records
            if (allowed is None or record["device_instance_id"] in allowed)
            and (include_decommissioned or record["lifecycle_state"] != "DECOMMISSIONED")
            and (group is None or group in record["groups"])
        ]

    def update_device(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        expected_revision: int,
        actor_id: str,
        groups: Any = None,
        firmware_version: str | None = None,
        driver_versions: Mapping[str, Any] | None = None,
        board: Mapping[str, Any] | None = None,
        components: Any = None,
    ) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        actor = self._actor(actor_id)
        if type(expected_revision) is not int or expected_revision < 1:
            raise DeviceRegistryValidationError("expected_revision must be a positive integer")
        with self._transaction() as db:
            row = db.execute(
                """
                SELECT revision, record_json FROM device_instances
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant, device_id),
            ).fetchone()
            if row is None:
                raise DeviceRegistryNotFoundError("device instance not found")
            if row["revision"] != expected_revision:
                raise DeviceRegistryConflictError("device instance changed since the caller's read")
            record = json.loads(row["record_json"])
            if record["lifecycle_state"] == "DECOMMISSIONED":
                raise DeviceRegistryStateError("decommissioned device instances are immutable")
            hardware_identity_changed = any(
                value is not None
                for value in (firmware_version, driver_versions, board, components)
            )
            if groups is not None:
                record["groups"] = _validate_groups(groups)
            if firmware_version is not None:
                record["firmware_version"] = _optional_text(firmware_version, "firmware_version")
            if driver_versions is not None:
                component_ids = {item["component_id"] for item in record["components"]}
                record["driver_versions"] = _validate_driver_versions(driver_versions, component_ids)
            if board is not None:
                record["board"] = _validate_board(board)
            if components is not None:
                normalized_components = _validate_components(components)
                component_ids = {item["component_id"] for item in normalized_components}
                record["components"] = normalized_components
                record["driver_versions"] = _validate_driver_versions(
                    record["driver_versions"], component_ids
                )
            if hardware_identity_changed and record["profile_binding_state"] == "ASSIGNED":
                record["profile_ref"] = None
                record["profile_binding_state"] = "UNASSIGNED"
            now = self._now()
            record["revision"] += 1
            record["updated_at"] = now
            record["updated_by"] = actor
            db.execute(
                """
                UPDATE device_instances SET revision=?, record_json=?, updated_at=?
                WHERE tenant_id=? AND device_instance_id=? AND revision=?
                """,
                (record["revision"], _canonical_json(record), now, tenant, device_id, expected_revision),
            )
            self._audit(
                db,
                tenant_id=tenant,
                actor_id=actor,
                action="update",
                device_instance_id=device_id,
                occurred_at=now,
            )
        return record

    def bind_profile(
        self,
        tenant_id: str,
        device_instance_id: str,
        profile_registry: ProfileRegistry,
        *,
        profile_id: str,
        profile_revision: int,
        profile_sha256: str,
        expected_revision: int,
        actor_id: str,
    ) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        actor = self._actor(actor_id)
        if type(expected_revision) is not int or expected_revision < 1:
            raise DeviceRegistryValidationError("expected_revision must be a positive integer")
        if type(profile_revision) is not int or profile_revision < 1:
            raise DeviceRegistryValidationError("profile_revision must be a positive integer")
        if not isinstance(profile_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", profile_sha256) is None:
            raise DeviceRegistryValidationError("profile_sha256 must be a lowercase SHA-256 digest")
        try:
            profile = profile_registry.get(profile_id, profile_revision, tenant_id=tenant)
        except ProfileRegistryError:
            raise
        if profile.sha256 != profile_sha256:
            raise DeviceRegistryConflictError("profile hash does not match the selected immutable revision")
        if profile.status not in BINDABLE_PROFILE_STATUSES:
            raise DeviceRegistryStateError(
                "profile must be capability-compatible before it can be assigned to a device"
            )
        profile_device_ids = {
            item.get("device_id")
            for item in profile.profile.get("devices", [])
            if isinstance(item, dict) and isinstance(item.get("device_id"), str)
        }
        if not profile_device_ids:
            raise DeviceRegistryStateError("selected profile revision contains no device descriptors")

        with self._transaction() as db:
            row = db.execute(
                """
                SELECT revision, record_json FROM device_instances
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant, device_id),
            ).fetchone()
            if row is None:
                raise DeviceRegistryNotFoundError("device instance not found")
            if row["revision"] != expected_revision:
                raise DeviceRegistryConflictError("device instance changed since the caller's read")
            record = json.loads(row["record_json"])
            if record["lifecycle_state"] == "DECOMMISSIONED":
                raise DeviceRegistryStateError("decommissioned device instances cannot be assigned a profile")
            installed_descriptors = [
                item["descriptor_id"]
                for item in record["components"]
                if item.get("installed") is True and item.get("descriptor_id") is not None
            ]
            if (
                len(installed_descriptors) != len(set(installed_descriptors))
                or set(installed_descriptors) != profile_device_ids
            ):
                raise DeviceRegistryStateError(
                    "installed device components must match the exact profile device descriptors"
                )
            now = self._now()
            record["profile_ref"] = {
                "profile_id": profile_id,
                "revision": profile_revision,
                "sha256": profile_sha256,
                "assignment_state": "ASSIGNED",
                "assigned_at": now,
                "assigned_by": actor,
            }
            record["profile_binding_state"] = "ASSIGNED"
            record["revision"] += 1
            record["updated_at"] = now
            record["updated_by"] = actor
            db.execute(
                """
                UPDATE device_instances SET revision=?, record_json=?, updated_at=?
                WHERE tenant_id=? AND device_instance_id=? AND revision=?
                """,
                (record["revision"], _canonical_json(record), now, tenant, device_id, expected_revision),
            )
            self._audit(
                db,
                tenant_id=tenant,
                actor_id=actor,
                action="profile_assign",
                device_instance_id=device_id,
                occurred_at=now,
            )
        return record

    def mark_seen(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        expected_revision: int,
        actor_id: str,
    ) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        actor = self._actor(actor_id)
        if type(expected_revision) is not int or expected_revision < 1:
            raise DeviceRegistryValidationError("expected_revision must be a positive integer")
        with self._transaction() as db:
            row = db.execute(
                """
                SELECT revision, record_json FROM device_instances
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant, device_id),
            ).fetchone()
            if row is None:
                raise DeviceRegistryNotFoundError("device instance not found")
            if row["revision"] != expected_revision:
                raise DeviceRegistryConflictError("device instance changed since the caller's read")
            record = json.loads(row["record_json"])
            if record["lifecycle_state"] == "DECOMMISSIONED":
                raise DeviceRegistryStateError("decommissioned device instances cannot become active")
            now = self._now()
            record["last_seen_at"] = now
            if record["lifecycle_state"] in {"ENROLLED", "STALE"}:
                record["lifecycle_state"] = "ACTIVE"
            record["revision"] += 1
            record["updated_at"] = now
            record["updated_by"] = actor
            db.execute(
                """
                UPDATE device_instances SET revision=?, record_json=?, updated_at=?
                WHERE tenant_id=? AND device_instance_id=? AND revision=?
                """,
                (record["revision"], _canonical_json(record), now, tenant, device_id, expected_revision),
            )
            self._audit(
                db,
                tenant_id=tenant,
                actor_id=actor,
                action="seen",
                device_instance_id=device_id,
                occurred_at=now,
            )
        return record

    def decommission_device(
        self,
        tenant_id: str,
        device_instance_id: str,
        *,
        expected_revision: int,
        actor_id: str,
    ) -> dict[str, Any]:
        tenant = self._tenant(tenant_id)
        device_id = self._device(device_instance_id)
        actor = self._actor(actor_id)
        if type(expected_revision) is not int or expected_revision < 1:
            raise DeviceRegistryValidationError("expected_revision must be a positive integer")
        with self._transaction() as db:
            row = db.execute(
                """
                SELECT revision, record_json FROM device_instances
                WHERE tenant_id=? AND device_instance_id=?
                """,
                (tenant, device_id),
            ).fetchone()
            if row is None:
                raise DeviceRegistryNotFoundError("device instance not found")
            if row["revision"] != expected_revision:
                raise DeviceRegistryConflictError("device instance changed since the caller's read")
            record = json.loads(row["record_json"])
            if record["lifecycle_state"] == "DECOMMISSIONED":
                raise DeviceRegistryStateError("device instance is already decommissioned")
            now = self._now()
            record["lifecycle_state"] = "DECOMMISSIONED"
            record["decommissioned_at"] = now
            record["revision"] += 1
            record["updated_at"] = now
            record["updated_by"] = actor
            db.execute(
                """
                UPDATE device_instances SET revision=?, record_json=?, updated_at=?, decommissioned_at=?
                WHERE tenant_id=? AND device_instance_id=? AND revision=?
                """,
                (
                    record["revision"], _canonical_json(record), now, now,
                    tenant, device_id, expected_revision,
                ),
            )
            self._audit(
                db,
                tenant_id=tenant,
                actor_id=actor,
                action="decommission",
                device_instance_id=device_id,
                occurred_at=now,
            )
        return record

    def list_audit(self, tenant_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        tenant = self._tenant(tenant_id)
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise DeviceRegistryValidationError("audit limit must be between 1 and 1000")
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT actor_id, action, device_instance_id, occurred_at
                FROM registry_audit WHERE tenant_id=?
                ORDER BY audit_id DESC LIMIT ?
                """,
                (tenant, limit),
            ).fetchall()
        return [dict(row) for row in rows]
