from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urldefrag, urlsplit

from gateway.profile_store import (
    ProfileStoreConflict,
    ProfileStoreNotFound,
    SQLiteProfileStore,
)


class ProfileRegistryError(RuntimeError):
    """Base error for profile-registry operations."""


class ProfileValidationError(ProfileRegistryError, ValueError):
    """A profile does not satisfy the canonical schema or privacy boundary."""


class ProfileConflictError(ProfileRegistryError):
    """A revision or device-binding precondition did not match."""


class ProfileNotFoundError(ProfileRegistryError):
    """A profile or revision does not exist."""


class ProfileStateError(ProfileRegistryError):
    """A profile lifecycle transition or device association is not permitted."""


@dataclass(frozen=True)
class ProfileRevision:
    profile: dict[str, Any]
    revision: int
    sha256: str
    schema_sha256: str
    status: str
    created_at: str
    created_by: str
    parent_profile_id: str | None = None
    parent_revision: int | None = None
    parent_sha256: str | None = None
    tenant_id: str = "local"


@dataclass(frozen=True)
class DeviceBinding:
    binding_id: int
    device_id: str
    profile_id: str
    revision: int
    profile_sha256: str
    compatibility_report_sha256: str
    binding_sha256: str
    state: str
    bound_at: str
    bound_by: str
    retired_at: str | None = None
    device_instance_id: str | None = None
    profile_device_id: str | None = None
    assembly_id: str | None = None
    tenant_id: str = "local"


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
        raise ProfileValidationError("profile data must be finite JSON values") from exc


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProfileValidationError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ProfileValidationError(f"non-finite JSON number is not permitted: {value}")


def _json_copy(value: Mapping[str, Any]) -> dict[str, Any]:
    try:
        copied = json.loads(
            json.dumps(value, ensure_ascii=False, allow_nan=False),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        if isinstance(exc, ProfileValidationError):
            raise
        raise ProfileValidationError("profile must be a JSON-compatible object") from exc
    if not isinstance(copied, dict):
        raise ProfileValidationError("profile must be a JSON object")
    return copied


class _ProfileSchemaValidator:
    """Fail-closed validator for the JSON Schema keywords used by the repository schemas."""

    _ANNOTATIONS = {
        "$schema",
        "$id",
        "$defs",
        "title",
        "description",
        "default",
        "examples",
    }
    _KEYWORDS = _ANNOTATIONS | {
        "$ref",
        "type",
        "const",
        "enum",
        "required",
        "properties",
        "additionalProperties",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "uniqueItems",
        "items",
        "oneOf",
        "anyOf",
        "allOf",
        "if",
        "then",
        "else",
        "format",
    }

    def __init__(self, schema_dir: str | Path | None = None) -> None:
        if schema_dir is None:
            schema_dir = Path(__file__).resolve().parents[1] / "schemas"
        self.schema_dir = Path(schema_dir).resolve()
        self.root_path = self.schema_dir / "hardware-profile.schema.json"
        external_path = self.schema_dir / "device-descriptor.schema.json"
        self.hardware_instance_path = self.schema_dir / "hardware-instance.schema.json"
        try:
            root_bytes = self.root_path.read_bytes()
            external_bytes = external_path.read_bytes()
            hardware_instance_bytes = self.hardware_instance_path.read_bytes()
            self.root = json.loads(root_bytes)
            self.external = json.loads(external_bytes)
            self.hardware_instance = json.loads(hardware_instance_bytes)
        except (OSError, json.JSONDecodeError) as exc:
            raise ProfileValidationError("canonical hardware profile and instance schemas are unavailable") from exc
        self.external_cache = {external_path.resolve(): self.external}
        self.schema_sha256 = hashlib.sha256(
            root_bytes + b"\0" + external_bytes
        ).hexdigest()
        self.hardware_instance_schema_sha256 = hashlib.sha256(hardware_instance_bytes).hexdigest()
        self._check_schema(self.root)
        self._check_schema(self.external)
        self._check_schema(self.hardware_instance)

    def _check_schema(self, schema: Any) -> None:
        if not isinstance(schema, dict):
            raise ProfileValidationError("repository schema contains a non-object schema node")
        for key, value in schema.items():
            if key not in self._KEYWORDS:
                raise ProfileValidationError(f"unsupported JSON Schema keyword: {key}")
            if key in {"properties", "$defs"}:
                if not isinstance(value, dict):
                    raise ProfileValidationError(f"invalid schema mapping for {key}")
                for child in value.values():
                    self._check_schema(child)
            elif key in {"items", "additionalProperties", "if", "then", "else"}:
                if isinstance(value, dict):
                    self._check_schema(value)
            elif key in {"oneOf", "anyOf", "allOf"}:
                if not isinstance(value, list):
                    raise ProfileValidationError(f"invalid schema list for {key}")
                for child in value:
                    self._check_schema(child)

    def validate(self, profile: Mapping[str, Any]) -> str:
        self._validate(self.root, profile, "$", self.root, self.root_path)
        return self.schema_sha256

    def validate_hardware_instance(self, instance: Mapping[str, Any]) -> dict[str, Any]:
        candidate = _json_copy(instance)
        self._validate(
            self.hardware_instance,
            candidate,
            "$",
            self.hardware_instance,
            self.hardware_instance_path,
        )
        return candidate

    def _load_external(self, path: Path) -> dict[str, Any]:
        resolved = path.resolve()
        if resolved.parent != self.schema_dir:
            raise ProfileValidationError("schema reference escapes the repository schema directory")
        if resolved not in self.external_cache:
            try:
                self.external_cache[resolved] = json.loads(resolved.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ProfileValidationError(f"referenced schema is unavailable: {path.name}") from exc
            self._check_schema(self.external_cache[resolved])
        return self.external_cache[resolved]

    @staticmethod
    def _pointer(root: Any, fragment: str) -> Any:
        if not fragment:
            return root
        if not fragment.startswith("/"):
            raise ProfileValidationError("only JSON Pointer schema fragments are supported")
        current = root
        for raw in fragment[1:].split("/"):
            token = raw.replace("~1", "/").replace("~0", "~")
            try:
                if isinstance(current, list):
                    current = current[int(token)]
                else:
                    current = current[token]
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise ProfileValidationError(f"unresolvable schema pointer: #{fragment}") from exc
        return current

    def _resolve_ref(
        self,
        ref: str,
        root: dict[str, Any],
        base_path: Path,
    ) -> tuple[dict[str, Any], dict[str, Any], Path]:
        file_part, fragment = urldefrag(ref)
        if file_part:
            target_path = (base_path.parent / file_part).resolve()
            target_root = self._load_external(target_path)
        else:
            target_path = base_path
            target_root = root
        target = self._pointer(target_root, fragment)
        if not isinstance(target, dict):
            raise ProfileValidationError(f"schema reference is not an object: {ref}")
        return target, target_root, target_path

    @staticmethod
    def _json_equal(left: Any, right: Any) -> bool:
        """Compare JSON values without Python's bool/int equality ambiguity."""
        if isinstance(left, bool) or isinstance(right, bool):
            return type(left) is type(right) and left == right
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left == right
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            return left.keys() == right.keys() and all(
                _ProfileSchemaValidator._json_equal(left[key], right[key])
                for key in left
            )
        if isinstance(left, list):
            return len(left) == len(right) and all(
                _ProfileSchemaValidator._json_equal(a, b)
                for a, b in zip(left, right)
            )
        return left == right

    @staticmethod
    def _matches_type(value: Any, expected: str) -> bool:
        if expected == "object":
            return isinstance(value, dict)
        if expected == "array":
            return isinstance(value, list)
        if expected == "string":
            return isinstance(value, str)
        if expected == "integer":
            return type(value) is int
        if expected == "number":
            return type(value) in {int, float} and math.isfinite(value)
        if expected == "boolean":
            return type(value) is bool
        if expected == "null":
            return value is None
        raise ProfileValidationError(f"unsupported JSON Schema type: {expected}")

    def _is_valid(
        self,
        schema: dict[str, Any],
        value: Any,
        path: str,
        root: dict[str, Any],
        base_path: Path,
    ) -> bool:
        try:
            self._validate(schema, value, path, root, base_path)
            return True
        except ProfileValidationError:
            return False

    def _validate(
        self,
        schema: dict[str, Any],
        value: Any,
        path: str,
        root: dict[str, Any],
        base_path: Path,
    ) -> None:
        if "$ref" in schema:
            target, target_root, target_path = self._resolve_ref(
                schema["$ref"], root, base_path
            )
            self._validate(target, value, path, target_root, target_path)

        if "type" in schema:
            expected = schema["type"]
            types = expected if isinstance(expected, list) else [expected]
            if not any(self._matches_type(value, item) for item in types):
                raise ProfileValidationError(f"{path} must have type {expected}")

        if "const" in schema and not self._json_equal(value, schema["const"]):
            raise ProfileValidationError(f"{path} must equal {schema['const']!r}")
        if "enum" in schema and not any(
            self._json_equal(value, choice) for choice in schema["enum"]
        ):
            raise ProfileValidationError(f"{path} is not an allowed value")

        if isinstance(value, dict):
            for key in schema.get("required", []):
                if key not in value:
                    raise ProfileValidationError(f"{path}.{key} is required")
            properties = schema.get("properties", {})
            for key, child_schema in properties.items():
                if key in value:
                    self._validate(
                        child_schema,
                        value[key],
                        f"{path}.{key}",
                        root,
                        base_path,
                    )
            extra = set(value) - set(properties)
            additional = schema.get("additionalProperties", True)
            if additional is False and extra:
                raise ProfileValidationError(
                    f"{path} contains unsupported properties: {', '.join(sorted(extra))}"
                )
            if isinstance(additional, dict):
                for key in extra:
                    self._validate(
                        additional,
                        value[key],
                        f"{path}.{key}",
                        root,
                        base_path,
                    )
            if "minProperties" in schema and len(value) < schema["minProperties"]:
                raise ProfileValidationError(f"{path} has too few properties")
            if "maxProperties" in schema and len(value) > schema["maxProperties"]:
                raise ProfileValidationError(f"{path} has too many properties")

        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                raise ProfileValidationError(f"{path} has too few items")
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                raise ProfileValidationError(f"{path} has too many items")
            if schema.get("uniqueItems"):
                encoded = [_canonical_json(item) for item in value]
                if len(encoded) != len(set(encoded)):
                    raise ProfileValidationError(f"{path} items must be unique")
            item_schema = schema.get("items")
            if isinstance(item_schema, dict):
                for index, item in enumerate(value):
                    self._validate(
                        item_schema,
                        item,
                        f"{path}[{index}]",
                        root,
                        base_path,
                    )

        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                raise ProfileValidationError(f"{path} is too short")
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                raise ProfileValidationError(f"{path} is too long")
            if "pattern" in schema and re.search(schema["pattern"], value) is None:
                raise ProfileValidationError(f"{path} does not match the required pattern")
            format_name = schema.get("format")
            if format_name == "uri-reference":
                if any(character.isspace() or ord(character) < 32 for character in value):
                    raise ProfileValidationError(f"{path} is not a valid URI reference")
                try:
                    urlsplit(value)
                except ValueError as exc:
                    raise ProfileValidationError(f"{path} is not a valid URI reference") from exc
            elif format_name == "date-time":
                try:
                    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ProfileValidationError(f"{path} is not a valid date-time") from exc
                if parsed.tzinfo is None:
                    raise ProfileValidationError(f"{path} date-time must include a timezone")
            elif format_name is not None:
                raise ProfileValidationError(f"unsupported JSON Schema format: {format_name}")

        if type(value) in {int, float} and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                raise ProfileValidationError(f"{path} is below its minimum")
            if "maximum" in schema and value > schema["maximum"]:
                raise ProfileValidationError(f"{path} is above its maximum")
            exclusive_minimum = schema.get("exclusiveMinimum")
            if exclusive_minimum is not None:
                if isinstance(exclusive_minimum, bool):
                    bound = schema.get("minimum")
                    if exclusive_minimum and bound is not None and value <= bound:
                        raise ProfileValidationError(f"{path} must be above its minimum")
                elif value <= exclusive_minimum:
                    raise ProfileValidationError(f"{path} must be above its exclusive minimum")
            exclusive_maximum = schema.get("exclusiveMaximum")
            if exclusive_maximum is not None:
                if isinstance(exclusive_maximum, bool):
                    bound = schema.get("maximum")
                    if exclusive_maximum and bound is not None and value >= bound:
                        raise ProfileValidationError(f"{path} must be below its maximum")
                elif value >= exclusive_maximum:
                    raise ProfileValidationError(f"{path} must be below its exclusive maximum")

        for child_schema in schema.get("allOf", []):
            self._validate(child_schema, value, path, root, base_path)
        for keyword, exact_count in (("oneOf", 1), ("anyOf", 1)):
            alternatives = schema.get(keyword, [])
            if alternatives:
                valid_count = sum(
                    self._is_valid(child, value, path, root, base_path)
                    for child in alternatives
                )
                if (keyword == "oneOf" and valid_count != exact_count) or (
                    keyword == "anyOf" and valid_count < exact_count
                ):
                    raise ProfileValidationError(f"{path} does not satisfy {keyword}")

        if "if" in schema:
            condition = self._is_valid(schema["if"], value, path, root, base_path)
            branch = "then" if condition else "else"
            if branch in schema:
                self._validate(schema[branch], value, path, root, base_path)


_FORBIDDEN_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "credential",
    "privatekey",
    "apikey",
    "rawppg",
    "rawimu",
    "rawsample",
    "physiologicalsample",
    "physiologicaldata",
    "patientid",
    "email",
    "phone",
    "dateofbirth",
)
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]+=*", re.IGNORECASE)
_ACTOR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")

_STATUS_ORDER = {
    "DRAFT": 0,
    "SCHEMA_VALID": 1,
    "CAPABILITY_COMPATIBLE": 2,
    "DRIVER_IMPLEMENTED": 3,
    "HOST_CONFORMANT": 4,
    "TARGET_BUILD_VERIFIED": 5,
    "SIMULATOR_VERIFIED": 6,
    "DEPRECATED": 7,
}
_ALLOWED_TRANSITIONS = {
    "DRAFT": {"SCHEMA_VALID", "DEPRECATED"},
    "SCHEMA_VALID": {"CAPABILITY_COMPATIBLE", "DEPRECATED"},
    "CAPABILITY_COMPATIBLE": {"DRIVER_IMPLEMENTED", "DEPRECATED"},
    "DRIVER_IMPLEMENTED": {"HOST_CONFORMANT", "DEPRECATED"},
    "HOST_CONFORMANT": {"TARGET_BUILD_VERIFIED", "SIMULATOR_VERIFIED", "DEPRECATED"},
    "TARGET_BUILD_VERIFIED": {"SIMULATOR_VERIFIED", "DEPRECATED"},
    "SIMULATOR_VERIFIED": {"DEPRECATED"},
    "DEPRECATED": set(),
}
_BINDABLE_STATUSES = {
    "CAPABILITY_COMPATIBLE",
    "DRIVER_IMPLEMENTED",
    "HOST_CONFORMANT",
    "TARGET_BUILD_VERIFIED",
    "SIMULATOR_VERIFIED",
}


class ProfileRegistry:
    """Local-first profile lifecycle API backed by immutable SQLite revisions."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        schema_dir: str | Path | None = None,
        clock: Callable[[], float | datetime] = time.time,
        compatibility_check: Callable[[Mapping[str, Any], Mapping[str, Any]], bool] | None = None,
    ) -> None:
        self.store = SQLiteProfileStore(db_path)
        self._schema = _ProfileSchemaValidator(schema_dir)
        self._clock = clock
        self._compatibility_check = compatibility_check

    def _now(self) -> str:
        value = self._clock()
        if isinstance(value, datetime):
            if value.tzinfo is None:
                raise ProfileRegistryError("registry clock must return a timezone-aware datetime")
            instant = value.astimezone(timezone.utc)
        else:
            instant = datetime.fromtimestamp(float(value), timezone.utc)
        return instant.isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _actor(actor_id: str) -> str:
        if not isinstance(actor_id, str) or _ACTOR_RE.fullmatch(actor_id) is None:
            raise ProfileValidationError("actor_id must be an opaque non-personal identifier")
        return actor_id

    @staticmethod
    def _tenant_id(tenant_id: str) -> str:
        if not isinstance(tenant_id, str) or _ACTOR_RE.fullmatch(tenant_id) is None:
            raise ProfileValidationError("tenant_id must be an opaque stable identifier")
        return tenant_id

    @staticmethod
    def _profile_id(profile_id: str) -> str:
        if not isinstance(profile_id, str) or _PROFILE_ID_RE.fullmatch(profile_id) is None:
            raise ProfileValidationError("profile_id must be a lowercase stable identifier")
        return profile_id

    @staticmethod
    def _assert_sha256(value: str, field: str) -> str:
        if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
            raise ProfileValidationError(f"{field} must be a lowercase SHA-256 digest")
        return value

    @staticmethod
    def _assert_privacy_safe(value: Any, path: str = "$") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
                if any(part in normalized for part in _FORBIDDEN_KEY_PARTS):
                    raise ProfileValidationError(f"{path}.{key} is outside the profile data boundary")
                ProfileRegistry._assert_privacy_safe(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                ProfileRegistry._assert_privacy_safe(child, f"{path}[{index}]")
        elif isinstance(value, str):
            if (
                _EMAIL_RE.search(value)
                or _PRIVATE_KEY_RE.search(value)
                or _BEARER_RE.search(value)
            ):
                raise ProfileValidationError(f"{path} contains personal or secret material")

    def _prepare(self, profile: Mapping[str, Any]) -> tuple[dict[str, Any], str, str]:
        candidate = _json_copy(profile)
        self._assert_privacy_safe(candidate)
        self._profile_id(candidate.get("profile_id"))
        schema_sha256 = self._schema.validate(candidate)
        canonical = _canonical_json(candidate)
        return candidate, canonical, schema_sha256

    def _from_row(self, row: dict[str, Any]) -> ProfileRevision:
        return ProfileRevision(
            profile=json.loads(row["canonical_json"]),
            revision=int(row["revision"]),
            sha256=row["sha256"],
            schema_sha256=row["schema_sha256"],
            status=row["status"],
            created_at=row["created_at"],
            created_by=row["created_by"],
            parent_profile_id=row["parent_profile_id"],
            parent_revision=row["parent_revision"],
            parent_sha256=row["parent_sha256"],
            tenant_id=row.get("tenant_id", "local"),
        )

    def _create(
        self,
        profile: Mapping[str, Any],
        *,
        actor_id: str,
        tenant_id: str = "local",
        parent_profile_id: str | None = None,
        parent_revision: int | None = None,
        parent_sha256: str | None = None,
    ) -> ProfileRevision:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        candidate, canonical, schema_sha256 = self._prepare(profile)
        if candidate.get("revision") != 1:
            raise ProfileValidationError("a new profile must begin at revision 1")
        if candidate.get("status") != "DRAFT":
            raise ProfileStateError("a new or imported profile must begin in DRAFT")
        if candidate.get("provenance", {}).get("created_by") != actor:
            raise ProfileValidationError("profile provenance.created_by must match actor_id")
        digest = _sha256(canonical)
        try:
            row = self.store.create_profile(
                profile_id=candidate["profile_id"],
                revision=1,
                sha256=digest,
                schema_sha256=schema_sha256,
                canonical_json=canonical,
                status="DRAFT",
                actor_id=actor,
                now=self._now(),
                tenant_id=tenant,
                parent_profile_id=parent_profile_id,
                parent_revision=parent_revision,
                parent_sha256=parent_sha256,
            )
        except (ProfileStoreConflict, sqlite3.IntegrityError) as exc:
            raise ProfileConflictError(str(exc)) from exc
        return self._from_row(row)

    def create(
        self,
        profile: Mapping[str, Any],
        *,
        actor_id: str,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        """Create a new DRAFT profile at immutable revision 1 for one tenant."""
        return self._create(profile, actor_id=actor_id, tenant_id=tenant_id)

    def get(
        self,
        profile_id: str,
        revision: int | None = None,
        *,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        profile_id = self._profile_id(profile_id)
        tenant = self._tenant_id(tenant_id)
        row = self.store.get_revision(profile_id, revision, tenant_id=tenant)
        if row is None:
            label = "current revision" if revision is None else f"revision {revision}"
            raise ProfileNotFoundError(f"profile {profile_id} {label} was not found")
        return self._from_row(row)

    def list_revisions(
        self, profile_id: str, *, tenant_id: str = "local",
    ) -> list[ProfileRevision]:
        profile_id = self._profile_id(profile_id)
        tenant = self._tenant_id(tenant_id)
        rows = self.store.list_revisions(profile_id, tenant_id=tenant)
        if not rows:
            raise ProfileNotFoundError(f"profile not found: {profile_id}")
        return [self._from_row(row) for row in rows]

    def list_profiles(
        self, *, tenant_id: str = "local", include_deprecated: bool = False,
    ) -> list[dict[str, Any]]:
        tenant = self._tenant_id(tenant_id)
        return self.store.list_profiles(tenant_id=tenant, include_deprecated=include_deprecated)

    def select_profile(
        self,
        profile_id: str,
        *,
        minimum_status: str = "SCHEMA_VALID",
        tenant_id: str = "local",
    ) -> ProfileRevision:
        if minimum_status not in _STATUS_ORDER or minimum_status == "DEPRECATED":
            raise ProfileValidationError("minimum_status is not a selectable lifecycle state")
        current = self.get(profile_id, tenant_id=tenant_id)
        if current.status == "DEPRECATED":
            raise ProfileStateError("deprecated profiles cannot be selected")
        if _STATUS_ORDER[current.status] < _STATUS_ORDER[minimum_status]:
            raise ProfileStateError(
                f"profile status {current.status} is below required {minimum_status}"
            )
        return current

    def update(
        self,
        profile: Mapping[str, Any],
        *,
        expected_revision: int,
        expected_sha256: str,
        actor_id: str,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        self._assert_sha256(expected_sha256, "expected_sha256")
        candidate = _json_copy(profile)
        profile_id = self._profile_id(candidate.get("profile_id"))
        if type(expected_revision) is not int or expected_revision < 1:
            raise ProfileValidationError("expected_revision must be a positive integer")
        if candidate.get("revision") != expected_revision:
            raise ProfileConflictError("profile payload revision does not match expected_revision")

        current = self.get(profile_id, tenant_id=tenant)
        if current.revision != expected_revision or current.sha256 != expected_sha256:
            raise ProfileConflictError("profile changed since the caller's read")
        if current.status == "DEPRECATED":
            raise ProfileStateError("deprecated profiles are immutable; clone to continue")
        provenance = candidate.get("provenance")
        if (
            not isinstance(provenance, dict)
            or provenance.get("created_by") != current.profile["provenance"]["created_by"]
        ):
            raise ProfileStateError("profile provenance.created_by is immutable")
        next_status = candidate.get("status")
        if next_status != current.status and next_status not in _ALLOWED_TRANSITIONS[current.status]:
            raise ProfileStateError(
                f"invalid profile lifecycle transition: {current.status} -> {next_status}"
            )

        candidate["revision"] = expected_revision + 1
        self._assert_privacy_safe(candidate)
        schema_sha256 = self._schema.validate(candidate)
        canonical = _canonical_json(candidate)
        digest = _sha256(canonical)
        try:
            row = self.store.append_revision(
                profile_id=profile_id,
                expected_revision=expected_revision,
                expected_sha256=expected_sha256,
                revision=expected_revision + 1,
                sha256=digest,
                schema_sha256=schema_sha256,
                canonical_json=canonical,
                status=next_status,
                actor_id=actor,
                now=self._now(),
                tenant_id=tenant,
            )
        except ProfileStoreConflict as exc:
            raise ProfileConflictError(str(exc)) from exc
        except ProfileStoreNotFound as exc:
            raise ProfileNotFoundError(str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise ProfileConflictError(str(exc)) from exc
        return self._from_row(row)

    def deprecate(
        self,
        profile_id: str,
        *,
        expected_revision: int,
        expected_sha256: str,
        actor_id: str,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        self._assert_sha256(expected_sha256, "expected_sha256")
        if type(expected_revision) is not int or expected_revision < 1:
            raise ProfileValidationError("expected_revision must be a positive integer")
        current = self.get(profile_id, tenant_id=tenant_id)
        if current.revision != expected_revision or current.sha256 != expected_sha256:
            raise ProfileConflictError("profile changed since the caller's read")
        if current.status == "DEPRECATED":
            return current
        candidate = dict(current.profile)
        candidate["status"] = "DEPRECATED"
        return self.update(
            candidate,
            expected_revision=expected_revision,
            expected_sha256=expected_sha256,
            actor_id=actor_id,
            tenant_id=tenant_id,
        )

    def clone(
        self,
        source_profile_id: str,
        *,
        new_profile_id: str,
        actor_id: str,
        source_revision: int | None = None,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        source = self.get(source_profile_id, source_revision, tenant_id=tenant)
        new_id = self._profile_id(new_profile_id)
        candidate = _json_copy(source.profile)
        candidate["profile_id"] = new_id
        candidate["revision"] = 1
        candidate["status"] = "DRAFT"
        provenance = candidate["provenance"]
        provenance["created_by"] = actor
        provenance.pop("reviewed_by", None)
        provenance.pop("reviewed_at", None)
        sources = list(provenance.get("sources", []))
        sources.append(
            {
                "uri": f"urn:profile-registry:clone:{source.profile['profile_id']}:{source.revision}",
                "revision": source.sha256,
            }
        )
        provenance["sources"] = sources
        return self._create(
            candidate,
            actor_id=actor,
            tenant_id=tenant,
            parent_profile_id=source.profile["profile_id"],
            parent_revision=source.revision,
            parent_sha256=source.sha256,
        )

    def export_profile(
        self,
        profile_id: str,
        *,
        revision: int | None = None,
        tenant_id: str = "local",
    ) -> str:
        record = self.get(profile_id, revision, tenant_id=tenant_id)
        bundle = {
            "format_version": 1,
            "profile": record.profile,
            "sha256": record.sha256,
            "schema_sha256": record.schema_sha256,
        }
        return _canonical_json(bundle)

    def import_profile(
        self,
        payload: str | bytes | Mapping[str, Any],
        *,
        actor_id: str,
        new_profile_id: str | None = None,
        tenant_id: str = "local",
    ) -> ProfileRevision:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        if isinstance(payload, Mapping):
            parsed = _json_copy(payload)
            if len(_canonical_json(parsed).encode("utf-8")) > 1_000_000:
                raise ProfileValidationError("profile import must be under 1 MB")
        else:
            try:
                raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
                if not isinstance(raw, str) or len(raw.encode("utf-8")) > 1_000_000:
                    raise ProfileValidationError("profile import must be UTF-8 JSON under 1 MB")
                parsed = json.loads(
                    raw,
                    object_pairs_hook=_unique_object,
                    parse_constant=_reject_json_constant,
                )
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
                if isinstance(exc, ProfileValidationError):
                    raise
                raise ProfileValidationError("profile import is not valid UTF-8 JSON") from exc
            if not isinstance(parsed, dict):
                raise ProfileValidationError("profile import must contain a JSON object")

        if "format_version" in parsed:
            if parsed.get("format_version") != 1 or not isinstance(parsed.get("profile"), dict):
                raise ProfileValidationError("unsupported profile export bundle")
            candidate = _json_copy(parsed["profile"])
            supplied_digest = parsed.get("sha256")
            if supplied_digest is not None and supplied_digest != _sha256(_canonical_json(candidate)):
                raise ProfileValidationError("profile export content hash does not match")
            supplied_schema = parsed.get("schema_sha256")
            if supplied_schema is not None:
                self._assert_sha256(supplied_schema, "schema_sha256")
                if supplied_schema != self._schema.schema_sha256:
                    raise ProfileValidationError(
                        "profile export schema hash differs; explicit migration is required"
                    )
        else:
            candidate = _json_copy(parsed)

        source_digest = _sha256(_canonical_json(candidate))
        if new_profile_id is not None:
            candidate["profile_id"] = self._profile_id(new_profile_id)
        candidate["revision"] = 1
        candidate["status"] = "DRAFT"
        provenance = candidate.get("provenance")
        if not isinstance(provenance, dict):
            raise ProfileValidationError("imported profile provenance is required")
        provenance["created_by"] = actor
        provenance.pop("reviewed_by", None)
        provenance.pop("reviewed_at", None)
        sources = list(provenance.get("sources", []))
        sources.append(
            {
                "uri": f"urn:profile-registry:import:{source_digest}",
                "revision": source_digest,
            }
        )
        provenance["sources"] = sources
        return self._create(candidate, actor_id=actor, tenant_id=tenant)

    def bind_device(
        self,
        device_id: str,
        profile_id: str,
        *,
        revision: int,
        profile_sha256: str,
        device_instance_id: str,
        profile_device_id: str,
        assembly_id: str,
        hardware_instance: Mapping[str, Any],
        compatibility_report: Mapping[str, Any],
        actor_id: str,
        expected_binding_sha256: str | None = None,
        tenant_id: str = "local",
    ) -> DeviceBinding:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        if not isinstance(device_id, str) or _DEVICE_ID_RE.fullmatch(device_id) is None:
            raise ProfileValidationError("device_id must be an opaque stable identifier")
        self._assert_sha256(profile_sha256, "profile_sha256")
        if expected_binding_sha256 is not None:
            self._assert_sha256(expected_binding_sha256, "expected_binding_sha256")
        if type(revision) is not int or revision < 1:
            raise ProfileValidationError("revision must be a positive integer")
        for field, value in (
            ("device_instance_id", device_instance_id),
            ("profile_device_id", profile_device_id),
            ("assembly_id", assembly_id),
        ):
            if not isinstance(value, str) or _DEVICE_ID_RE.fullmatch(value) is None:
                raise ProfileValidationError(f"{field} must be an opaque stable identifier")
        if self._compatibility_check is None:
            raise ProfileStateError("a trusted compatibility verifier is required for device binding")

        record = self.get(profile_id, revision, tenant_id=tenant)
        if record.sha256 != profile_sha256:
            raise ProfileConflictError("profile hash does not match the selected revision")
        if record.status not in _BINDABLE_STATUSES:
            raise ProfileStateError("profile must be capability-compatible before device binding")

        instance = self._schema.validate_hardware_instance(hardware_instance)
        if instance.get("lifecycle_state") not in {"ENROLLED", "ACTIVE"}:
            raise ProfileStateError("hardware instance must be enrolled or active before binding")
        profile_ref = instance.get("profile_ref", {})
        if (
            profile_ref.get("profile_id") != profile_id
            or profile_ref.get("revision") != revision
            or profile_ref.get("sha256") != profile_sha256
        ):
            raise ProfileStateError("hardware instance does not reference the exact immutable profile revision")
        assembly = instance.get("physical_identity", {}).get("assembly_id", {})
        if assembly.get("state") != "KNOWN" or assembly.get("value") != assembly_id:
            raise ProfileStateError("hardware instance does not attest the requested known assembly")
        instance_matches = [
            item
            for item in instance.get("device_instances", [])
            if item.get("instance_id") == device_instance_id
            and item.get("descriptor_id") == profile_device_id
            and item.get("installed") is True
        ]
        if len(instance_matches) != 1:
            raise ProfileStateError("hardware instance must contain exactly one installed matching device instance")
        profile_matches = [
            item
            for item in record.profile.get("devices", [])
            if item.get("device_id") == profile_device_id
        ]
        if len(profile_matches) != 1:
            raise ProfileStateError("profile revision must contain exactly one matching device descriptor")

        report = _json_copy(compatibility_report)
        self._assert_privacy_safe(report)
        if (
            report.get("status") != "COMPATIBLE"
            or report.get("profile_id") != profile_id
            or report.get("revision") != revision
            or report.get("profile_sha256") != profile_sha256
            or not isinstance(report.get("resolver_id"), str)
            or not report["resolver_id"]
        ):
            raise ProfileStateError("compatibility report does not attest the selected profile revision")
        if not self._compatibility_check(record.profile, report):
            raise ProfileStateError("trusted compatibility verifier rejected the device association")

        report_sha256 = _sha256(_canonical_json(report))
        now = self._now()
        binding_body = {
            "tenant_id": tenant,
            "device_id": device_id,
            "device_instance_id": device_instance_id,
            "profile_device_id": profile_device_id,
            "assembly_id": assembly_id,
            "profile_id": profile_id,
            "revision": revision,
            "profile_sha256": profile_sha256,
            "compatibility_report_sha256": report_sha256,
            "state": "ACTIVE",
            "bound_at": now,
            "bound_by": actor,
        }
        binding_sha256 = _sha256(_canonical_json(binding_body))
        try:
            row = self.store.bind_device(
                device_id=device_id,
                device_instance_id=device_instance_id,
                profile_device_id=profile_device_id,
                assembly_id=assembly_id,
                profile_id=profile_id,
                revision=revision,
                profile_sha256=profile_sha256,
                compatibility_report_sha256=report_sha256,
                binding_sha256=binding_sha256,
                actor_id=actor,
                now=now,
                expected_binding_sha256=expected_binding_sha256,
                tenant_id=tenant,
            )
        except ProfileStoreConflict as exc:
            raise ProfileConflictError(str(exc)) from exc
        except ProfileStoreNotFound as exc:
            raise ProfileNotFoundError(str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise ProfileConflictError(str(exc)) from exc
        return DeviceBinding(**row)

    def get_device_binding(
        self, device_id: str, *, tenant_id: str = "local",
    ) -> DeviceBinding | None:
        if not isinstance(device_id, str) or _DEVICE_ID_RE.fullmatch(device_id) is None:
            raise ProfileValidationError("device_id must be an opaque stable identifier")
        tenant = self._tenant_id(tenant_id)
        row = self.store.get_device_binding(device_id, tenant_id=tenant)
        return DeviceBinding(**row) if row is not None else None

    def retire_device_binding(
        self,
        device_id: str,
        *,
        expected_binding_sha256: str,
        actor_id: str,
        tenant_id: str = "local",
    ) -> DeviceBinding:
        actor = self._actor(actor_id)
        tenant = self._tenant_id(tenant_id)
        self._assert_sha256(expected_binding_sha256, "expected_binding_sha256")
        if not isinstance(device_id, str) or _DEVICE_ID_RE.fullmatch(device_id) is None:
            raise ProfileValidationError("device_id must be an opaque stable identifier")
        try:
            row = self.store.retire_device_binding(
                device_id=device_id,
                expected_binding_sha256=expected_binding_sha256,
                actor_id=actor,
                now=self._now(),
                tenant_id=tenant,
            )
        except ProfileStoreConflict as exc:
            raise ProfileConflictError(str(exc)) from exc
        except ProfileStoreNotFound as exc:
            raise ProfileNotFoundError(str(exc)) from exc
        return DeviceBinding(**row)

    def list_audit(
        self, *, tenant_id: str = "local", limit: int = 100,
    ) -> list[dict[str, Any]]:
        tenant = self._tenant_id(tenant_id)
        return self.store.list_audit(tenant_id=tenant, limit=limit)
