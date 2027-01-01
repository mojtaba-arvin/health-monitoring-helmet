from __future__ import annotations

import csv
import hashlib
import hmac
import json
import math
import re
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import urlparse

from gateway.consent.models import (
    ConsentPolicy,
    ConsentDecision,
    ConsentRecord,
)
from gateway.consent.registry import ConsentEnforcer, ConsentRegistry


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_CLASSIFICATIONS = frozenset({"synthetic", "deidentified", "human"})
_LINEAGE_STAGES = ("import", "transform", "experiment", "result")
_PARENT_STAGE = {"transform": "import", "experiment": "transform", "result": "experiment"}
_DIRECT_IDENTIFIER_FIELDS = frozenset({
    "name", "full_name", "first_name", "last_name", "email", "phone", "address",
    "date_of_birth", "dob", "patient_id", "worker_id", "employee_id",
    "participant_id", "subject_id", "national_id", "ssn", "medical_record_number",
    "mrn", "external_id", "identity",
})


class ResearchIsolationError(ValueError):
    """Research storage overlaps an operational storage boundary."""


class ResearchPolicyError(PermissionError):
    """A research action failed closed under the workspace policy."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or code)


@dataclass(frozen=True)
class ResearchPrincipal:
    user_id: str
    role: str
    dataset_ids: frozenset[str]
    purposes: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.user_id, str) or not _SAFE_ID.fullmatch(self.user_id) or "@" in self.user_id:
            raise ResearchPolicyError("INVALID_PRINCIPAL", "user_id must be an opaque non-email identifier")
        if self.role not in {"researcher", "data_steward", "privacy_officer", "auditor"}:
            raise ResearchPolicyError("INVALID_ROLE")
        if not self.dataset_ids or "*" in self.dataset_ids:
            raise ResearchPolicyError("EXPLICIT_DATASET_SCOPE_REQUIRED")
        if not self.purposes or "*" in self.purposes:
            raise ResearchPolicyError("EXPLICIT_PURPOSE_SCOPE_REQUIRED")
        if any(
            not isinstance(item, str) or not _SAFE_ID.fullmatch(item)
            for item in self.dataset_ids | self.purposes
        ):
            raise ResearchPolicyError("INVALID_SCOPE")


class ResearchAccessPolicy:
    """Independent, least-privilege research authorization; no operational bearer tokens."""

    ROLE_ACTIONS = {
        "researcher": frozenset({"read_dataset", "export_dataset", "run_experiment", "record_lineage", "read_lineage"}),
        "data_steward": frozenset({"register_dataset", "read_dataset", "manage_retention", "delete_dataset", "record_lineage", "read_lineage"}),
        "privacy_officer": frozenset({"read_dataset", "read_lineage", "record_consent", "revoke_consent"}),
        "auditor": frozenset({"read_dataset", "read_lineage", "read_access_audit"}),
    }

    def authorize(
        self,
        principal: ResearchPrincipal,
        *,
        action: str,
        dataset_id: str,
        purpose: str,
    ) -> None:
        if not isinstance(principal, ResearchPrincipal):
            raise ResearchPolicyError("AUTHENTICATED_RESEARCH_PRINCIPAL_REQUIRED")
        if action not in self.ROLE_ACTIONS.get(principal.role, frozenset()):
            raise ResearchPolicyError("ROLE_DENIED")
        if dataset_id not in principal.dataset_ids:
            raise ResearchPolicyError("DATASET_SCOPE_DENIED")
        if purpose not in principal.purposes:
            raise ResearchPolicyError("PURPOSE_SCOPE_DENIED")


class Pseudonymizer:
    """HMAC pseudonyms for explicit exports; the secret is caller-supplied and never stored."""

    def __init__(self, secret: bytes) -> None:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ResearchPolicyError("PSEUDONYMIZATION_SECRET_REQUIRED")
        self._secret = secret

    def pseudonymize(self, direct_identifier: str) -> str:
        if not isinstance(direct_identifier, str) or not direct_identifier.strip():
            raise ResearchPolicyError("DIRECT_IDENTIFIER_REQUIRED")
        digest = hmac.new(
            self._secret, direct_identifier.strip().encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return "research_" + digest

    @classmethod
    def _strip_direct_fields(cls, value: Any) -> Any:
        if isinstance(value, Mapping):
            return {
                str(key): cls._strip_direct_fields(item)
                for key, item in value.items()
                if str(key).lower() not in _DIRECT_IDENTIFIER_FIELDS
            }
        if isinstance(value, list):
            return [cls._strip_direct_fields(item) for item in value]
        if isinstance(value, tuple):
            return [cls._strip_direct_fields(item) for item in value]
        return value

    def export_row(
        self,
        row: Mapping[str, Any],
        *,
        identifier_field: str,
        allowed_fields: Iterable[str],
    ) -> dict[str, Any]:
        if not isinstance(row, Mapping) or identifier_field not in row:
            raise ResearchPolicyError("PSEUDONYMOUS_SUBJECT_FIELD_REQUIRED")
        allowed = frozenset(allowed_fields)
        if not allowed or any(
            not isinstance(field, str) or field.lower() in _DIRECT_IDENTIFIER_FIELDS
            for field in allowed
        ):
            raise ResearchPolicyError("SAFE_EXPORT_ALLOW_LIST_REQUIRED")
        pseudonym = self.pseudonymize(str(row[identifier_field]))
        selected = {field: row[field] for field in allowed if field in row}
        scrubbed = self._strip_direct_fields(selected)
        scrubbed["subject_pseudonym"] = pseudonym
        return scrubbed


@dataclass(frozen=True)
class DatasetRecord:
    dataset_id: str
    owner_id: str
    source_uri: str
    source_version: str
    sha256: str
    classification: str
    purpose: str
    relative_path: str
    retention_days: int
    created_at: float
    expires_at: float
    consent_id: str | None = None
    subject_ref: str | None = None
    schema_version: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "dataset_id": self.dataset_id,
            "owner_id": self.owner_id,
            "source_uri": self.source_uri,
            "source_version": self.source_version,
            "sha256": self.sha256,
            "classification": self.classification,
            "purpose": self.purpose,
            "relative_path": self.relative_path,
            "retention_days": self.retention_days,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "consent_id": self.consent_id,
            "subject_ref": self.subject_ref,
        }


class ResearchCatalog:
    """Append-only metadata, access, retention, and lineage catalog."""

    def __init__(self, path: str | Path, *, root: str | Path, clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path).resolve()
        self.root = Path(root).resolve()
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_datasets (
                    dataset_id TEXT NOT NULL,
                    source_version TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    registered_at REAL NOT NULL,
                    PRIMARY KEY(dataset_id, source_version)
                );
                CREATE TABLE IF NOT EXISTS research_dataset_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dataset_id TEXT NOT NULL,
                    source_version TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK(event_type IN ('REGISTERED', 'EXPIRED', 'DELETED')),
                    occurred_at REAL NOT NULL,
                    detail_sha256 TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS research_lineage_events (
                    event_id TEXT PRIMARY KEY,
                    dataset_id TEXT NOT NULL,
                    source_version TEXT NOT NULL,
                    stage TEXT NOT NULL CHECK(stage IN ('import', 'transform', 'experiment', 'result')),
                    input_sha256 TEXT NOT NULL,
                    output_sha256 TEXT NOT NULL,
                    tool_version TEXT NOT NULL,
                    config_sha256 TEXT NOT NULL,
                    parent_event_id TEXT REFERENCES research_lineage_events(event_id),
                    created_at REAL NOT NULL,
                    FOREIGN KEY(dataset_id, source_version)
                        REFERENCES research_datasets(dataset_id, source_version)
                );
                CREATE TABLE IF NOT EXISTS research_access_events (
                    event_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    occurred_at REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS research_one_import_per_dataset_version
                    ON research_lineage_events(dataset_id, source_version) WHERE stage='import';
                CREATE UNIQUE INDEX IF NOT EXISTS research_one_child_per_parent
                    ON research_lineage_events(parent_event_id) WHERE parent_event_id IS NOT NULL;
                CREATE TRIGGER IF NOT EXISTS research_datasets_no_update
                    BEFORE UPDATE ON research_datasets
                    BEGIN SELECT RAISE(ABORT, 'research dataset versions are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS research_datasets_no_delete
                    BEFORE DELETE ON research_datasets
                    BEGIN SELECT RAISE(ABORT, 'research dataset versions are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS research_dataset_events_no_update
                    BEFORE UPDATE ON research_dataset_events
                    BEGIN SELECT RAISE(ABORT, 'research dataset events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS research_dataset_events_no_delete
                    BEFORE DELETE ON research_dataset_events
                    BEGIN SELECT RAISE(ABORT, 'research dataset events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS research_lineage_no_update
                    BEFORE UPDATE ON research_lineage_events
                    BEGIN SELECT RAISE(ABORT, 'research lineage is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS research_lineage_no_delete
                    BEFORE DELETE ON research_lineage_events
                    BEGIN SELECT RAISE(ABORT, 'research lineage is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS research_access_no_update
                    BEFORE UPDATE ON research_access_events
                    BEGIN SELECT RAISE(ABORT, 'research access events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS research_access_no_delete
                    BEFORE DELETE ON research_access_events
                    BEGIN SELECT RAISE(ABORT, 'research access events are append-only'); END;
                """
            )

    def table_names(self) -> frozenset[str]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        return frozenset(row["name"] for row in rows)

    def register_dataset(self, record: DatasetRecord) -> dict[str, Any]:
        payload = json.dumps(record.as_dict(), sort_keys=True, separators=(",", ":"))
        now = float(self.clock())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT record_json, sha256 FROM research_datasets WHERE dataset_id=? AND source_version=?",
                (record.dataset_id, record.source_version),
            ).fetchone()
            if existing is not None:
                db.rollback()
                existing_record = json.loads(existing["record_json"])
                if existing["sha256"] != record.sha256:
                    raise ResearchPolicyError("DATASET_VERSION_HASH_CONFLICT")
                for field in (
                    "owner_id", "source_uri", "classification", "purpose",
                    "relative_path", "retention_days", "consent_id", "subject_ref",
                ):
                    if existing_record[field] != record.as_dict()[field]:
                        raise ResearchPolicyError("DATASET_VERSION_METADATA_CONFLICT")
                if self.dataset_status(record.dataset_id, record.source_version) in {"EXPIRED", "DELETED"}:
                    raise ResearchPolicyError("DATASET_VERSION_RETIRED")
                return existing_record
            db.execute(
                "INSERT INTO research_datasets(dataset_id, source_version, record_json, sha256, registered_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (record.dataset_id, record.source_version, payload, record.sha256, now),
            )
            db.execute(
                "INSERT INTO research_dataset_events(dataset_id, source_version, event_type, occurred_at) "
                "VALUES (?, ?, 'REGISTERED', ?)",
                (record.dataset_id, record.source_version, now),
            )
            db.commit()
        return record.as_dict()

    def get_dataset(self, dataset_id: str, source_version: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT record_json FROM research_datasets WHERE dataset_id=? AND source_version=?",
                (dataset_id, source_version),
            ).fetchone()
        return json.loads(row["record_json"]) if row else None

    def list_datasets(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT record_json FROM research_datasets ORDER BY dataset_id, source_version"
            ).fetchall()
        return [json.loads(row["record_json"]) for row in rows]

    def append_dataset_event(
        self, dataset_id: str, source_version: str, event_type: str, *, detail_sha256: str = ""
    ) -> None:
        if event_type not in {"EXPIRED", "DELETED"}:
            raise ResearchPolicyError("INVALID_DATASET_EVENT")
        if detail_sha256 and not _SHA256.fullmatch(detail_sha256):
            raise ResearchPolicyError("INVALID_EVENT_HASH")
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO research_dataset_events(dataset_id, source_version, event_type, occurred_at, detail_sha256) "
                "VALUES (?, ?, ?, ?, ?)",
                (dataset_id, source_version, event_type, float(self.clock()), detail_sha256),
            )

    def dataset_status(self, dataset_id: str, source_version: str) -> str:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT event_type FROM research_dataset_events WHERE dataset_id=? AND source_version=? "
                "ORDER BY event_id DESC LIMIT 1",
                (dataset_id, source_version),
            ).fetchone()
        return row["event_type"] if row else "UNKNOWN"

    def record_access(
        self, principal: ResearchPrincipal, *, dataset_id: str, action: str, purpose: str
    ) -> None:
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO research_access_events(event_id, user_id, role, dataset_id, action, purpose, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, principal.user_id, principal.role, dataset_id, action, purpose, float(self.clock())),
            )

    def list_access_events(self, dataset_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT event_id, user_id, role, dataset_id, action, purpose, occurred_at "
                "FROM research_access_events WHERE dataset_id=? ORDER BY occurred_at, rowid",
                (dataset_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def record_lineage(
        self,
        *,
        dataset_id: str,
        source_version: str,
        stage: str,
        input_sha256: str,
        output_sha256: str,
        tool_version: str,
        config_sha256: str,
        parent_event_id: str | None,
    ) -> dict[str, Any]:
        if stage not in _LINEAGE_STAGES:
            raise ResearchPolicyError("INVALID_LINEAGE_STAGE")
        if not _SHA256.fullmatch(input_sha256) or not _SHA256.fullmatch(output_sha256):
            raise ResearchPolicyError("INVALID_LINEAGE_HASH")
        if not _SAFE_ID.fullmatch(tool_version) or not _SHA256.fullmatch(config_sha256):
            raise ResearchPolicyError("INVALID_LINEAGE_PROVENANCE")
        dataset = self.get_dataset(dataset_id, source_version)
        if dataset is None:
            raise ResearchPolicyError("DATASET_NOT_FOUND")
        with closing(self._connect()) as db:
            if stage == "import":
                existing_import = db.execute(
                    "SELECT 1 FROM research_lineage_events WHERE dataset_id=? AND source_version=? AND stage='import'",
                    (dataset_id, source_version),
                ).fetchone()
                if existing_import is not None or parent_event_id is not None or input_sha256 != dataset["sha256"]:
                    raise ResearchPolicyError("INVALID_IMPORT_LINEAGE")
            else:
                latest = db.execute(
                    "SELECT event_id FROM research_lineage_events WHERE dataset_id=? AND source_version=? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (dataset_id, source_version),
                ).fetchone()
                if latest is None or latest["event_id"] != parent_event_id:
                    raise ResearchPolicyError("LINEAGE_PARENT_NOT_LATEST")
                parent = db.execute(
                    "SELECT stage, output_sha256 FROM research_lineage_events WHERE event_id=? "
                    "AND dataset_id=? AND source_version=?",
                    (parent_event_id, dataset_id, source_version),
                ).fetchone()
                if parent is None or parent["stage"] != _PARENT_STAGE[stage]:
                    raise ResearchPolicyError("LINEAGE_PARENT_MISMATCH")
                if parent["output_sha256"] != input_sha256:
                    raise ResearchPolicyError("LINEAGE_INPUT_HASH_MISMATCH")
            event = {
                "event_id": uuid.uuid4().hex,
                "dataset_id": dataset_id,
                "source_version": source_version,
                "stage": stage,
                "input_sha256": input_sha256,
                "output_sha256": output_sha256,
                "tool_version": tool_version,
                "config_sha256": config_sha256,
                "parent_event_id": parent_event_id,
                "created_at": float(self.clock()),
            }
            db.execute(
                "INSERT INTO research_lineage_events(event_id, dataset_id, source_version, stage, "
                "input_sha256, output_sha256, tool_version, config_sha256, parent_event_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                tuple(event[key] for key in (
                    "event_id", "dataset_id", "source_version", "stage", "input_sha256",
                    "output_sha256", "tool_version", "config_sha256", "parent_event_id", "created_at",
                )),
            )
        return event

    def list_lineage(self, dataset_id: str, source_version: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT event_id, dataset_id, source_version, stage, input_sha256, output_sha256, "
                "tool_version, config_sha256, parent_event_id, created_at "
                "FROM research_lineage_events WHERE dataset_id=? AND source_version=? ORDER BY created_at, rowid",
                (dataset_id, source_version),
            ).fetchall()
        return [dict(row) for row in rows]


class ResearchWorkspace:
    """Synthetic-first workspace with a dedicated database and fail-closed human-data policy."""

    def __init__(
        self,
        root: str | Path,
        *,
        operational_roots: Iterable[str | Path],
        clock: Callable[[], float] = time.time,
    ) -> None:
        operational = tuple(Path(path).expanduser().resolve() for path in operational_roots)
        if not operational:
            raise ResearchIsolationError("operational storage roots must be explicitly configured")
        if any(not path.exists() or not path.is_dir() for path in operational):
            raise ResearchIsolationError("operational storage roots must be existing directories")
        self.root = Path(root).expanduser().resolve()
        for path in operational:
            if (
                self.root == path
                or self.root.is_relative_to(path)
                or path.is_relative_to(self.root)
            ):
                raise ResearchIsolationError("research root overlaps an operational storage root")
        self.operational_roots = operational
        manifest_path = Path(__file__).with_name("synthetic-fixtures.json")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ResearchPolicyError("SYNTHETIC_FIXTURE_MANIFEST_REQUIRED") from exc
        if (
            not isinstance(manifest, dict)
            or manifest.get("schema_version") != 1
            or not isinstance(manifest.get("fixtures"), list)
        ):
            raise ResearchPolicyError("INVALID_SYNTHETIC_FIXTURE_MANIFEST")
        self.synthetic_fixtures: dict[str, dict[str, Any]] = {}
        for fixture in manifest["fixtures"]:
            required_fixture_fields = {
                "dataset_id", "owner_id", "source_uri", "source_version",
                "sha256", "relative_path", "retention_days", "purpose",
            }
            if (
                not isinstance(fixture, dict)
                or set(fixture) != required_fixture_fields
                or not isinstance(fixture["dataset_id"], str)
                or not _SAFE_ID.fullmatch(fixture["dataset_id"])
                or not isinstance(fixture["owner_id"], str)
                or not _SAFE_ID.fullmatch(fixture["owner_id"])
                or "@" in fixture["owner_id"]
                or not isinstance(fixture["source_uri"], str)
                or urlparse(fixture["source_uri"]).scheme != "synthetic"
                or not isinstance(fixture["source_version"], str)
                or not _SAFE_ID.fullmatch(fixture["source_version"])
                or not isinstance(fixture["relative_path"], str)
                or not fixture["relative_path"].startswith("datasets/")
                or "\\" in fixture["relative_path"]
                or ".." in Path(fixture["relative_path"]).parts
                or not isinstance(fixture["sha256"], str)
                or not _SHA256.fullmatch(fixture["sha256"])
                or type(fixture["retention_days"]) is not int
                or not 1 <= fixture["retention_days"] <= 3650
                or not isinstance(fixture["purpose"], str)
                or not _SAFE_ID.fullmatch(fixture["purpose"])
                or fixture["dataset_id"] in self.synthetic_fixtures
            ):
                raise ResearchPolicyError("INVALID_SYNTHETIC_FIXTURE_MANIFEST")
            self.synthetic_fixtures[fixture["dataset_id"]] = dict(fixture)
        self.root.mkdir(parents=True, exist_ok=True)
        self.dataset_root = self.root / "datasets"
        self.export_root = self.root / "exports"
        self.dataset_root.mkdir(parents=True, exist_ok=True)
        self.export_root.mkdir(parents=True, exist_ok=True)
        self.database_path = self.root / "research.sqlite3"
        self.clock = clock
        self.catalog = ResearchCatalog(self.database_path, root=self.root, clock=clock)
        # Reuse the versioned consent contract, but only in the isolated research database.
        self.consent_registry = ConsentRegistry(self.database_path, clock=clock)
        # Human-data activation is intentionally not configurable in this software-only phase.
        self.consent_enforcer = ConsentEnforcer(
            policy=ConsentPolicy(),
            registry=self.consent_registry,
        )
        self.access_policy = ResearchAccessPolicy()

    def _dataset_path(self, relative_path: str) -> Path:
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or "\\" in relative_path
            or Path(relative_path).is_absolute()
            or ".." in Path(relative_path).parts
        ):
            raise ResearchPolicyError("DATASET_PATH_MUST_BE_RELATIVE")
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(self.root) or not candidate.is_file():
            raise ResearchPolicyError("DATASET_PATH_OUTSIDE_WORKSPACE_OR_MISSING")
        return candidate

    @staticmethod
    def _validate_source_uri(source_uri: str) -> None:
        if not isinstance(source_uri, str) or not source_uri.strip():
            raise ResearchPolicyError("SOURCE_URI_REQUIRED")
        parsed = urlparse(source_uri)
        if parsed.scheme not in {"https", "synthetic"}:
            raise ResearchPolicyError("SOURCE_URI_SCHEME_NOT_ALLOWED")

    def _authorize_human_dataset(self, record: Mapping[str, Any]) -> None:
        decision = self.consent_enforcer.authorize(
            data_class="research_human_data",
            subject_ref=record.get("subject_ref"),
            purpose="research_human_data",
            scope=str(record["dataset_id"]),
            recipient="research-environment",
            consent_id=record.get("consent_id"),
            now=float(self.clock()),
        )
        if not decision.allowed:
            raise ResearchPolicyError(decision.reason_code)

    def register_dataset(
        self, record: Mapping[str, Any], *, principal: ResearchPrincipal
    ) -> dict[str, Any]:
        required = {
            "dataset_id", "owner_id", "source_uri", "source_version", "sha256",
            "classification", "purpose", "relative_path", "retention_days",
        }
        optional = {"consent_id", "subject_ref"}
        if not isinstance(record, Mapping) or not required.issubset(record) or set(record) - required - optional:
            raise ResearchPolicyError("INVALID_DATASET_RECORD")
        dataset_id = record["dataset_id"]
        purpose = record["purpose"]
        if not isinstance(dataset_id, str) or not _SAFE_ID.fullmatch(dataset_id):
            raise ResearchPolicyError("INVALID_DATASET_ID")
        if not isinstance(record["owner_id"], str) or not _SAFE_ID.fullmatch(record["owner_id"]) or "@" in record["owner_id"]:
            raise ResearchPolicyError("OPAQUE_DATASET_OWNER_REQUIRED")
        if not isinstance(record["source_version"], str) or not _SAFE_ID.fullmatch(record["source_version"]):
            raise ResearchPolicyError("INVALID_SOURCE_VERSION")
        if not isinstance(purpose, str) or not _SAFE_ID.fullmatch(purpose):
            raise ResearchPolicyError("INVALID_DATASET_PURPOSE")
        self._validate_source_uri(record["source_uri"])
        classification = record["classification"]
        if not isinstance(classification, str) or classification not in _CLASSIFICATIONS:
            raise ResearchPolicyError("INVALID_DATASET_CLASSIFICATION")
        self.access_policy.authorize(
            principal, action="register_dataset", dataset_id=dataset_id, purpose=purpose
        )
        if classification == "synthetic":
            if record.get("consent_id") is not None or record.get("subject_ref") is not None:
                raise ResearchPolicyError("SYNTHETIC_DATASET_CANNOT_CARRY_HUMAN_CONSENT")
            fixture = self.synthetic_fixtures.get(dataset_id)
            if fixture is None:
                raise ResearchPolicyError("SYNTHETIC_FIXTURE_NOT_ALLOWLISTED")
            for field in (
                "owner_id", "source_uri", "source_version", "sha256",
                "relative_path", "retention_days", "purpose",
            ):
                if record[field] != fixture[field]:
                    raise ResearchPolicyError("SYNTHETIC_FIXTURE_METADATA_MISMATCH")
        else:
            self._authorize_human_dataset(record)
        path = self._dataset_path(record["relative_path"])
        actual_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        expected_sha256 = record["sha256"]
        if not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
            raise ResearchPolicyError("INVALID_DATASET_SHA256")
        if actual_sha256 != expected_sha256:
            raise ResearchPolicyError("DATASET_SHA256_MISMATCH")
        retention_days = record["retention_days"]
        if type(retention_days) is not int or not 1 <= retention_days <= 3650:
            raise ResearchPolicyError("FINITE_RETENTION_REQUIRED")
        created_at = float(self.clock())
        dataset = DatasetRecord(
            dataset_id=dataset_id,
            owner_id=record["owner_id"],
            source_uri=record["source_uri"],
            source_version=record["source_version"],
            sha256=actual_sha256,
            classification=classification,
            purpose=purpose,
            relative_path=path.relative_to(self.root).as_posix(),
            retention_days=retention_days,
            created_at=created_at,
            expires_at=created_at + retention_days * 86_400,
            consent_id=record.get("consent_id"),
            subject_ref=record.get("subject_ref"),
        )
        saved = self.catalog.register_dataset(dataset)
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="register_dataset", purpose=purpose
        )
        return saved

    def get_dataset(
        self, dataset_id: str, source_version: str, *, principal: ResearchPrincipal
    ) -> dict[str, Any]:
        record = self.catalog.get_dataset(dataset_id, source_version)
        if record is None:
            raise ResearchPolicyError("DATASET_NOT_FOUND")
        if (
            self.catalog.dataset_status(dataset_id, source_version) in {"EXPIRED", "DELETED"}
            or float(record["expires_at"]) <= float(self.clock())
        ):
            raise ResearchPolicyError("DATASET_EXPIRED")
        self.access_policy.authorize(
            principal, action="read_dataset", dataset_id=dataset_id, purpose=record["purpose"]
        )
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="read_dataset", purpose=record["purpose"]
        )
        return record

    def export_rows(
        self,
        dataset_id: str,
        source_version: str,
        *,
        principal: ResearchPrincipal,
        secret: bytes,
        identifier_field: str,
        allowed_fields: Iterable[str],
    ) -> list[dict[str, Any]]:
        record = self.get_dataset(dataset_id, source_version, principal=principal)
        self.access_policy.authorize(
            principal, action="export_dataset", dataset_id=dataset_id, purpose=record["purpose"]
        )
        if record["classification"] != "synthetic":
            self._authorize_human_dataset(record)
        path = self._dataset_path(record["relative_path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            raise ResearchPolicyError("DATASET_CHANGED_AFTER_REGISTRATION")
        pseudonymizer = Pseudonymizer(secret)
        safe_fields = tuple(allowed_fields)
        if not safe_fields or any(
            not isinstance(field, str) or field.lower() in _DIRECT_IDENTIFIER_FIELDS
            for field in safe_fields
        ):
            raise ResearchPolicyError("SAFE_EXPORT_ALLOW_LIST_REQUIRED")
        with path.open("r", encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or identifier_field not in reader.fieldnames:
                raise ResearchPolicyError("PSEUDONYMOUS_SUBJECT_FIELD_REQUIRED")
            if not set(safe_fields).issubset(set(reader.fieldnames)):
                raise ResearchPolicyError("EXPORT_FIELD_NOT_IN_DATASET")
            result = [
                pseudonymizer.export_row(
                    row, identifier_field=identifier_field, allowed_fields=safe_fields
                )
                for row in reader
            ]
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="export_dataset", purpose=record["purpose"]
        )
        return result

    def authorize_human_data(
        self, *, dataset_id: str, subject_ref: str | None, consent_id: str | None
    ) -> ConsentDecision:
        return self.consent_enforcer.authorize(
            data_class="research_human_data",
            subject_ref=subject_ref,
            purpose="research_human_data",
            scope=dataset_id,
            recipient="research-environment",
            consent_id=consent_id,
            now=float(self.clock()),
        )

    def record_consent(
        self, record: ConsentRecord | Mapping[str, Any], *, principal: ResearchPrincipal, dataset_id: str
    ) -> ConsentRecord:
        self.access_policy.authorize(
            principal, action="record_consent", dataset_id=dataset_id, purpose="research_human_data"
        )
        normalized = (
            record if isinstance(record, ConsentRecord)
            else ConsentRecord.from_mapping(record)
        )
        if (
            normalized.purpose != "research_human_data"
            or dataset_id not in normalized.scope
            or "research-environment" not in normalized.recipients
        ):
            raise ResearchPolicyError("CONSENT_SCOPE_MISMATCH")
        saved = self.consent_registry.record_consent(normalized)
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="record_consent", purpose="research_human_data"
        )
        return saved

    def revoke_consent(
        self,
        consent_id: str,
        *,
        subject_ref: str,
        principal: ResearchPrincipal,
        dataset_id: str,
    ) -> ConsentRecord:
        self.access_policy.authorize(
            principal, action="revoke_consent", dataset_id=dataset_id, purpose="research_human_data"
        )
        record = self.consent_registry.get(consent_id)
        if (
            record is None
            or record.purpose != "research_human_data"
            or dataset_id not in record.scope
            or "research-environment" not in record.recipients
            or record.subject_ref != subject_ref
        ):
            raise ResearchPolicyError("CONSENT_SCOPE_MISMATCH")
        revoked = self.consent_registry.revoke(
            consent_id, subject_ref=subject_ref, revoked_at=float(self.clock())
        )
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="revoke_consent", purpose="research_human_data"
        )
        return revoked

    def record_lineage(
        self,
        *,
        dataset_id: str,
        source_version: str,
        stage: str,
        input_sha256: str,
        output_sha256: str,
        tool_version: str,
        config_sha256: str,
        parent_event_id: str | None,
        principal: ResearchPrincipal,
    ) -> dict[str, Any]:
        record = self.catalog.get_dataset(dataset_id, source_version)
        if record is None:
            raise ResearchPolicyError("DATASET_NOT_FOUND")
        if (
            self.catalog.dataset_status(dataset_id, source_version) in {"EXPIRED", "DELETED"}
            or float(record["expires_at"]) <= float(self.clock())
        ):
            raise ResearchPolicyError("DATASET_EXPIRED")
        self.access_policy.authorize(
            principal, action="record_lineage", dataset_id=dataset_id, purpose=record["purpose"]
        )
        event = self.catalog.record_lineage(
            dataset_id=dataset_id,
            source_version=source_version,
            stage=stage,
            input_sha256=input_sha256,
            output_sha256=output_sha256,
            tool_version=tool_version,
            config_sha256=config_sha256,
            parent_event_id=parent_event_id,
        )
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="record_lineage", purpose=record["purpose"]
        )
        return event

    def list_lineage(
        self, dataset_id: str, source_version: str, *, principal: ResearchPrincipal
    ) -> list[dict[str, Any]]:
        record = self.catalog.get_dataset(dataset_id, source_version)
        if record is None:
            raise ResearchPolicyError("DATASET_NOT_FOUND")
        self.access_policy.authorize(
            principal, action="read_lineage", dataset_id=dataset_id, purpose=record["purpose"]
        )
        self.catalog.record_access(
            principal, dataset_id=dataset_id, action="read_lineage", purpose=record["purpose"]
        )
        return self.catalog.list_lineage(dataset_id, source_version)

    def list_access_events(
        self, dataset_id: str, *, purpose: str, principal: ResearchPrincipal
    ) -> list[dict[str, Any]]:
        self.access_policy.authorize(
            principal, action="read_access_audit", dataset_id=dataset_id, purpose=purpose
        )
        return self.catalog.list_access_events(dataset_id)

    def expire_datasets(self, *, now: float | None = None) -> list[str]:
        timestamp = float(self.clock() if now is None else now)
        if not math.isfinite(timestamp) or timestamp < 0:
            raise ResearchPolicyError("INVALID_RETENTION_TIMESTAMP")
        expired: list[str] = []
        for record in self.catalog.list_datasets():
            if record["expires_at"] > timestamp:
                continue
            if record["classification"] != "synthetic":
                raise ResearchPolicyError("HUMAN_DATA_RETENTION_REQUIRES_APPROVED_DELETION")
            if self.catalog.dataset_status(record["dataset_id"], record["source_version"]) == "EXPIRED":
                continue
            path = self._dataset_path(record["relative_path"])
            path.unlink()
            self.catalog.append_dataset_event(
                record["dataset_id"], record["source_version"], "EXPIRED",
                detail_sha256=record["sha256"],
            )
            expired.append(record["dataset_id"])
        return expired
