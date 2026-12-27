"""Tenant-scoped local feature flags, append-only audit, and firmware snapshots."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable

SCHEMA_VERSION = 1
FLAG_CLASSES = frozenset({"OPTIONAL_UI", "NON_SAFETY_OPERATIONAL", "FIRMWARE_CAPABILITY"})
_PREFIX_CLASS = {"ui": "OPTIONAL_UI", "ops": "NON_SAFETY_OPERATIONAL", "firmware": "FIRMWARE_CAPABILITY"}
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_FLAG_ID = re.compile(r"^(ui|ops|firmware)\.[a-z][a-z0-9_.-]{0,62}$")
_PROTECTED = frozenset({
    "safety", "alert", "alerts", "fall", "watchdog", "brownout", "power",
    "privacy", "identity", "auth", "authentication", "authorization", "crypto",
    "encryption", "secure", "boot", "verification", "firmware", "emergency",
    "retention", "login", "credential", "credentials", "permission", "permissions",
})


class FeatureFlagValidationError(ValueError):
    """A flag, rule, actor, or snapshot violates the local contract."""


class FeatureFlagAuthorizationError(PermissionError):
    """The caller's explicit authorization adapter denied an operation."""


class FeatureFlagConflictError(RuntimeError):
    """A flag changed since the caller read its current revision."""


class FeatureFlagIntegrityError(RuntimeError):
    """The local append-only audit chain is inconsistent."""


class FeatureFlagNotFoundError(LookupError):
    """A requested flag does not exist."""


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) or value == "*":
        raise FeatureFlagValidationError(f"{field} must be a bounded, non-wildcard identifier")
    return value


def _flag_id(value: str, flag_class: str) -> str:
    if not isinstance(value, str) or not _FLAG_ID.fullmatch(value):
        raise FeatureFlagValidationError("flag_id must use ui.*, ops.*, or firmware.*")
    if _PREFIX_CLASS[value.split(".", 1)[0]] != flag_class or flag_class not in FLAG_CLASSES:
        raise FeatureFlagValidationError("flag_id prefix and flag_class do not match")
    tokens = set(re.split(r"[._-]+", value.split(".", 1)[1]))
    if tokens & _PROTECTED:
        raise FeatureFlagValidationError("safety, security, privacy, and emergency controls cannot be feature-flagged")
    return value


def _reason(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(ord(c) < 32 for c in value):
        raise FeatureFlagValidationError("reason must be non-empty, single-line, and at most 256 characters")
    return value.strip()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class FeatureFlagScope:
    tenant_id: str
    site_id: str | None = None
    device_id: str | None = None
    profile_id: str | None = None

    def __post_init__(self) -> None:
        _identifier(self.tenant_id, "tenant_id")
        for field in ("site_id", "device_id", "profile_id"):
            value = getattr(self, field)
            if value is not None:
                _identifier(value, field)

    def to_dict(self) -> dict[str, str]:
        result = {"tenant_id": self.tenant_id}
        for field in ("site_id", "device_id", "profile_id"):
            value = getattr(self, field)
            if value is not None:
                result[field] = value
        return result

    @classmethod
    def from_dict(cls, value: Any) -> "FeatureFlagScope":
        allowed = {"tenant_id", "site_id", "device_id", "profile_id"}
        if not isinstance(value, dict) or set(value) - allowed or "tenant_id" not in value:
            raise FeatureFlagValidationError("scope must contain tenant_id and no unknown fields")
        return cls(value["tenant_id"], value.get("site_id"), value.get("device_id"), value.get("profile_id"))

    def matches(self, context: "FeatureFlagScope") -> bool:
        return self.tenant_id == context.tenant_id and all(
            getattr(self, key) is None or getattr(self, key) == getattr(context, key)
            for key in ("site_id", "device_id", "profile_id")
        )

    def specificity(self) -> tuple[int, int, int]:
        # Device-specific rules override profile-wide rules, then site and tenant rules.
        return (int(self.device_id is not None), int(self.profile_id is not None), int(self.site_id is not None))


@dataclass(frozen=True)
class FeatureFlagActor:
    actor_id: str
    actor_role: str
    tenant_id: str
    purposes: frozenset[str]
    site_ids: frozenset[str] = frozenset()
    device_ids: frozenset[str] = frozenset()
    profile_ids: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        _identifier(self.actor_id, "actor_id")
        _identifier(self.actor_role, "actor_role")
        _identifier(self.tenant_id, "tenant_id")
        for field in ("purposes", "site_ids", "device_ids", "profile_ids"):
            raw_values = getattr(self, field)
            if isinstance(raw_values, (str, bytes)) or not isinstance(raw_values, (set, frozenset, list, tuple)):
                raise FeatureFlagValidationError(f"{field} must be a collection of identifiers")
            values = frozenset(raw_values)
            for value in values:
                _identifier(value, field)
            object.__setattr__(self, field, values)

    def permits(self, scope: FeatureFlagScope) -> bool:
        return (
            self.tenant_id == scope.tenant_id
            and (scope.site_id is None or scope.site_id in self.site_ids)
            and (scope.device_id is None or scope.device_id in self.device_ids)
            and (scope.profile_id is None or scope.profile_id in self.profile_ids)
        )


@dataclass(frozen=True)
class FeatureFlagRule:
    scope: FeatureFlagScope
    enabled: bool

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise FeatureFlagValidationError("rule.enabled must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {"scope": self.scope.to_dict(), "enabled": self.enabled}

    @classmethod
    def from_dict(cls, value: Any) -> "FeatureFlagRule":
        if not isinstance(value, dict) or set(value) != {"scope", "enabled"}:
            raise FeatureFlagValidationError("rule must contain exactly scope and enabled")
        return cls(FeatureFlagScope.from_dict(value["scope"]), value["enabled"])


@dataclass(frozen=True)
class FeatureFlagDefinition:
    flag_id: str
    owner_tenant_id: str
    flag_class: str
    description: str
    revision: int
    created_at: float
    updated_at: float
    rules: tuple[FeatureFlagRule, ...]

    def __post_init__(self) -> None:
        _flag_id(self.flag_id, self.flag_class)
        _identifier(self.owner_tenant_id, "owner_tenant_id")
        if not isinstance(self.description, str) or not self.description.strip() or len(self.description) > 256:
            raise FeatureFlagValidationError("description must contain 1..256 characters")
        if type(self.revision) is not int or self.revision < 1:
            raise FeatureFlagValidationError("revision must be a positive integer")
        if type(self.created_at) not in (int, float) or self.created_at < 0:
            raise FeatureFlagValidationError("created_at must be a non-negative timestamp")
        if type(self.updated_at) not in (int, float) or self.updated_at < self.created_at:
            raise FeatureFlagValidationError("updated_at must not precede created_at")
        keys = set()
        for rule in self.rules:
            if not isinstance(rule, FeatureFlagRule) or rule.scope.tenant_id != self.owner_tenant_id:
                raise FeatureFlagValidationError("every rule must be scoped to the flag owner tenant")
            key = (rule.scope.tenant_id, rule.scope.site_id, rule.scope.device_id, rule.scope.profile_id)
            if key in keys:
                raise FeatureFlagValidationError("duplicate rule scope")
            keys.add(key)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION, "flag_id": self.flag_id,
            "owner_tenant_id": self.owner_tenant_id, "flag_class": self.flag_class,
            "description": self.description, "revision": self.revision,
            "created_at": float(self.created_at), "updated_at": float(self.updated_at),
            "rules": [rule.to_dict() for rule in self.rules],
        }

    @classmethod
    def from_dict(cls, value: Any) -> "FeatureFlagDefinition":
        expected = {
            "schema_version", "flag_id", "owner_tenant_id", "flag_class", "description",
            "revision", "created_at", "updated_at", "rules",
        }
        if not isinstance(value, dict) or set(value) != expected or type(value.get("schema_version")) is not int or value["schema_version"] != SCHEMA_VERSION:
            raise FeatureFlagValidationError("feature flag definition has unsupported schema or fields")
        if not isinstance(value["rules"], list) or len(value["rules"]) > 1024:
            raise FeatureFlagValidationError("rules must be a bounded array")
        return cls(
            value["flag_id"], value["owner_tenant_id"], value["flag_class"],
            value["description"], value["revision"], value["created_at"],
            value["updated_at"], tuple(FeatureFlagRule.from_dict(item) for item in value["rules"]),
        )


@dataclass(frozen=True)
class FeatureFlagDecision:
    flag_id: str
    enabled: bool
    reason: str
    revision: int
    matched_scope: dict[str, str] | None = None


class FeatureFlagRegistry:
    """SQLite source of truth with append-only, hash-chained revision events."""

    def __init__(self, path: str | Path, *, clock=time.time) -> None:
        self.path = str(path)
        self.clock = clock
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA busy_timeout = 5000")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS feature_flags (
                flag_id TEXT PRIMARY KEY,
                owner_tenant_id TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK (revision >= 1),
                current_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feature_flag_changes (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                flag_id TEXT NOT NULL REFERENCES feature_flags(flag_id),
                revision INTEGER NOT NULL CHECK (revision >= 1),
                action TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                before_json TEXT,
                after_json TEXT NOT NULL,
                occurred_at REAL NOT NULL,
                previous_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL,
                UNIQUE(flag_id, revision)
            );
            CREATE INDEX IF NOT EXISTS feature_flag_changes_flag_revision
                ON feature_flag_changes(flag_id, revision);
            CREATE TRIGGER IF NOT EXISTS feature_flag_changes_no_update
                BEFORE UPDATE ON feature_flag_changes
                BEGIN SELECT RAISE(ABORT, 'feature flag audit history is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS feature_flag_changes_no_delete
                BEFORE DELETE ON feature_flag_changes
                BEGIN SELECT RAISE(ABORT, 'feature flag audit history is append-only'); END;
            """
        )

    def _now(self) -> float:
        value = float(self.clock())
        if not math.isfinite(value) or value < 0:
            raise FeatureFlagValidationError("clock must return a finite non-negative timestamp")
        return value

    def _append_change(self, definition, actor, action, reason, before_json, after_json, occurred_at) -> None:
        row = self._db.execute(
            "SELECT event_hash FROM feature_flag_changes ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        previous_hash = row["event_hash"] if row else "0" * 64
        event = {
            "flag_id": definition.flag_id, "revision": definition.revision, "action": action,
            "actor_id": actor.actor_id, "actor_role": actor.actor_role, "tenant_id": actor.tenant_id,
            "reason": reason, "before_json": before_json, "after_json": after_json,
            "occurred_at": occurred_at, "previous_hash": previous_hash,
        }
        event_hash = hashlib.sha256(canonical_json(event).encode("utf-8")).hexdigest()
        self._db.execute(
            """INSERT INTO feature_flag_changes (
                flag_id, revision, action, actor_id, actor_role, tenant_id, reason,
                before_json, after_json, occurred_at, previous_hash, event_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                definition.flag_id, definition.revision, action, actor.actor_id, actor.actor_role,
                actor.tenant_id, reason, before_json, after_json, occurred_at, previous_hash, event_hash,
            ),
        )

    def create_flag(self, definition, *, actor, reason) -> FeatureFlagDefinition:
        reason = _reason(reason)
        if definition.revision != 1 or definition.rules or actor.tenant_id != definition.owner_tenant_id:
            raise FeatureFlagValidationError("new flags start disabled at revision 1 in the actor tenant")
        now = self._now()
        saved = replace(definition, created_at=now, updated_at=now)
        after_json = canonical_json(saved.to_dict())
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                if self._db.execute("SELECT 1 FROM feature_flags WHERE flag_id=?", (saved.flag_id,)).fetchone():
                    raise FeatureFlagConflictError("feature flag already exists")
                self._db.execute(
                    "INSERT INTO feature_flags VALUES (?, ?, ?, ?)",
                    (saved.flag_id, saved.owner_tenant_id, saved.revision, after_json),
                )
                self._append_change(saved, actor, "CREATE", reason, None, after_json, now)
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return saved

    def replace_rules(self, flag_id, rules, *, actor, reason, expected_revision) -> FeatureFlagDefinition:
        reason = _reason(reason)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT current_json, revision FROM feature_flags WHERE flag_id=?", (flag_id,)
                ).fetchone()
                if row is None:
                    raise FeatureFlagNotFoundError(flag_id)
                if int(row["revision"]) != expected_revision:
                    raise FeatureFlagConflictError("feature flag revision changed; reload before retrying")
                before_json = row["current_json"]
                current = FeatureFlagDefinition.from_dict(json.loads(before_json))
                if actor.tenant_id != current.owner_tenant_id:
                    raise FeatureFlagAuthorizationError("cross-tenant mutation is denied")
                saved = replace(
                    current, revision=current.revision + 1, updated_at=self._now(), rules=tuple(rules)
                )
                after_json = canonical_json(saved.to_dict())
                changed = self._db.execute(
                    "UPDATE feature_flags SET revision=?, current_json=? WHERE flag_id=? AND revision=?",
                    (saved.revision, after_json, flag_id, expected_revision),
                )
                if changed.rowcount != 1:
                    raise FeatureFlagConflictError("feature flag revision changed during update")
                self._append_change(
                    saved, actor, "SET_RULES", reason, before_json, after_json, saved.updated_at
                )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return saved

    def get_flag(self, flag_id: str) -> FeatureFlagDefinition | None:
        with self._lock:
            row = self._db.execute("SELECT current_json FROM feature_flags WHERE flag_id=?", (flag_id,)).fetchone()
        return FeatureFlagDefinition.from_dict(json.loads(row["current_json"])) if row else None

    def list_flags(self, tenant_id: str, *, flag_class: str | None = None) -> list[FeatureFlagDefinition]:
        with self._lock:
            rows = self._db.execute(
                "SELECT current_json FROM feature_flags WHERE owner_tenant_id=? ORDER BY flag_id",
                (tenant_id,),
            ).fetchall()
        values = [FeatureFlagDefinition.from_dict(json.loads(row["current_json"])) for row in rows]
        return [item for item in values if flag_class is None or item.flag_class == flag_class]

    def verify_audit_chain(self) -> bool:
        with self._lock:
            rows = self._db.execute("SELECT * FROM feature_flag_changes ORDER BY sequence").fetchall()
        previous_hash = "0" * 64
        for row in rows:
            event = {
                "flag_id": row["flag_id"], "revision": int(row["revision"]), "action": row["action"],
                "actor_id": row["actor_id"], "actor_role": row["actor_role"], "tenant_id": row["tenant_id"],
                "reason": row["reason"], "before_json": row["before_json"], "after_json": row["after_json"],
                "occurred_at": float(row["occurred_at"]), "previous_hash": previous_hash,
            }
            expected = hashlib.sha256(canonical_json(event).encode("utf-8")).hexdigest()
            if row["previous_hash"] != previous_hash or not hmac.compare_digest(row["event_hash"], expected):
                return False
            previous_hash = row["event_hash"]
        return True

    def history(self, flag_id: str) -> list[dict[str, Any]]:
        if not self.verify_audit_chain():
            raise FeatureFlagIntegrityError("feature flag audit hash chain verification failed")
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM feature_flag_changes WHERE flag_id=? ORDER BY revision", (flag_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def replay(self, flag_id: str, revision: int) -> FeatureFlagDefinition | None:
        if type(revision) is not int or revision < 1:
            raise FeatureFlagValidationError("replay revision must be a positive integer")
        if not self.verify_audit_chain():
            raise FeatureFlagIntegrityError("feature flag audit hash chain verification failed")
        with self._lock:
            row = self._db.execute(
                "SELECT after_json FROM feature_flag_changes WHERE flag_id=? AND revision=?",
                (flag_id, revision),
            ).fetchone()
        return FeatureFlagDefinition.from_dict(json.loads(row["after_json"])) if row else None

    def latest_sequence(self) -> int:
        """Return the global append-only audit sequence used by exported snapshots."""
        with self._lock:
            row = self._db.execute("SELECT COALESCE(MAX(sequence), 0) AS latest FROM feature_flag_changes").fetchone()
        return int(row["latest"])

    def integrity_check(self) -> str:
        with self._lock:
            return str(self._db.execute("PRAGMA integrity_check").fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._db.close()


Authorizer = Callable[[FeatureFlagActor, str, FeatureFlagScope], bool]


class FeatureFlagService:
    """Require a caller-owned authorization callback for every read and mutation."""

    def __init__(self, registry: FeatureFlagRegistry, *, authorizer: Authorizer) -> None:
        if not callable(authorizer):
            raise ValueError("an explicit authorization callback is required")
        self.registry = registry
        self.authorizer = authorizer

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        authorizer: Authorizer,
        clock: Callable[[], float] = time.time,
    ) -> "FeatureFlagService":
        """Open the supported public service facade; the registry stays internal."""
        registry = FeatureFlagRegistry(path, clock=clock)
        try:
            return cls(registry, authorizer=authorizer)
        except Exception:
            registry.close()
            raise

    def close(self) -> None:
        """Close the SQLite registry owned by this service."""
        self.registry.close()

    def __enter__(self) -> "FeatureFlagService":
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()

    def _authorize(self, actor: FeatureFlagActor, operation: str, scope: FeatureFlagScope) -> None:
        if not isinstance(actor, FeatureFlagActor) or not actor.permits(scope):
            raise FeatureFlagAuthorizationError("actor is outside the requested tenant/site/device/profile scope")
        try:
            allowed = self.authorizer(actor, operation, scope)
        except Exception as exc:
            raise FeatureFlagAuthorizationError("authorization adapter failed closed") from exc
        if allowed is not True:
            raise FeatureFlagAuthorizationError("feature flag operation was not authorized")

    def create_flag(self, actor, flag_id, flag_class, description, *, reason):
        if not isinstance(actor, FeatureFlagActor):
            raise FeatureFlagAuthorizationError("an authenticated feature-flag actor is required")
        _flag_id(flag_id, flag_class)
        scope = FeatureFlagScope(actor.tenant_id)
        self._authorize(actor, "create_flag", scope)
        definition = FeatureFlagDefinition(
            flag_id, actor.tenant_id, flag_class, description, 1, 0.0, 0.0, ()
        )
        return self.registry.create_flag(definition, actor=actor, reason=reason)

    def set_rule(self, actor, flag_id, scope, enabled, *, reason, expected_revision=None):
        if not isinstance(actor, FeatureFlagActor) or not isinstance(scope, FeatureFlagScope):
            raise FeatureFlagAuthorizationError("an authenticated actor and validated target scope are required")
        if type(enabled) is not bool:
            raise FeatureFlagValidationError("enabled must be a boolean")
        if scope.tenant_id != actor.tenant_id:
            raise FeatureFlagAuthorizationError("cross-tenant mutation is denied")
        self._authorize(actor, "set_rule", scope)
        current = self.registry.get_flag(flag_id)
        if current is None or current.owner_tenant_id != actor.tenant_id:
            raise FeatureFlagNotFoundError(flag_id)
        rules = list(current.rules)
        replacement = FeatureFlagRule(scope, enabled)
        for index, rule in enumerate(rules):
            if rule.scope == scope:
                rules[index] = replacement
                break
        else:
            rules.append(replacement)
        return self.registry.replace_rules(
            flag_id, tuple(rules), actor=actor, reason=reason,
            expected_revision=current.revision if expected_revision is None else expected_revision,
        )

    def _decision(self, flag_id, context, definition):
        if definition is None:
            return FeatureFlagDecision(flag_id, False, "UNKNOWN_FLAG", 0)
        if definition.owner_tenant_id != context.tenant_id:
            return FeatureFlagDecision(flag_id, False, "TENANT_MISMATCH", 0)
        matches = [rule for rule in definition.rules if rule.scope.matches(context)]
        if not matches:
            return FeatureFlagDecision(flag_id, False, "NO_MATCHING_RULE", definition.revision)
        best = max(rule.scope.specificity() for rule in matches)
        selected = [rule for rule in matches if rule.scope.specificity() == best]
        if len(selected) != 1:
            return FeatureFlagDecision(flag_id, False, "AMBIGUOUS_RULES", definition.revision)
        rule = selected[0]
        return FeatureFlagDecision(
            flag_id, rule.enabled, "MATCHED_ENABLED" if rule.enabled else "MATCHED_DISABLED",
            definition.revision, rule.scope.to_dict(),
        )

    def evaluate(self, actor, flag_id, context):
        if not isinstance(actor, FeatureFlagActor):
            raise FeatureFlagAuthorizationError("an authenticated feature-flag actor is required")
        if context is None:
            self._authorize(actor, "evaluate_flag", FeatureFlagScope(actor.tenant_id))
            return FeatureFlagDecision(flag_id, False, "MISSING_CONTEXT", 0)
        if isinstance(context, dict):
            try:
                context = FeatureFlagScope.from_dict(context)
            except FeatureFlagValidationError:
                self._authorize(actor, "evaluate_flag", FeatureFlagScope(actor.tenant_id))
                return FeatureFlagDecision(flag_id, False, "INVALID_CONTEXT", 0)
        if not isinstance(context, FeatureFlagScope):
            self._authorize(actor, "evaluate_flag", FeatureFlagScope(actor.tenant_id))
            return FeatureFlagDecision(flag_id, False, "INVALID_CONTEXT", 0)
        if actor.tenant_id != context.tenant_id:
            self._authorize(actor, "evaluate_flag", FeatureFlagScope(actor.tenant_id))
            return FeatureFlagDecision(flag_id, False, "TENANT_MISMATCH", 0)
        self._authorize(actor, "evaluate_flag", context)
        return self._decision(flag_id, context, self.registry.get_flag(flag_id))

    def list_flags(self, actor):
        if not isinstance(actor, FeatureFlagActor):
            raise FeatureFlagAuthorizationError("an authenticated feature-flag actor is required")
        scope = FeatureFlagScope(actor.tenant_id)
        self._authorize(actor, "list_flags", scope)
        return self.registry.list_flags(actor.tenant_id)

    def history(self, actor, flag_id):
        if not isinstance(actor, FeatureFlagActor):
            raise FeatureFlagAuthorizationError("an authenticated feature-flag actor is required")
        self._authorize(actor, "read_history", FeatureFlagScope(actor.tenant_id))
        definition = self.registry.get_flag(flag_id)
        if definition is None or definition.owner_tenant_id != actor.tenant_id:
            raise FeatureFlagNotFoundError(flag_id)
        return self.registry.history(flag_id)

    def replay(self, actor, flag_id, revision):
        if not isinstance(actor, FeatureFlagActor):
            raise FeatureFlagAuthorizationError("an authenticated feature-flag actor is required")
        self._authorize(actor, "replay_history", FeatureFlagScope(actor.tenant_id))
        definition = self.registry.get_flag(flag_id)
        if definition is None or definition.owner_tenant_id != actor.tenant_id:
            raise FeatureFlagNotFoundError(flag_id)
        if type(revision) is not int or revision > definition.revision:
            raise FeatureFlagValidationError("replay revision is outside the known history")
        return self.registry.replay(flag_id, revision)

    def firmware_snapshot(self, actor, target):
        if not isinstance(actor, FeatureFlagActor) or not isinstance(target, FeatureFlagScope):
            raise FeatureFlagAuthorizationError("an authenticated actor and validated device scope are required")
        if not all((target.site_id, target.device_id, target.profile_id)):
            raise FeatureFlagValidationError("firmware snapshots require exact site, device, and profile scope")
        self._authorize(actor, "export_firmware_snapshot", target)
        definitions = self.registry.list_flags(target.tenant_id, flag_class="FIRMWARE_CAPABILITY")
        flags = []
        for definition in definitions:
            decision = self._decision(definition.flag_id, target, definition)
            flags.append({
                "flag_id": definition.flag_id, "enabled": decision.enabled,
                "reason": decision.reason, "flag_revision": definition.revision,
            })
        payload = {
            "schema_version": 1, "snapshot_type": "FIRMWARE_DEVICE", "target": target.to_dict(),
            "registry_revision": self.registry.latest_sequence(),
            "flags": flags, "signature_status": "UNSIGNED", "delivery_status": "NOT_ATTEMPTED",
            "created_at": self.registry._now(),
        }
        digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
        return {**payload, "sha256": digest}


class FeatureFlagClient:
    """In-process client bound to one authenticated actor and evaluation scope."""

    def __init__(self, service: FeatureFlagService, actor: FeatureFlagActor, context: FeatureFlagScope) -> None:
        self.service, self.actor, self.context = service, actor, context

    def decision(self, flag_id: str) -> FeatureFlagDecision:
        return self.service.evaluate(self.actor, flag_id, self.context)

    def is_enabled(self, flag_id: str) -> bool:
        return self.decision(flag_id).enabled


def verify_firmware_snapshot(snapshot: Any) -> bool:
    required = {
        "schema_version", "snapshot_type", "target", "registry_revision", "flags",
        "signature_status", "delivery_status", "created_at", "sha256",
    }
    if not isinstance(snapshot, dict) or set(snapshot) != required:
        return False
    if type(snapshot["schema_version"]) is not int or snapshot["schema_version"] != 1:
        return False
    if snapshot["snapshot_type"] != "FIRMWARE_DEVICE" or snapshot["signature_status"] != "UNSIGNED":
        return False
    if snapshot["delivery_status"] != "NOT_ATTEMPTED" or type(snapshot["registry_revision"]) is not int or snapshot["registry_revision"] < 0:
        return False
    target = snapshot["target"]
    if not isinstance(target, dict) or set(target) != {"tenant_id", "site_id", "device_id", "profile_id"}:
        return False
    if not all(isinstance(target[key], str) and target[key] for key in ("site_id", "device_id", "profile_id")):
        return False
    try:
        FeatureFlagScope.from_dict(target)
    except FeatureFlagValidationError:
        return False
    if (
        not isinstance(snapshot["flags"], list) or len(snapshot["flags"]) > 1024
        or not isinstance(snapshot["sha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", snapshot["sha256"])
    ):
        return False
    if type(snapshot["created_at"]) not in (int, float) or not math.isfinite(snapshot["created_at"]) or snapshot["created_at"] < 0:
        return False
    seen_flag_ids = set()
    for item in snapshot["flags"]:
        if not isinstance(item, dict) or set(item) != {"flag_id", "enabled", "reason", "flag_revision"}:
            return False
        try:
            _flag_id(item["flag_id"], "FIRMWARE_CAPABILITY")
        except FeatureFlagValidationError:
            return False
        if type(item["enabled"]) is not bool or item["reason"] not in {"MATCHED_ENABLED", "MATCHED_DISABLED", "NO_MATCHING_RULE"}:
            return False
        if (
            type(item["flag_revision"]) is not int or item["flag_revision"] < 1
            or item["flag_revision"] > snapshot["registry_revision"]
            or (item["reason"] == "MATCHED_ENABLED" and item["enabled"] is not True)
            or (item["reason"] != "MATCHED_ENABLED" and item["enabled"] is not False)
        ):
            return False
        if item["flag_id"] in seen_flag_ids:
            return False
        seen_flag_ids.add(item["flag_id"])
    try:
        payload = {key: value for key, value in snapshot.items() if key != "sha256"}
        digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(snapshot["sha256"], digest)
