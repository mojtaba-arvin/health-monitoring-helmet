"""Bounded WSGI API for the mutual-TLS central Gateway service."""
from __future__ import annotations

import json
import math
import secrets
import sqlite3
from typing import Any, Callable
from urllib.parse import parse_qs

from api.cursors import CursorError, CursorExpiredError, decode_cursor, encode_cursor
from api.versioning import resolve_public_route, with_response_headers
from observability.tracing import (
    TraceContext, extract_trace_context, start_span, trace_context_from_span, tracing_from_environment,
    validate_event_trace_contexts,
)
from .service import CentralService
from .streaming_http import StreamCapacityError, accepts_gzip, stream_headers, stream_request
from .incidents import (
    IncidentAuthenticationError, IncidentAuthorizationError, IncidentConflictError,
    IncidentError, IncidentManager, IncidentServiceUnavailableError,
)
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


def _read_json_body(environ: dict[str, Any], max_body_bytes: int) -> dict[str, Any]:
    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise ValueError("json_content_type_required")
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_content_length") from exc
    if length <= 0:
        raise ValueError("body_required")
    if length > max_body_bytes:
        raise OverflowError("body_too_large")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ValueError("incomplete_body")
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("invalid_json") from exc
    if not isinstance(payload, dict):
        raise ValueError("json_object_required")
    return payload


def create_app(service: CentralService, *, max_body_bytes: int = MAX_BODY_BYTES, incident_manager: IncidentManager | None = None, allowed_browser_origins: frozenset[str] = frozenset(), stream_batch_window_seconds: float = 0.0, stream_batch_max_events: int = 16, stream_gzip_enabled: bool = False, stream_max_events: int = 1000, stream_max_duration_seconds: float = 25.0):
    if type(max_body_bytes) is not int or not 1024 <= max_body_bytes <= 4 * 1024 * 1024:
        raise ValueError("max_body_bytes must be between 1024 and 4 MiB")
    try:
        tracer = tracing_from_environment("central").get_tracer("health-monitoring-helmet.central")
    except RuntimeError:
        tracer = None
    if (
        isinstance(stream_batch_window_seconds, bool)
        or not isinstance(stream_batch_window_seconds, (int, float))
        or not math.isfinite(stream_batch_window_seconds)
        or not 0 <= stream_batch_window_seconds <= 1
    ):
        raise ValueError("stream_batch_window_seconds must be between 0 and 1 second")
    if type(stream_batch_max_events) is not int or not 1 <= stream_batch_max_events <= 100:
        raise ValueError("stream_batch_max_events must be between 1 and 100")
    if type(stream_gzip_enabled) is not bool:
        raise ValueError("stream_gzip_enabled must be boolean")
    if type(stream_max_events) is not int or not 1 <= stream_max_events <= 1000:
        raise ValueError("stream_max_events must be between 1 and 1000")
    if (
        isinstance(stream_max_duration_seconds, bool)
        or not isinstance(stream_max_duration_seconds, (int, float))
        or not math.isfinite(stream_max_duration_seconds)
        or not 1 <= stream_max_duration_seconds <= 60
    ):
        raise ValueError("stream_max_duration_seconds must be between 1 and 60 seconds")

    def app(environ: dict[str, Any], start_response: Callable) -> list[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        resolved_route = resolve_public_route("central", method, path)
        legacy_public_route = resolved_route is None or any(
            name.lower() == "deprecation" for name, _ in resolved_route.response_headers
        )
        if resolved_route is not None:
            path = resolved_route.internal_path
            start_response = with_response_headers(start_response, resolved_route.response_headers)
        if method == "GET" and path == "/healthz":
            return _response(start_response, "200 OK", service.store.health())
        worker_path = path == "/v1/worker" or path.startswith("/v1/worker/")
        if path.startswith("/v1/incidents") or path == "/v1/stream" or worker_path:
            origin = environ.get("HTTP_ORIGIN", "")
            cors_headers = []
            if origin and origin in allowed_browser_origins:
                cors_headers = [
                    ("Access-Control-Allow-Origin", origin),
                    ("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS"),
                    ("Access-Control-Allow-Headers", "Authorization, Content-Type, Last-Event-ID, Idempotency-Key"),
                    ("Vary", "Origin"),
                ]
            if worker_path and origin and not cors_headers:
                return _response(start_response, "403 Forbidden", {"error": "browser_origin_denied"})
            if method == "OPTIONS":
                if not cors_headers:
                    return _response(start_response, "403 Forbidden", {"error": "browser_origin_denied"})
                start_response("204 No Content", cors_headers)
                return []
            if method == "GET" and path == "/v1/stream":
                if environ.get("HTTP_ORIGIN") and not cors_headers:
                    return _response(start_response, "403 Forbidden", {"error": "browser_origin_denied"})
                try:
                    gzip_compressed = stream_gzip_enabled and accepts_gzip(environ.get("HTTP_ACCEPT_ENCODING", ""))
                    stream = stream_request(
                        service, environ, incident_manager=incident_manager,
                        batch_window_seconds=stream_batch_window_seconds,
                        max_batch_events=stream_batch_max_events,
                        gzip_enabled=gzip_compressed,
                        max_events=stream_max_events,
                        max_duration_seconds=stream_max_duration_seconds,
                    )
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
                response_headers = stream_headers(gzip_compressed=gzip_compressed)
                if cors_headers:
                    response_headers = [
                        (name, value) for name, value in response_headers if name.lower() != "vary"
                    ]
                    response_headers.extend(
                        (name, value) for name, value in cors_headers if name.lower() != "vary"
                    )
                    if any(name.lower() == "vary" for name, _value in cors_headers):
                        response_headers.append(("Vary", "Origin, Accept-Encoding"))
                start_response("200 OK", response_headers)
                return stream
            if incident_manager is None:
                status = "503 Service Unavailable" if worker_path else "404 Not Found"
                error = "worker_identity_unavailable" if worker_path else "not_found"
                return _response(start_response, status, {"error": error}, extra_headers=cors_headers)
            authorization = environ.get("HTTP_AUTHORIZATION", "")
            scheme, separator, credential = authorization.partition(" ") if isinstance(authorization, str) else ("", "", "")
            token = credential.strip() if separator and scheme.lower() == "bearer" else ""
            if not token:
                error = "worker_authentication_required" if worker_path else "incident_bearer_required"
                return _response(start_response, "401 Unauthorized", {"error": error}, extra_headers=cors_headers)
            try:
                if worker_path:
                    if method == "GET" and path == "/v1/worker/me":
                        return _response(start_response, "200 OK", incident_manager.worker_profile(token), extra_headers=cors_headers)
                    if method == "GET" and path == "/v1/worker/device":
                        scope = incident_manager.worker_device_scope(token)
                        snapshot = service.worker_device_snapshot(**scope)
                        if snapshot["freshness"] == "unknown":
                            state, detail = "unavailable", "No recent operational status is available."
                        elif snapshot["freshness"] == "stale" or snapshot["state"] != "current":
                            state, detail = "degraded", "The assigned device needs an operational status review."
                        else:
                            state, detail = "ready", "Latest operational status received."
                        return _response(
                            start_response, "200 OK",
                            {
                                "device_id": scope["device_id"],
                                "device_label": "Assigned helmet",
                                "state": state,
                                "detail": detail,
                                "source_label": "Synthetic operational status",
                            },
                            extra_headers=cors_headers,
                        )
                    if method == "GET" and path == "/v1/worker/alerts":
                        if legacy_public_route:
                            alerts = incident_manager.list_worker_alerts(token)
                            for alert in alerts:
                                alert["detail"] = f"Severity {alert['severity']}; current state {alert['state']}."
                            return _response(start_response, "200 OK", {"alerts": alerts}, extra_headers=cors_headers)
                        try:
                            query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
                            cursor_values = query.get("cursor", [])
                            limit_values = query.get("limit", ["100"])
                            if len(cursor_values) > 1 or len(limit_values) != 1:
                                raise ValueError("invalid worker alert cursor")
                            limit = int(limit_values[0])
                            if not 1 <= limit <= 200:
                                raise ValueError("invalid worker alert page size")
                            page = incident_manager.list_worker_alerts_page(
                                token,
                                cursor=cursor_values[0] if cursor_values else None,
                                limit=limit,
                            )
                        except CursorExpiredError:
                            raise
                        except (TypeError, ValueError):
                            return _response(
                                start_response, "400 Bad Request",
                                {"error": "invalid_worker_alert_cursor"},
                                extra_headers=cors_headers,
                            )
                        for alert in page["alerts"]:
                            alert["detail"] = f"Severity {alert['severity']}; current state {alert['state']}."
                        return _response(start_response, "200 OK", page, extra_headers=cors_headers)
                    worker_alert_prefix = "/v1/worker/alerts/"
                    acknowledgement_suffix = "/acknowledgements"
                    if method == "POST" and path.startswith(worker_alert_prefix) and path.endswith(acknowledgement_suffix):
                        alert_id = path[len(worker_alert_prefix):-len(acknowledgement_suffix)]
                        if not alert_id or "/" in alert_id:
                            return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                        raw_content_length = environ.get("CONTENT_LENGTH") or "0"
                        try:
                            content_length = int(raw_content_length)
                        except (TypeError, ValueError):
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        if content_length < 0:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        if content_length > 0:
                            try:
                                payload = _read_json_body(environ, max_body_bytes)
                            except OverflowError:
                                return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                            except ValueError:
                                return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                            if payload not in ({}, {"source": "worker-app"}):
                                return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.acknowledge_worker_alert(token, alert_id)
                        return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                    if method == "POST" and path == "/v1/worker/support-requests":
                        try:
                            payload = _read_json_body(environ, max_body_bytes)
                        except OverflowError:
                            return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                        except ValueError:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.create_worker_support_request(
                            token, payload, environ.get("HTTP_IDEMPOTENCY_KEY")
                        )
                        result["message"] = (
                            "Request accepted locally; no responder notification is configured."
                            if result["status"] in {"accepted", "queued"}
                            else "Support request status updated."
                        )
                        return _response(start_response, "201 Created" if not result["idempotent_replay"] else "200 OK", result, extra_headers=cors_headers)
                    support_prefix = "/v1/worker/support-requests/"
                    if method == "GET" and path.startswith(support_prefix):
                        request_id = path[len(support_prefix):]
                        if not request_id or "/" in request_id:
                            return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                        result = incident_manager.get_worker_support_request(token, request_id)
                        result["message"] = (
                            "Recipient acknowledgement confirmed."
                            if result["acknowledged"] else
                            "Delivery confirmed; recipient acknowledgement is pending."
                            if result["delivered"] else
                            "Request accepted; delivery is not confirmed."
                            if result["status"] in {"accepted", "queued"} else
                            "Support request delivery failed."
                        )
                        return _response(start_response, "200 OK", result, extra_headers=cors_headers)

                    if method == "GET" and path == "/v1/worker/privacy-summary":
                        return _response(start_response, "200 OK", incident_manager.get_worker_privacy_summary(token), extra_headers=cors_headers)
                    if method == "GET" and path == "/v1/worker/privacy-consents":
                        return _response(start_response, "200 OK", incident_manager.get_worker_privacy_consents(token), extra_headers=cors_headers)
                    if method == "POST" and path == "/v1/worker/privacy-consents":
                        try:
                            payload = _read_json_body(environ, max_body_bytes)
                        except OverflowError:
                            return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                        except ValueError:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.create_worker_privacy_consent(token, payload)
                        status = "200 OK" if result["idempotent_replay"] else "201 Created"
                        return _response(start_response, status, result, extra_headers=cors_headers)
                    consent_prefix = "/v1/worker/privacy-consents/"
                    consent_suffix = "/revocation"
                    if method == "POST" and path.startswith(consent_prefix) and path.endswith(consent_suffix):
                        consent_id = path[len(consent_prefix):-len(consent_suffix)]
                        if not consent_id or "/" in consent_id:
                            return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                        try:
                            payload = _read_json_body(environ, max_body_bytes)
                        except OverflowError:
                            return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                        except ValueError:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        if payload:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.revoke_worker_privacy_consent(token, consent_id)
                        return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                    if method == "POST" and path == "/v1/worker/data-rights/erasure-requests":
                        try:
                            payload = _read_json_body(environ, max_body_bytes)
                        except OverflowError:
                            return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                        except ValueError:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.create_worker_data_erasure_request(
                            token, payload, environ.get("HTTP_IDEMPOTENCY_KEY")
                        )
                        status = "200 OK" if result["idempotent_replay"] else "201 Created"
                        return _response(start_response, status, result, extra_headers=cors_headers)
                    erasure_prefix = "/v1/worker/data-rights/erasure-requests/"
                    if method == "GET" and path.startswith(erasure_prefix):
                        request_id = path[len(erasure_prefix):]
                        if not request_id or "/" in request_id:
                            return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                        result = incident_manager.get_worker_data_erasure_request(token, request_id)
                        return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                    if method == "GET" and path == "/v1/worker/privacy-preferences":
                        return _response(start_response, "200 OK", incident_manager.get_worker_privacy_preferences(token), extra_headers=cors_headers)
                    if method in {"PUT", "POST"} and path == "/v1/worker/privacy-preferences":
                        try:
                            payload = _read_json_body(environ, max_body_bytes)
                        except OverflowError:
                            return _response(start_response, "413 Payload Too Large", {"error": "worker_body_too_large"}, extra_headers=cors_headers)
                        except ValueError:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        if set(payload) != {"share_optional_diagnostics"}:
                            return _response(start_response, "400 Bad Request", {"error": "invalid_worker_request"}, extra_headers=cors_headers)
                        result = incident_manager.update_worker_privacy_preferences(
                            token, payload["share_optional_diagnostics"]
                        )
                        return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                    return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                if method == "GET" and path == "/v1/incidents":
                    if legacy_public_route:
                        return _response(
                            start_response, "200 OK",
                            {"incidents": incident_manager.list_incidents(token)},
                            extra_headers=cors_headers,
                        )
                    try:
                        query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
                        cursor_values = query.get("cursor", [])
                        limit_values = query.get("limit", ["100"])
                        if len(cursor_values) > 1 or len(limit_values) != 1:
                            raise ValueError("invalid incident cursor")
                        limit = int(limit_values[0])
                        if not 1 <= limit <= 200:
                            raise ValueError("invalid incident page size")
                        page = incident_manager.list_incidents_page(
                            token,
                            cursor=cursor_values[0] if cursor_values else None,
                            limit=limit,
                        )
                    except CursorExpiredError:
                        raise
                    except (TypeError, ValueError):
                        return _response(
                            start_response, "400 Bad Request",
                            {"error": "invalid_incident_cursor"},
                            extra_headers=cors_headers,
                        )
                    return _response(start_response, "200 OK", page, extra_headers=cors_headers)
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
                replay_parts = path[len(prefix):].split("/") if path.startswith(prefix) else []
                if (
                    method == "POST" and len(replay_parts) == 4
                    and replay_parts[1] == "notifications" and replay_parts[3] == "replay"
                ):
                    incident_id, notification_id_text = replay_parts[0], replay_parts[2]
                    if (
                        not incident_id or len(notification_id_text) > 18
                        or not notification_id_text.isascii() or not notification_id_text.isdecimal()
                    ):
                        return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
                    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
                    if content_type != "application/json":
                        return _response(start_response, "400 Bad Request", {"error": "invalid_notification_replay"}, extra_headers=cors_headers)
                    try:
                        length = int(environ.get("CONTENT_LENGTH") or "0")
                    except (TypeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_content_length"}, extra_headers=cors_headers)
                    if length <= 0 or length > max_body_bytes:
                        return _response(start_response, "413 Payload Too Large", {"error": "notification_replay_body_size_invalid"}, extra_headers=cors_headers)
                    raw = environ["wsgi.input"].read(length)
                    if len(raw) != length:
                        return _response(start_response, "400 Bad Request", {"error": "incomplete_body"}, extra_headers=cors_headers)
                    try:
                        replay_payload = json.loads(
                            raw.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
                        )
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_json"}, extra_headers=cors_headers)
                    if (
                        not isinstance(replay_payload, dict) or set(replay_payload) != {"reason_code"}
                        or not isinstance(replay_payload.get("reason_code"), str)
                    ):
                        return _response(start_response, "400 Bad Request", {"error": "invalid_notification_replay"}, extra_headers=cors_headers)
                    idempotency_key = environ.get("HTTP_IDEMPOTENCY_KEY")
                    if (
                        not isinstance(idempotency_key, str) or not idempotency_key.isascii()
                        or not 8 <= len(idempotency_key.strip()) <= 128
                    ):
                        return _response(start_response, "400 Bad Request", {"error": "idempotency_key_required"}, extra_headers=cors_headers)
                    result = incident_manager.replay_notification(
                        token, incident_id, int(notification_id_text),
                        reason_code=replay_payload["reason_code"],
                        idempotency_key=idempotency_key.strip(),
                    )
                    return _response(start_response, "200 OK", result, extra_headers=cors_headers)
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
                    if not isinstance(payload, dict) or set(payload) - {"action", "expected_version", "reason", "assignee_id"}:
                        return _response(start_response, "400 Bad Request", {"error": "invalid_transition"}, extra_headers=cors_headers)
                    idempotency_key = environ.get("HTTP_IDEMPOTENCY_KEY")
                    if (
                        not isinstance(idempotency_key, str)
                        or not idempotency_key.strip()
                        or len(idempotency_key.strip()) > 128
                    ):
                        return _response(start_response, "400 Bad Request", {"error": "idempotency_key_required"}, extra_headers=cors_headers)
                    result = incident_manager.transition(
                        token, incident_id, action=payload.get("action"),
                        expected_version=payload.get("expected_version"),
                        reason=payload.get("reason", ""), assignee_id=payload.get("assignee_id"),
                        idempotency_key=idempotency_key.strip(),
                    )
                    return _response(start_response, "200 OK", result, extra_headers=cors_headers)
                return _response(start_response, "404 Not Found", {"error": "not_found"}, extra_headers=cors_headers)
            except IncidentAuthenticationError:
                return _response(start_response, "401 Unauthorized", {"error": "worker_authentication_required"}, extra_headers=cors_headers)
            except IncidentServiceUnavailableError:
                return _response(start_response, "503 Service Unavailable", {"error": "worker_identity_unavailable"}, extra_headers=cors_headers)
            except IncidentAuthorizationError:
                error = "worker_scope_denied" if worker_path else "incident_scope_denied"
                return _response(start_response, "403 Forbidden", {"error": error}, extra_headers=cors_headers)
            except IncidentConflictError:
                error = "worker_request_conflict" if worker_path else "incident_conflict"
                return _response(start_response, "409 Conflict", {"error": error}, extra_headers=cors_headers)
            except IncidentError:
                error = "invalid_worker_request" if worker_path else "invalid_incident_request"
                return _response(start_response, "400 Bad Request", {"error": error}, extra_headers=cors_headers)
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
                trace = extract_trace_context({"traceparent": environ.get("HTTP_TRACEPARENT")})
                request_trace_id = trace.context.trace_id if trace.context is not None else None
                with start_span(
                    tracer, "central.event_batch_ingest",
                    traceparent=environ.get("HTTP_TRACEPARENT"),
                    attributes={"operation.name": "event_batch_ingest", "transport": "https"},
                ):
                    result = service.ingest_envelope(
                        certificate, envelope, raw_size=len(raw), request_trace_id=request_trace_id,
                    )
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
                if legacy_public_route:
                    return _response(start_response, "200 OK", service.fleet(certificate))
                try:
                    query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
                    cursor_values = query.get("cursor", [])
                    limit_values = query.get("limit", ["100"])
                    if len(cursor_values) > 1 or len(limit_values) != 1:
                        raise ValueError("invalid fleet cursor")
                    limit = int(limit_values[0])
                    if not 1 <= limit <= 200:
                        raise ValueError("invalid fleet page size")
                    page = service.fleet_page(
                        certificate,
                        cursor=cursor_values[0] if cursor_values else None,
                        limit=limit,
                    )
                except CursorExpiredError:
                    raise
                except (TypeError, ValueError):
                    return _response(start_response, "400 Bad Request", {"error": "invalid_fleet_cursor"})
                return _response(start_response, "200 OK", page)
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
                limit_values = query.get("limit", ["100"])
                if len(limit_values) != 1:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                try:
                    limit = int(limit_values[0])
                except ValueError:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                if not 1 <= limit <= 200:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_limit"})
                if legacy_public_route:
                    after_values = query.get("after_id", ["0"])
                    if len(after_values) != 1:
                        return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                    try:
                        after_id = int(after_values[0])
                    except ValueError:
                        return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                    return _response(
                        start_response, "200 OK",
                        service.replay(certificate, after_id=after_id, limit=limit),
                    )
                cursor_values = query.get("cursor", [])
                if len(cursor_values) > 1 or "after_id" in query:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
                tenant_id, site_id, current_snapshot = service.replay_snapshot(certificate)
                scope = f"central.events:{tenant_id}:{site_id}"
                after_id, snapshot_id = decode_cursor(
                    cursor_values[0] if cursor_values else None,
                    scope,
                    current_snapshot=current_snapshot,
                )
                page = service.replay(
                    certificate, after_id=after_id, snapshot_id=snapshot_id, limit=limit,
                )
                next_cursor = (
                    encode_cursor(scope, after=page["events"][-1]["id"], snapshot=snapshot_id)
                    if page["has_more"] and page["events"]
                    else None
                )
                return _response(start_response, "200 OK", {
                    "tenant_id": tenant_id,
                    "site_id": site_id,
                    "events": page["events"],
                    "next_cursor": next_cursor,
                })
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
        except CursorExpiredError:
            return _response(start_response, "410 Gone", {"error": "cursor_expired"})
        except CursorError:
            return _response(start_response, "400 Bad Request", {"error": "invalid_replay_cursor"})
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
