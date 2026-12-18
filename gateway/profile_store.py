from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Iterator


class ProfileStoreError(RuntimeError):
    """Base error for the local profile store."""


class ProfileStoreConflict(ProfileStoreError):
    """An optimistic-concurrency precondition did not match."""


class ProfileStoreNotFound(ProfileStoreError):
    """A requested profile or binding does not exist."""


class SQLiteProfileStore:
    """Append-only profile revisions and device-binding history in a WAL database."""

    SCHEMA_VERSION = 3

    def __init__(self, path: str | Path) -> None:
        if str(path) == ":memory:":
            raise ProfileStoreError("the profile registry requires a durable file-backed WAL database")
        self.path = str(path)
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
                raise ProfileStoreError("SQLite refused WAL journal mode")

            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }

            if version == 0:
                if tables:
                    raise ProfileStoreError(
                        "unversioned non-empty profile database requires explicit reconciliation"
                    )
                migration_sql = """
                    BEGIN IMMEDIATE;
                    CREATE TABLE schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL,
                        description TEXT NOT NULL,
                        checksum TEXT NOT NULL
                    );
                    CREATE TABLE profiles (
                        profile_id TEXT PRIMARY KEY,
                        current_revision INTEGER NOT NULL CHECK(current_revision >= 1),
                        current_sha256 TEXT NOT NULL CHECK(length(current_sha256) = 64),
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE profile_revisions (
                        profile_id TEXT NOT NULL,
                        revision INTEGER NOT NULL CHECK(revision >= 1),
                        sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
                        schema_sha256 TEXT NOT NULL CHECK(length(schema_sha256) = 64),
                        canonical_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        created_by TEXT NOT NULL,
                        parent_profile_id TEXT,
                        parent_revision INTEGER,
                        parent_sha256 TEXT,
                        PRIMARY KEY(profile_id, revision),
                        UNIQUE(profile_id, sha256),
                        FOREIGN KEY(profile_id) REFERENCES profiles(profile_id)
                            ON DELETE RESTRICT,
                        FOREIGN KEY(parent_profile_id, parent_revision)
                            REFERENCES profile_revisions(profile_id, revision)
                            ON DELETE RESTRICT
                    );
                    CREATE TABLE device_bindings (
                        binding_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        device_id TEXT NOT NULL,
                        profile_id TEXT NOT NULL,
                        revision INTEGER NOT NULL,
                        profile_sha256 TEXT NOT NULL CHECK(length(profile_sha256) = 64),
                        compatibility_report_sha256 TEXT NOT NULL
                            CHECK(length(compatibility_report_sha256) = 64),
                        binding_sha256 TEXT NOT NULL UNIQUE
                            CHECK(length(binding_sha256) = 64),
                        state TEXT NOT NULL CHECK(state IN ('ACTIVE', 'RETIRED')),
                        bound_at TEXT NOT NULL,
                        bound_by TEXT NOT NULL,
                        retired_at TEXT,
                        FOREIGN KEY(profile_id, revision)
                            REFERENCES profile_revisions(profile_id, revision)
                            ON DELETE RESTRICT
                    );
                    CREATE UNIQUE INDEX one_active_binding_per_device
                        ON device_bindings(device_id) WHERE state = 'ACTIVE';
                    CREATE TABLE audit_log (
                        audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        actor_id TEXT NOT NULL,
                        operation TEXT NOT NULL,
                        profile_id TEXT,
                        revision INTEGER,
                        device_id TEXT,
                        result TEXT NOT NULL,
                        occurred_at TEXT NOT NULL
                    );
                    CREATE TRIGGER profile_revisions_no_update
                    BEFORE UPDATE ON profile_revisions
                    BEGIN
                        SELECT RAISE(ABORT, 'profile revisions are immutable');
                    END;
                    CREATE TRIGGER profile_revisions_no_delete
                    BEFORE DELETE ON profile_revisions
                    BEGIN
                        SELECT RAISE(ABORT, 'profile revisions are immutable');
                    END;
                    CREATE TRIGGER profiles_no_delete
                    BEFORE DELETE ON profiles
                    BEGIN
                        SELECT RAISE(ABORT, 'profiles must be deprecated, not deleted');
                    END;
                    CREATE TRIGGER device_bindings_no_delete
                    BEFORE DELETE ON device_bindings
                    BEGIN
                        SELECT RAISE(ABORT, 'device binding history is immutable');
                    END;
                    CREATE TRIGGER device_bindings_identity_immutable
                    BEFORE UPDATE OF device_id, profile_id, revision, profile_sha256,
                        compatibility_report_sha256, binding_sha256, bound_at, bound_by
                    ON device_bindings
                    BEGIN
                        SELECT RAISE(ABORT, 'device binding identity is immutable');
                    END;
                    CREATE TRIGGER audit_log_no_update
                    BEFORE UPDATE ON audit_log
                    BEGIN
                        SELECT RAISE(ABORT, 'audit records are immutable');
                    END;
                    CREATE TRIGGER audit_log_no_delete
                    BEFORE DELETE ON audit_log
                    BEGIN
                        SELECT RAISE(ABORT, 'audit records are immutable');
                    END;
                """
                checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                migration_script = migration_sql + f"""
                    INSERT INTO schema_migrations(version, applied_at, description, checksum)
                    VALUES(
                        1,
                        strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        'initial profile registry schema',
                        '{checksum}'
                    );
                    PRAGMA user_version=1;
                    COMMIT;
                """
                try:
                    db.executescript(migration_script)
                except Exception:
                    db.rollback()
                    raise
                version = 1

            if version == 1:
                migration_sql = """
                    BEGIN IMMEDIATE;
                    ALTER TABLE device_bindings ADD COLUMN device_instance_id TEXT;
                    ALTER TABLE device_bindings ADD COLUMN profile_device_id TEXT;
                    ALTER TABLE device_bindings ADD COLUMN assembly_id TEXT;
                    DROP TRIGGER device_bindings_identity_immutable;
                    CREATE TRIGGER device_bindings_identity_immutable
                    BEFORE UPDATE OF device_id, device_instance_id, profile_device_id,
                        assembly_id, profile_id, revision, profile_sha256,
                        compatibility_report_sha256, binding_sha256, bound_at, bound_by
                    ON device_bindings
                    BEGIN
                        SELECT RAISE(ABORT, 'device binding identity is immutable');
                    END;
                """
                checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                migration_script = migration_sql + f"""
                    INSERT INTO schema_migrations(version, applied_at, description, checksum)
                    VALUES(
                        2,
                        strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        'bind device instance, profile descriptor and assembly identity',
                        '{checksum}'
                    );
                    PRAGMA user_version=2;
                    COMMIT;
                """
                try:
                    db.executescript(migration_script)
                except Exception:
                    db.rollback()
                    raise
                version = 2

            if version == 2:
                migration_sql = """
                    BEGIN IMMEDIATE;
                    ALTER TABLE profiles ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'local';
                    ALTER TABLE device_bindings ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'local';
                    ALTER TABLE audit_log ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'local';
                    CREATE INDEX profiles_tenant_idx ON profiles(tenant_id, profile_id);
                    CREATE INDEX device_bindings_tenant_idx
                        ON device_bindings(tenant_id, device_id, state);
                    CREATE INDEX audit_log_tenant_idx ON audit_log(tenant_id, audit_id);
                    DROP TRIGGER device_bindings_identity_immutable;
                    CREATE TRIGGER device_bindings_identity_immutable
                    BEFORE UPDATE OF tenant_id, device_id, device_instance_id, profile_device_id,
                        assembly_id, profile_id, revision, profile_sha256,
                        compatibility_report_sha256, binding_sha256, bound_at, bound_by
                    ON device_bindings
                    BEGIN
                        SELECT RAISE(ABORT, 'device binding identity is immutable');
                    END;
                    CREATE TRIGGER profiles_tenant_immutable
                    BEFORE UPDATE OF tenant_id ON profiles
                    BEGIN
                        SELECT RAISE(ABORT, 'profile tenant ownership is immutable');
                    END;
                """
                checksum = hashlib.sha256(migration_sql.encode("utf-8")).hexdigest()
                migration_script = migration_sql + f"""
                    INSERT INTO schema_migrations(version, applied_at, description, checksum)
                    VALUES(
                        3,
                        strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        'bind immutable profile, device binding and audit ownership to tenant',
                        '{checksum}'
                    );
                    PRAGMA user_version=3;
                    COMMIT;
                """
                try:
                    db.executescript(migration_script)
                except Exception:
                    db.rollback()
                    raise
                version = 3

            if version != self.SCHEMA_VERSION:
                raise ProfileStoreError(
                    f"unsupported profile database schema version: {version}"
                )
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required = {
                "schema_migrations",
                "profiles",
                "profile_revisions",
                "device_bindings",
                "audit_log",
            }
            if not required.issubset(tables):
                raise ProfileStoreError("profile database schema is incomplete")
            columns = {
                row[1]
                for row in db.execute("PRAGMA table_info(device_bindings)").fetchall()
            }
            profile_columns = {
                row[1] for row in db.execute("PRAGMA table_info(profiles)").fetchall()
            }
            audit_columns = {
                row[1] for row in db.execute("PRAGMA table_info(audit_log)").fetchall()
            }
            if not {"device_instance_id", "profile_device_id", "assembly_id", "tenant_id"}.issubset(columns):
                raise ProfileStoreError("device binding identity and tenant columns are incomplete")
            if "tenant_id" not in profile_columns or "tenant_id" not in audit_columns:
                raise ProfileStoreError("profile and audit tenant ownership columns are incomplete")
            migration = db.execute(
                "SELECT checksum FROM schema_migrations WHERE version=?",
                (self.SCHEMA_VERSION,),
            ).fetchone()
            if migration is None or len(migration["checksum"]) != 64:
                raise ProfileStoreError("profile database migration record is missing")
            triggers = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
            required_triggers = {
                "profile_revisions_no_update",
                "profile_revisions_no_delete",
                "profiles_no_delete",
                "device_bindings_no_delete",
                "device_bindings_identity_immutable",
                "profiles_tenant_immutable",
                "audit_log_no_update",
                "audit_log_no_delete",
            }
            if not required_triggers.issubset(triggers):
                raise ProfileStoreError("profile database immutability triggers are incomplete")

    @staticmethod
    def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def create_profile(
        self,
        *,
        profile_id: str,
        revision: int,
        sha256: str,
        schema_sha256: str,
        canonical_json: str,
        status: str,
        actor_id: str,
        now: str,
        tenant_id: str = "local",
        parent_profile_id: str | None = None,
        parent_revision: int | None = None,
        parent_sha256: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as db:
            db.execute(
                """
                INSERT INTO profiles(
                    profile_id, tenant_id, current_revision, current_sha256, status, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (profile_id, tenant_id, revision, sha256, status, now, now),
            )
            db.execute(
                """
                INSERT INTO profile_revisions(
                    profile_id, revision, sha256, schema_sha256, canonical_json, status,
                    created_at, created_by, parent_profile_id, parent_revision, parent_sha256
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    revision,
                    sha256,
                    schema_sha256,
                    canonical_json,
                    status,
                    now,
                    actor_id,
                    parent_profile_id,
                    parent_revision,
                    parent_sha256,
                ),
            )
            db.execute(
                """
                INSERT INTO audit_log(tenant_id, actor_id, operation, profile_id, revision, result, occurred_at)
                VALUES(?, ?, 'create', ?, ?, 'ok', ?)
                """,
                (tenant_id, actor_id, profile_id, revision, now),
            )
            row = db.execute(
                """
                SELECT r.*, p.tenant_id AS tenant_id FROM profile_revisions r
                JOIN profiles p ON p.profile_id=r.profile_id
                WHERE r.profile_id=? AND r.revision=?
                """,
                (profile_id, revision),
            ).fetchone()
            return dict(row)

    def append_revision(
        self,
        *,
        profile_id: str,
        expected_revision: int,
        expected_sha256: str,
        revision: int,
        sha256: str,
        schema_sha256: str,
        canonical_json: str,
        status: str,
        actor_id: str,
        now: str,
        tenant_id: str = "local",
    ) -> dict[str, Any]:
        with self._transaction() as db:
            current = db.execute(
                "SELECT * FROM profiles WHERE profile_id=? AND tenant_id=?",
                (profile_id, tenant_id),
            ).fetchone()
            if current is None:
                raise ProfileStoreNotFound(f"profile not found: {profile_id}")
            if (
                int(current["current_revision"]) != expected_revision
                or current["current_sha256"] != expected_sha256
            ):
                raise ProfileStoreConflict("profile changed since the caller's read")

            if revision != expected_revision + 1:
                raise ProfileStoreConflict("new profile revision must increment by exactly one")

            db.execute(
                """
                INSERT INTO profile_revisions(
                    profile_id, revision, sha256, schema_sha256, canonical_json, status,
                    created_at, created_by, parent_profile_id, parent_revision, parent_sha256
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    revision,
                    sha256,
                    schema_sha256,
                    canonical_json,
                    status,
                    now,
                    actor_id,
                    profile_id,
                    expected_revision,
                    expected_sha256,
                ),
            )
            updated = db.execute(
                """
                UPDATE profiles
                SET current_revision=?, current_sha256=?, status=?, updated_at=?
                WHERE profile_id=? AND tenant_id=? AND current_revision=? AND current_sha256=?
                """,
                (
                    revision,
                    sha256,
                    status,
                    now,
                    profile_id,
                    tenant_id,
                    expected_revision,
                    expected_sha256,
                ),
            )
            if updated.rowcount != 1:
                raise ProfileStoreConflict("profile pointer changed during revision append")

            db.execute(
                """
                INSERT INTO audit_log(tenant_id, actor_id, operation, profile_id, revision, result, occurred_at)
                VALUES(?, ?, 'update', ?, ?, 'ok', ?)
                """,
                (tenant_id, actor_id, profile_id, revision, now),
            )
            row = db.execute(
                """
                SELECT r.*, p.tenant_id AS tenant_id FROM profile_revisions r
                JOIN profiles p ON p.profile_id=r.profile_id
                WHERE r.profile_id=? AND r.revision=?
                """,
                (profile_id, revision),
            ).fetchone()
            return dict(row)

    def get_revision(
        self,
        profile_id: str,
        revision: int | None = None,
        *,
        tenant_id: str = "local",
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            if revision is None:
                row = db.execute(
                    """
                    SELECT r.*, p.tenant_id AS tenant_id FROM profile_revisions r
                    JOIN profiles p ON p.profile_id=r.profile_id
                    WHERE p.profile_id=? AND p.tenant_id=?
                        AND p.current_revision=r.revision
                    """,
                    (profile_id, tenant_id),
                ).fetchone()
            else:
                row = db.execute(
                    """
                    SELECT r.*, p.tenant_id AS tenant_id FROM profile_revisions r
                    JOIN profiles p ON p.profile_id=r.profile_id
                    WHERE p.profile_id=? AND p.tenant_id=? AND r.revision=?
                    """,
                    (profile_id, tenant_id, revision),
                ).fetchone()
            return self._dict(row)

    def list_revisions(
        self,
        profile_id: str,
        *,
        tenant_id: str = "local",
    ) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT r.*, p.tenant_id AS tenant_id FROM profile_revisions r
                JOIN profiles p ON p.profile_id=r.profile_id
                WHERE r.profile_id=? AND p.tenant_id=? ORDER BY r.revision ASC
                """,
                (profile_id, tenant_id),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_profiles(
        self,
        *,
        tenant_id: str = "local",
        include_deprecated: bool = False,
    ) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            query = "SELECT * FROM profiles WHERE tenant_id=?"
            params: tuple[Any, ...] = (tenant_id,)
            if not include_deprecated:
                query += " AND status <> 'DEPRECATED'"
            query += " ORDER BY profile_id ASC"
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def bind_device(
        self,
        *,
        device_id: str,
        device_instance_id: str,
        profile_device_id: str,
        assembly_id: str,
        profile_id: str,
        revision: int,
        profile_sha256: str,
        compatibility_report_sha256: str,
        binding_sha256: str,
        actor_id: str,
        now: str,
        expected_binding_sha256: str | None,
        tenant_id: str = "local",
    ) -> dict[str, Any]:
        with self._transaction() as db:
            profile = db.execute(
                """
                SELECT r.sha256 FROM profile_revisions r
                JOIN profiles p ON p.profile_id=r.profile_id
                WHERE r.profile_id=? AND r.revision=? AND p.tenant_id=?
                """,
                (profile_id, revision, tenant_id),
            ).fetchone()
            if profile is None:
                raise ProfileStoreNotFound("profile revision for device binding was not found")
            if profile["sha256"] != profile_sha256:
                raise ProfileStoreConflict("profile hash does not match the requested revision")

            current = db.execute(
                """
                SELECT * FROM device_bindings
                WHERE device_id=? AND state='ACTIVE'
                """,
                (device_id,),
            ).fetchone()
            if current is not None and current["tenant_id"] != tenant_id:
                raise ProfileStoreNotFound("active device binding was not found")
            if current is None:
                if expected_binding_sha256 is not None:
                    raise ProfileStoreConflict("expected active device binding does not exist")
            else:
                if current["binding_sha256"] != expected_binding_sha256:
                    raise ProfileStoreConflict("device binding changed since the caller's read")
                db.execute(
                    """
                    UPDATE device_bindings SET state='RETIRED', retired_at=?
                    WHERE binding_id=? AND state='ACTIVE' AND tenant_id=?
                    """,
                    (now, current["binding_id"], tenant_id),
                )

            db.execute(
                """
                INSERT INTO device_bindings(
                    tenant_id, device_id, device_instance_id, profile_device_id, assembly_id,
                    profile_id, revision, profile_sha256, compatibility_report_sha256,
                    binding_sha256, state, bound_at, bound_by
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """,
                (
                    tenant_id,
                    device_id,
                    device_instance_id,
                    profile_device_id,
                    assembly_id,
                    profile_id,
                    revision,
                    profile_sha256,
                    compatibility_report_sha256,
                    binding_sha256,
                    now,
                    actor_id,
                ),
            )
            db.execute(
                """
                INSERT INTO audit_log(
                    tenant_id, actor_id, operation, profile_id, revision, device_id, result, occurred_at
                ) VALUES(?, ?, 'bind_device', ?, ?, ?, 'ok', ?)
                """,
                (tenant_id, actor_id, profile_id, revision, device_id, now),
            )
            row = db.execute(
                "SELECT * FROM device_bindings WHERE binding_sha256=? AND tenant_id=?",
                (binding_sha256, tenant_id),
            ).fetchone()
            return dict(row)

    def retire_device_binding(
        self,
        *,
        device_id: str,
        expected_binding_sha256: str,
        actor_id: str,
        now: str,
        tenant_id: str = "local",
    ) -> dict[str, Any]:
        with self._transaction() as db:
            current = db.execute(
                """
                SELECT * FROM device_bindings
                WHERE device_id=? AND tenant_id=? AND state='ACTIVE'
                """,
                (device_id, tenant_id),
            ).fetchone()
            if current is None:
                raise ProfileStoreNotFound(f"active device binding not found: {device_id}")
            if current["binding_sha256"] != expected_binding_sha256:
                raise ProfileStoreConflict("device binding changed since the caller's read")
            db.execute(
                """
                UPDATE device_bindings SET state='RETIRED', retired_at=?
                WHERE binding_id=? AND state='ACTIVE' AND tenant_id=?
                """,
                (now, current["binding_id"], tenant_id),
            )
            db.execute(
                """
                INSERT INTO audit_log(
                    tenant_id, actor_id, operation, profile_id, revision, device_id, result, occurred_at
                ) VALUES(?, ?, 'retire_device_binding', ?, ?, ?, 'ok', ?)
                """,
                (
                    tenant_id,
                    actor_id,
                    current["profile_id"],
                    current["revision"],
                    device_id,
                    now,
                ),
            )
            row = db.execute(
                "SELECT * FROM device_bindings WHERE binding_id=? AND tenant_id=?",
                (current["binding_id"], tenant_id),
            ).fetchone()
            return dict(row)

    def get_device_binding(
        self,
        device_id: str,
        *,
        tenant_id: str = "local",
        include_retired: bool = False,
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            if include_retired:
                row = db.execute(
                    """
                    SELECT * FROM device_bindings
                    WHERE device_id=? AND tenant_id=? ORDER BY binding_id DESC LIMIT 1
                    """,
                    (device_id, tenant_id),
                ).fetchone()
            else:
                row = db.execute(
                    """
                    SELECT * FROM device_bindings
                    WHERE device_id=? AND tenant_id=? AND state='ACTIVE'
                    """,
                    (device_id, tenant_id),
                ).fetchone()
            return self._dict(row)

    def list_audit(
        self,
        *,
        tenant_id: str = "local",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ProfileStoreError("audit limit must be between 1 and 1000")
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM audit_log WHERE tenant_id=? ORDER BY audit_id DESC LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def journal_mode(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower()

    def integrity_check(self) -> str:
        with closing(self._connect()) as db:
            return str(db.execute("PRAGMA integrity_check").fetchone()[0])
