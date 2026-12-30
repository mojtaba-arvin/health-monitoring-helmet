"""Local pseudonymous identities and short-lived, revocable bearer sessions."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any

from .audit import AuditWriter
from .authorization import ROLE_PURPOSES
from .store import GatewayError
from gateway.consent.models import new_subject_reference

IDENTITY_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
TOKEN_BYTES = 32
PASSWORD_ITERATIONS = 310_000


@dataclass(frozen=True)
class AuthenticatedIdentity:
    tenant_id: str
    role: str
    purposes: frozenset[str]
    device_ids: frozenset[str]
    profile_ids: frozenset[str]
    user_id: str
    session_id: str
    site_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class SessionCredentials:
    session_id: str
    access_token: str
    csrf_token: str
    expires_at: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "access_token": self.access_token,
            "csrf_token": self.csrf_token,
            "expires_at": self.expires_at,
        }


class IdentityManager:
    """Provision users locally and persist only salted password and token hashes."""

    def __init__(
        self,
        store: Any,
        *,
        audit_writer: AuditWriter | None = None,
        session_ttl_seconds: int = 900,
        password_iterations: int = PASSWORD_ITERATIONS,
        clock=time.time,
    ) -> None:
        if type(session_ttl_seconds) is not int or not 60 <= session_ttl_seconds <= 86_400:
            raise GatewayError("session TTL must be between 60 and 86400 seconds")
        if type(password_iterations) is not int or not 100_000 <= password_iterations <= 1_000_000:
            raise GatewayError("password hashing work factor is outside the safe configured range")
        self.store = store
        self.audit = audit_writer or AuditWriter(store, clock=clock)
        self.session_ttl_seconds = session_ttl_seconds
        self.password_iterations = password_iterations
        self.clock = clock

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def provision_user(
        self,
        *,
        user_id: str,
        tenant_id: str,
        role: str,
        password: str,
        purposes: set[str] | frozenset[str],
        device_ids: set[str] | frozenset[str] = frozenset(),
        profile_ids: set[str] | frozenset[str] = frozenset(),
        site_ids: set[str] | frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        if not isinstance(user_id, str) or not IDENTITY_ID.fullmatch(user_id) or "@" in user_id:
            raise GatewayError("user_id must be an opaque non-email identifier")
        if not isinstance(tenant_id, str) or not IDENTITY_ID.fullmatch(tenant_id):
            raise GatewayError("tenant_id must be an opaque workspace identifier")
        if role == "identity_admin":
            raise GatewayError("identity_admin is bootstrap-only and cannot be provisioned through the user API")
        allowed_purposes = ROLE_PURPOSES.get(role)
        purpose_set = frozenset(
            set(purposes) | ({"request_data_erasure"} if role == "worker" else set())
        )
        device_set = frozenset(device_ids)
        profile_set = frozenset(profile_ids)
        site_set = frozenset(site_ids)
        if allowed_purposes is None or not purpose_set or not purpose_set <= allowed_purposes:
            raise GatewayError("identity role and purpose scopes are not an allowed least-privilege combination")
        if "manage_profile" in purpose_set and "view_profile" not in purpose_set:
            raise GatewayError("profile management also requires profile read permission")
        device_bound_purposes = {
            "operational_telemetry",
            "view_operational_state",
            "replay_operational_state",
            "delete_operational_metadata",
            "export_operational_metadata",
            "view_assigned_device_status",
            "acknowledge_local_status",
            "request_support",
            "request_data_erasure",
        }
        if purpose_set & device_bound_purposes and not device_set:
            raise GatewayError("device operations require explicit device scopes")
        if any(not isinstance(item, str) or not IDENTITY_ID.fullmatch(item) for item in site_set):
            raise GatewayError("site scopes must be explicit opaque identifiers")
        if role == "worker" and (len(site_set) != 1 or len(device_set) != 1):
            raise GatewayError("worker identities require exactly one explicit site and device assignment")
        if role != "worker" and site_set:
            raise GatewayError("site scopes are reserved for worker identities")
        if any(not isinstance(item, str) or not IDENTITY_ID.fullmatch(item) for item in device_set):
            raise GatewayError("device scopes must be explicit opaque identifiers")
        if any(not isinstance(item, str) or not PROFILE_ID.fullmatch(item) for item in profile_set):
            raise GatewayError("profile scopes must be lowercase stable identifiers")
        if "*" in device_set or "*" in profile_set or "*" in purpose_set:
            raise GatewayError("wildcard scopes are forbidden")
        if not isinstance(password, str) or not 12 <= len(password) <= 256:
            raise GatewayError("password must contain between 12 and 256 characters")
        salt = secrets.token_bytes(16)
        password_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, self.password_iterations, dklen=32
        )
        now = float(self.clock())
        try:
            self.store.create_identity_user(
                user_id=user_id,
                tenant_id=tenant_id,
                role=role,
                password_salt=salt,
                password_hash=password_hash,
                purposes_json=json.dumps(sorted(purpose_set), separators=(",", ":")),
                device_ids_json=json.dumps(sorted(device_set), separators=(",", ":")),
                profile_ids_json=json.dumps(sorted(profile_set), separators=(",", ":")),
                site_ids_json=json.dumps(sorted(site_set), separators=(",", ":")),
                now=now,
            )
        except sqlite3.IntegrityError as exc:
            raise GatewayError("identity already exists") from exc
        return {
            "user_id": user_id,
            "tenant_id": tenant_id,
            "role": role,
            "purposes": sorted(purpose_set),
            "device_ids": sorted(device_set),
            "profile_ids": sorted(profile_set),
            "site_ids": sorted(site_set),
            "enabled": True,
        }

    def issue_session(self, user_id: str, password: str) -> SessionCredentials:
        self.store.purge_expired()
        user = self.store.get_identity_user(user_id) if isinstance(user_id, str) else None
        valid = False
        if user is not None and user["enabled"] and isinstance(password, str):
            candidate = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), user["password_salt"],
                self.password_iterations, dklen=32,
            )
            valid = hmac.compare_digest(candidate, user["password_hash"])
        if not valid:
            self.audit.record_identity(
                tenant_id=user["tenant_id"] if user else "unknown",
                actor_user_id=user_id if isinstance(user_id, str) and IDENTITY_ID.fullmatch(user_id) else "unknown",
                actor_role=user["role"] if user else "unknown",
                action="login_denied",
                resource_type="user",
                resource_id=user_id if isinstance(user_id, str) and IDENTITY_ID.fullmatch(user_id) else None,
                purpose="authenticate",
                outcome="denied",
            )
            raise PermissionError("access denied")
        now = float(self.clock())
        session_id = "session-" + secrets.token_urlsafe(18)
        token = secrets.token_urlsafe(TOKEN_BYTES)
        csrf = secrets.token_urlsafe(TOKEN_BYTES)
        expires_at = now + self.session_ttl_seconds
        self.store.create_identity_session(
            session_id=session_id,
            token_hash=self._token_hash(token),
            csrf_hash=self._token_hash(csrf),
            user_id=user["user_id"],
            tenant_id=user["tenant_id"],
            issued_at=now,
            expires_at=expires_at,
        )
        try:
            self.audit.record_identity(
                tenant_id=user["tenant_id"],
                actor_user_id=user["user_id"],
                actor_role=user["role"],
                action="session_issue",
                resource_type="session",
                resource_id=session_id,
                purpose="authenticate",
                outcome="success",
            )
        except Exception:
            self.store.revoke_identity_session(self._token_hash(token), now)
            raise
        return SessionCredentials(session_id, token, csrf, expires_at)

    def authenticate(self, token: str | None) -> AuthenticatedIdentity | None:
        if not isinstance(token, str) or len(token) < 32:
            return None
        row = self.store.get_identity_session(self._token_hash(token))
        now = float(self.clock())
        if row is None or row["revoked_at"] is not None or row["expires_at"] <= now or not row["enabled"]:
            return None
        return AuthenticatedIdentity(
            tenant_id=row["tenant_id"],
            role=row["role"],
            purposes=frozenset(
                set(json.loads(row["purposes_json"]))
                | ({"request_data_erasure"} if row["role"] == "worker" else set())
            ),
            device_ids=frozenset(json.loads(row["device_ids_json"])),
            profile_ids=frozenset(json.loads(row["profile_ids_json"])),
            user_id=row["user_id"],
            session_id=row["session_id"],
            site_ids=frozenset(json.loads(row["site_ids_json"])),
        )

    def get_or_create_privacy_subject_ref(self, principal: AuthenticatedIdentity) -> str:
        """Return a random pseudonymous subject reference for one authenticated worker."""
        if (
            not isinstance(principal, AuthenticatedIdentity)
            or principal.role != "worker"
            or not principal.tenant_id
            or not principal.user_id
            or len(principal.site_ids) != 1
            or len(principal.device_ids) != 1
        ):
            raise GatewayError("privacy subject mapping requires a scoped worker identity")
        now = float(self.clock())
        with closing(self.store._connect()) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS worker_privacy_subject_refs (
                    tenant_id TEXT NOT NULL,
                    worker_id TEXT NOT NULL,
                    subject_ref TEXT NOT NULL UNIQUE,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, worker_id)
                )
                """
            )
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT subject_ref FROM worker_privacy_subject_refs WHERE tenant_id=? AND worker_id=?",
                (principal.tenant_id, principal.user_id),
            ).fetchone()
            if row is not None:
                db.commit()
                return row["subject_ref"]
            subject_ref = new_subject_reference()
            db.execute(
                "INSERT INTO worker_privacy_subject_refs(tenant_id, worker_id, subject_ref, created_at) "
                "VALUES (?, ?, ?, ?)",
                (principal.tenant_id, principal.user_id, subject_ref, now),
            )
            db.commit()
            return subject_ref

    def is_session_token(self, token: str | None) -> bool:
        return self.authenticate(token) is not None

    def validate_csrf(self, token: str | None, csrf_token: str | None) -> bool:
        if not isinstance(token, str) or not isinstance(csrf_token, str) or len(csrf_token) < 32:
            return False
        row = self.store.get_identity_session(self._token_hash(token))
        now = float(self.clock())
        return bool(
            row is not None
            and row["revoked_at"] is None
            and row["expires_at"] > now
            and row["enabled"]
            and hmac.compare_digest(row["csrf_hash"], self._token_hash(csrf_token))
        )

    def rotate_session(self, token: str, csrf_token: str) -> SessionCredentials:
        principal = self.authenticate(token)
        if principal is None or not self.validate_csrf(token, csrf_token):
            raise PermissionError("access denied")
        now = float(self.clock())
        session_id = "session-" + secrets.token_urlsafe(18)
        new_token = secrets.token_urlsafe(TOKEN_BYTES)
        new_csrf = secrets.token_urlsafe(TOKEN_BYTES)
        expires_at = now + self.session_ttl_seconds
        if not self.store.rotate_identity_session(
            old_token_hash=self._token_hash(token),
            new_session_id=session_id,
            new_token_hash=self._token_hash(new_token),
            new_csrf_hash=self._token_hash(new_csrf),
            issued_at=now,
            expires_at=expires_at,
        ):
            raise PermissionError("access denied")
        try:
            self.audit.record_identity(
                tenant_id=principal.tenant_id,
                actor_user_id=principal.user_id,
                actor_role=principal.role,
                action="session_rotate",
                resource_type="session",
                resource_id=principal.session_id,
                purpose="authenticate",
                outcome="success",
            )
        except Exception:
            self.store.revoke_identity_session(self._token_hash(new_token), now)
            raise
        return SessionCredentials(session_id, new_token, new_csrf, expires_at)

    def revoke_session(self, token: str, csrf_token: str) -> None:
        principal = self.authenticate(token)
        if principal is None or not self.validate_csrf(token, csrf_token):
            raise PermissionError("access denied")
        if not self.store.revoke_identity_session(self._token_hash(token), float(self.clock())):
            raise PermissionError("access denied")
        self.audit.record_identity(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            actor_role=principal.role,
            action="session_revoke",
            resource_type="session",
            resource_id=principal.session_id,
            purpose="authenticate",
            outcome="success",
        )

    def rate_limit_subject(self, token: str | None) -> str | None:
        principal = self.authenticate(token)
        return principal.user_id if principal is not None else None
