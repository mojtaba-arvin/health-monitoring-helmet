"""Bounded WSGI API for the mutual-TLS central Gateway service."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable
from urllib.parse import parse_qs

from .service import CentralService
from .streaming_http import StreamCapacityError, stream_headers, stream_request
from .incidents import IncidentAuthorizationError, IncidentConflictError, IncidentError, IncidentManager
from .store import (CentralAuthorizationError, CentralConflictError, CentralCursorExpiredError,
                    CentralDeletedDeviceError, CentralError, CentralStorageError)

MAX_BODY_BYTES = 65536


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _response(start_response: Callable, status: str, payload: dict[str, Any], *, extra_headers: list[tuple[str, str]] | None = None) -> list[bytes]:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    start_response(status, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
        *(extra_headers or []),
    ])
    return [body]


def create_app(service: CentralService, *, max_body_bytes: int = MAX_BODY_BYTES, incident_manager: IncidentManager | None = None, allowed_browser_origins: frozenset[str] = frozenset()):
    if type(max_body_bytes) is not int or not 1024 <= max_body_bytes <= 4 * 1024 * 1024:
        raise ValueError("max_body_bytes must be between 1024 and 4 MiB")

    def app(environ: dict[str, Any], start_response: Callable) -> list[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if method == "GET" and path == "/healthz":
            return _response(start_response, "200 OK", service.store.health())
        if path.startswith("/v1/incidents") or path == "/v1/stream":
            origin = environ.get("HTTP_ORIGIN", "")
            cors_headers = []
            if origin and origin in allowed_browser_origins:
                cors_headers = [
                    ("Access-Control-Allow-Origin", origin),
                    ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
                    ("Access-Control-Allow-Headers", "Authorization, Content-Type, Last-Event-ID"),
                    ("Vary", "Origin"),
                ]
            if method == "OPTIONS":
                if not cors_headers:
                    return _response(start_response, "403 Forbidden", {"error": "browser_origin_denied"})
                start_response("204 No Content", cors_headers)
                return []
            if method == "GET" and path == "/v1/stream":
                if environ.get("HTTP_ORIGIN") and not cors_headers:
                    return _response(start_response, "403 Forbidden", {"error": "browser_origin_denied"})
                try:
                    stream = stream_request(service, environ, incident_manager=incident_manager)
                except PermissionError:
                    return _response(start_response, "401 Unauthorized", {"error": "stream_scope_denied"}, extra_headers=cors_headers)
                except CentralCursorExpiredError as exc:
                    return _response(
                        start_response, "410 Gone",
                        {
                            "error": "cursor_expired",
                            "minimum_cursor": exc.minimum_cursor,
                            "resume_cursor": exc.resume_cursor,
                            "tenant_id": exc.tenant_id,
                            "site_id": exc.site_id,
                            "snapshot": exc.snapshot,
                        },
                        extra_headers=cors_headers,
                    )
                except CentralAuthorizationError:
                    return _response(start_response, "403 Forbidden", {"error": "stream_site_unavailable"}, extra_headers=cors_headers)
                except ValueError:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_stream_cursor"}, extra_headers=cors_headers)
                except StreamCapacityError:
                    return _response(start_response, "503 Service Unavailable", {"error": "stream_capacity_exhausted"}, extra_headers=cors_headers)
                start_response("200 OK", [*stream_headers(), *cors_headers])
                return stream
            if incident_manager is None:
                return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
            authorization = environ.get("HTTP_AUTHORIZATION", "")
            token = authorization[7:] if isinstance(authorization, str) and authorization.startswith("Bearer ") else ""
            if not token:
                return _response(start_response, "401 Unauthorized", {"error": "incident_bearer_required"}, extra_headers=cors_headers)
            try:
                if method == "GET" and path == "/v1/incidents":
                    return _response(start_response, "200 OK", {"incidents": incident_manager.list_incidents(token)}, extra_headers=cors_headers)
                if method == "POST" and path in {"/v1/incidents",}:
                    try:
                        length = int(environ.get("CONTENT_LENGTH") or "0")
                    except (TypeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_content_length"}, extra_headers=cors_headers)
                    if length <= 0 or length > max_body_bytes:
                        return _response(start_response, "413 Payload Too Large", {"error": "incident_body_size_invalid"}, extra_headers=cors_headers)
                    raw = environ["wsgi.input"].read(length)
                    if len(raw) != length:
                        return _response(start_response, "400 Bad Request", {"error": "incomplete_body"}, extra_headers=cors_headers)
                    try:
                        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                              parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_json"}, extra_headers=cors_headers)
                    return _response(start_response, "201 Created", incident_manager.create_incident(token, payload), extra_headers=cors_headers)
                prefix = "/v1/incidents/"
                responders_suffix = "/responders"
                if method == "GET" and path.startswith(prefix) and path.endswith(responders_suffix):
                    incident_id = path[len(prefix):-len(responders_suffix)]
                    return _response(
                        start_response, "200 OK",
                        {"responders": incident_manager.list_responders(token, incident_id)},
                        extra_headers=cors_headers,
                    )
                notifications_suffix = "/notifications"
                if method == "GET" and path.startswith(prefix) and path.endswith(notifications_suffix):
                    incident_id = path[len(prefix):-len(notifications_suffix)]
                    return _response(
                        start_response, "200 OK",
                        {"notifications": incident_manager.notification_history(token, incident_id)},
                        extra_headers=cors_headers,
                    )
                suffix = "/transitions"
                if method == "POST" and path.startswith(prefix) and path.endswith(suffix):
                    incident_id = path[len(prefix):-len(suffix)]
                    try:
                        length = int(environ.get("CONTENT_LENGTH") or "0")
                    except (TypeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_content_length"}, extra_headers=cors_headers)
                    if length <= 0 or length > max_body_bytes:
                        return _response(start_response, "413 Payload Too Large", {"error": "incident_body_size_invalid"}, extra_headers=cors_headers)
                    raw = environ["wsgi.input"].read(length)
                    if len(raw) != length:
                        return _response(start_response, "400 Bad Request", {"error": "incomplete_body"}, extra_headers=cors_headers)
                    try:
                        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                              parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_json"}, extra_headers=cors_headers)
                    if not isinstance(payload, dict) or set(payload) - {"action", "expected_version", "reason", "assignee_id", "idempotency_key"}:
                        return _response(start_response, "400 Bad Request", {"error": "invalid_transition"}, extra_headers=cors_headers)
                    result = incident_manager.transition(
                        token, incident_id, action=payload.get("action"),
                        expected_version=payload.get("expected_version"),
                        reason=payload.get("reason", ""), assignee_id=payload.get("assignee_id"),
                        idempotency_key=payload.get("idempotency_key"),
                    )
                    return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
            except IncidentAuthorizationError:
                return _response(start_response, "403 Forbidden", {"error": "incident_scope_denied"}, extra_headers=cors_headers)
            except IncidentConflictError:
                return _response(start_response, "409 Conflict", {"error": "incident_conflict"}, extra_headers=cors_headers)
            except IncidentError:
                return _response(start_response, "400 Bad Request", {"error": "invalid_incident_request"}, extra_headers=cors_headers)
        certificate = environ.get("central.client_cert_sha256")
        if not isinstance(certificate, str):
            return _response(start_response, "401 Unauthorized", {"error": "mutual_tls_identity_required"})
        try:
            if method == "POST" and path == "/v1/events":
                content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
                if content_type != "application/json":
                    return _response(start_response, "415 Unsupported Media Type", {"error": "json_required"})
                try:
                    length = int(environ.get("CONTENT_LENGTH") or "0")
                except (TypeError, ValueError):
                    return _response(start_response, "400 Bad Request", {"error": "invalid_content_length"})
                if length <= 0:
                    return _response(start_response, "400 Bad Request", {"error": "body_required"})
                if length > max_body_bytes:
                    return _response(start_response, "413 Payload Too Large", {"error": "batch_too_large"})
                raw = environ["wsgi.input"].read(length)
                if len(raw) != length:
                    return _response(start_response, "400 Bad Request", {"error": "incomplete_body"})
                try:
                    envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    return _response(start_response, "400 Bad Request", {"error": "invalid_json"})
                result = service.ingest_envelope(certificate, envelope, raw_size=len(raw))
                if incident_manager is not None:
                    site = service.site(certificate)
                    try:
                        for event in envelope["events"]:
                            incident_manager.create_from_gateway_event(
                                site["tenant_id"], site["site_id"], event,
                            )
                    except (IncidentError, sqlite3.Error):
                        # Telemetry is already durable; a Gateway retry safely replays event IDs
                        # and the incident source-event uniqueness constraint prevents duplicates.
                        return _response(start_response, "503 Service Unavailable",
                                         {"error": "incident_projection_unavailable"})
                return _response(start_response, "200 OK", result)
            if method == "GET" and path == "/v1/site":
                return _response(start_response, "200 OK", service.site(certificate))
            if method == "GET" and path == "/v1/fleet":
                return _response(start_response, "200 OK", service.fleet(certificate))
            if method == "GET" and path.startswith("/v1/devices/"):
                device_id = path[len("/v1/devices/"):]
                if not device_id or "/" in device_id:
                    return _response(start_response, "404 Not Found", {"error": "not_found"})
                device = service.device(certificate, device_id)
                if device is None:
                    return _response(start_response, "404 Not Found", {"error": "not_found"})
                return _response(start_response, "200 OK", device)
            if method == "GET" and path == "/v1/replay":
                try:
                    query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
                except ValueError:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                after_values = query.get("after_id", ["0"])
                limit_values = query.get("limit", ["100"])
                if len(after_values) != 1 or len(limit_values) != 1:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                try:
                    after_id, limit = int(after_values[0]), int(limit_values[0])
                except ValueError:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                return _response(start_response, "200 OK", service.replay(certificate, after_id=after_id, limit=limit))
            return _response(start_response, "404 Not Found", {"error": "not_found"})
        except CentralCursorExpiredError as exc:
            return _response(
                start_response, "410 Gone",
                {
                            "error": "cursor_expired",
                            "minimum_cursor": exc.minimum_cursor,
                            "resume_cursor": exc.resume_cursor,
                            "tenant_id": exc.tenant_id,
                            "site_id": exc.site_id,
                            "snapshot": exc.snapshot,
                        },
            )
        except CentralAuthorizationError:
            return _response(start_response, "403 Forbidden", {"error": "scope_denied"})
        except CentralDeletedDeviceError:
            return _response(start_response, "409 Conflict", {"error": "device_tombstoned"})
        except CentralConflictError:
            return _response(start_response, "409 Conflict", {"error": "event_conflict"})
        except CentralStorageError:
            return _response(start_response, "503 Service Unavailable", {"error": "storage_unavailable"})
        except CentralError:
            return _response(start_response, "400 Bad Request", {"error": "invalid_request"})

    return app
