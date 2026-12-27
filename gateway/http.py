"""Bounded standard-library WSGI API with default-deny auth and rate limiting."""
from __future__ import annotations

import ipaddress
import json
import logging
import sqlite3
import time
from collections.abc import Callable
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import make_server

from api.cursors import CursorError, CursorExpiredError
from api.versioning import resolve_public_route, with_response_headers
from observability.logging import bind_log_context, log_event
from observability.tracing import extract_trace_context, start_span, trace_context_from_span, tracing_from_environment
from .service import GatewayService
from .store import ConflictError, DeviceDeletedError, GatewayError, QueueFullError

MAX_BODY_BYTES = 4096
MAX_SENSOR_WINDOW_BODY_BYTES = 65_536


def _bearer(value: str | None) -> str | None:
    if not value:
        return None
    scheme, separator, token = value.partition(" ")
    return token if separator == " " and scheme.lower() == "bearer" and token else None

def _required_idempotency_key(environ: dict[str, Any]) -> str:
    value = environ.get("HTTP_IDEMPOTENCY_KEY")
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 128:
        raise GatewayError("Idempotency-Key header is required and must contain 1 to 128 characters")
    return value.strip()


def _json_body(environ: dict[str, Any], *, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
    if environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != "application/json":
        raise GatewayError("Content-Type must be application/json")
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError as exc:
        raise GatewayError("invalid content length") from exc
    if length <= 0 or length > max_bytes:
        raise GatewayError("request body is empty or exceeds the size limit")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise GatewayError("request body length mismatch")

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise GatewayError("request body must be strict UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise GatewayError("request body must be a JSON object")
    return value


def _respond(start_response: Callable, status: HTTPStatus, value: dict[str, Any]):
    body = json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
    ]
    start_response(f"{status.value} {status.phrase}", headers)
    return [body]



def _check_origin(environ: dict[str, Any]) -> bool:
    """Reject cross-origin browser mutations; return whether a browser Origin was supplied."""
    origin = environ.get("HTTP_ORIGIN")
    allowed_origins = environ.get("gateway.allowed_origins")
    if allowed_origins is not None and not origin:
        raise PermissionError("remote mutations require an explicit Origin")
    if not origin:
        return False
    host = str(environ.get("HTTP_HOST", ""))
    if allowed_origins is not None:
        if origin not in allowed_origins:
            raise PermissionError("origin is not allow-listed")
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != host.lower()
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise PermissionError("invalid allow-listed request origin")
        return True
    scheme = str(environ.get("wsgi.url_scheme", "http"))
    if not host or origin != f"{scheme}://{host}":
        raise PermissionError("cross-origin request denied")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or parsed.path or parsed.query or parsed.fragment:
        raise PermissionError("invalid request origin")
    hostname = parsed.hostname or ""
    if hostname.lower() != "localhost":
        try:
            if not ipaddress.ip_address(hostname).is_loopback:
                raise PermissionError("non-loopback request origin denied")
        except ValueError as exc:
            raise PermissionError("non-loopback request origin denied") from exc
    return True


def _require_session_csrf(
    service: GatewayService,
    token: str | None,
    environ: dict[str, Any],
    origin_present: bool,
) -> None:
    if origin_present and service.is_session_token(token):
        if not service.validate_csrf(token, environ.get("HTTP_X_CSRF_TOKEN")):
            raise PermissionError("CSRF validation failed")

def create_app(
    service: GatewayService,
    *,
    rate_limit_per_minute: int = 60,
    clock=time.time,
) -> Callable:
    if type(rate_limit_per_minute) is not int or rate_limit_per_minute <= 0:
        raise GatewayError("rate_limit_per_minute must be positive")
    try:
        tracer = tracing_from_environment("gateway").get_tracer("health-monitoring-helmet.gateway")
    except RuntimeError:
        tracer = None

    def app(environ: dict[str, Any], start_response: Callable):
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = str(environ.get("PATH_INFO", "/"))
        resolved_route = resolve_public_route("gateway", method, path)
        legacy_public_route = resolved_route is None or any(
            name.lower() == "deprecation" for name, _ in resolved_route.response_headers
        )
        if resolved_route is not None:
            path = resolved_route.internal_path
            start_response = with_response_headers(start_response, resolved_route.response_headers)
        if method == "GET" and path == "/healthz":
            try:
                mode = service.store.journal_mode()
                if mode != "wal":
                    raise sqlite3.DatabaseError("SQLite WAL mode is unavailable")
                return _respond(start_response, HTTPStatus.OK, {"status": "ok", "storage": "sqlite-wal"})
            except sqlite3.Error:
                return _respond(start_response, HTTPStatus.SERVICE_UNAVAILABLE, {"status": "unavailable"})
        token = _bearer(environ.get("HTTP_AUTHORIZATION"))
        minute = int(clock() // 60)
        subject = service.rate_limit_subject(token)
        keys = [(str(environ.get("gateway.client_ip", environ.get("REMOTE_ADDR", "unknown"))), subject, minute)]
        if subject.startswith("user:"):
            keys.append(("global-user", subject, minute))
        elif subject.startswith("device:"):
            keys.append(("global-device", subject, minute))
        if not service.store.consume_rate_limit(keys, rate_limit_per_minute):
            return _respond(start_response, HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limit_exceeded"})
        try:
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                origin_present = _check_origin(environ)
                _require_session_csrf(service, token, environ, origin_present)
            if method == "POST" and path == "/v1/sessions":
                body = _json_body(environ)
                if set(body) != {"user_id", "password"}:
                    raise GatewayError("session request requires only user_id and password")
                credentials = service.issue_session(body["user_id"], body["password"])
                return _respond(start_response, HTTPStatus.CREATED, credentials.as_dict())
            if method == "POST" and path == "/v1/sessions/rotate":
                if _json_body(environ) != {}:
                    raise GatewayError("session rotation body must be an empty JSON object")
                csrf = environ.get("HTTP_X_CSRF_TOKEN")
                idempotency_key = _required_idempotency_key(environ)
                credentials = service.rotate_session(
                    token, csrf, idempotency_key=idempotency_key
                )
                return _respond(start_response, HTTPStatus.OK, credentials.as_dict())
            if method == "DELETE" and path == "/v1/sessions/current":
                service.revoke_session(token, environ.get("HTTP_X_CSRF_TOKEN"))
                return _respond(start_response, HTTPStatus.OK, {"revoked": True})
            if method == "POST" and path == "/v1/users":
                body = _json_body(environ)
                allowed = {"user_id", "tenant_id", "role", "password", "purposes", "device_ids", "profile_ids", "site_ids"}
                required = {"user_id", "tenant_id", "role", "password", "purposes"}
                if set(body) - allowed or not required <= set(body):
                    raise GatewayError("user provisioning request has missing or unknown fields")
                for name in ("purposes", "device_ids", "profile_ids", "site_ids"):
                    if name in body and (
                        not isinstance(body[name], list)
                        or any(not isinstance(value, str) for value in body[name])
                    ):
                        raise GatewayError(f"{name} must be an array of opaque identifiers")
                user_spec = {
                    **body,
                    "purposes": frozenset(body["purposes"]),
                    "device_ids": frozenset(body.get("device_ids", [])),
                    "profile_ids": frozenset(body.get("profile_ids", [])),
                    "site_ids": frozenset(body.get("site_ids", [])),
                }
                idempotency_key = _required_idempotency_key(environ)
                user = service.provision_user(
                    token, user_spec, idempotency_key=idempotency_key
                )
                return _respond(start_response, HTTPStatus.CREATED, user)
            if method == "DELETE" and path.startswith("/v1/users/"):
                user_id = path.removeprefix("/v1/users/")
                if not user_id or "/" in user_id:
                    raise GatewayError("user identifier is invalid")
                result = service.disable_user(token, user_id)
                return _respond(start_response, HTTPStatus.OK, result)
            if method == "POST" and path == "/v1/events":
                trace = extract_trace_context({"traceparent": environ.get("HTTP_TRACEPARENT")})
                body = _json_body(environ)
                with start_span(
                    tracer, "gateway.event_ingest",
                    traceparent=environ.get("HTTP_TRACEPARENT"),
                    attributes={"operation.name": "event_ingest", "transport": "http", "trace.context_status": trace.status},
                ) as span:
                    current_trace = trace_context_from_span(span) or trace.context
                    trace_id = current_trace.trace_id if current_trace is not None else None
                    traceparent = current_trace.traceparent if current_trace is not None else None
                    with bind_log_context(
                        correlation_id=trace_id, trace_id=trace_id,
                        source_class="synthetic", origin="gateway",
                    ):
                        result = service.ingest(token, body, trace_id=trace_id, traceparent=traceparent)
                        status = HTTPStatus.OK if result["duplicate"] else HTTPStatus.CREATED
                        log_event(
                            logging.getLogger(__name__), logging.INFO,
                            service="gateway", component="gateway.http",
                            event="telemetry.ingest.accepted",
                            message="Telemetry event durably committed",
                            attributes={
                                "operation": "event_ingest",
                                "outcome": "duplicate" if result["duplicate"] else "accepted",
                                "status_code": status.value,
                                "event_count": 1,
                            },
                            source_class="synthetic", origin="gateway",
                        )
                return _respond(start_response, status, result)
            if method == "GET" and path == "/v1/dead-letters":
                query = parse_qs(str(environ.get("QUERY_STRING", "")))
                values = query.get("limit", ["50"])
                if len(values) != 1 or not values[0].isdigit() or not 1 <= int(values[0]) <= 100:
                    raise GatewayError("dead-letter limit must be one integer from 1 to 100")
                return _respond(
                    start_response, HTTPStatus.OK,
                    service.inspect_dead_letters(token, limit=int(values[0])),
                )
            parts = [part for part in path.split("/") if part]
            if (
                method == "POST" and len(parts) == 4
                and parts[:2] == ["v1", "dead-letters"] and parts[3] == "replay"
            ):
                body = _json_body(environ)
                if set(body) != {"reason_code"}:
                    raise GatewayError("dead-letter replay requires only reason_code")
                result = service.replay_dead_letter(
                    token, parts[2], reason_code=body["reason_code"],
                    idempotency_key=_required_idempotency_key(environ),
                )
                status = HTTPStatus.ACCEPTED if result["replayed"] else HTTPStatus.OK
                return _respond(start_response, status, result)
            if method == "POST" and path == "/v1/sensor-windows":
                trace = extract_trace_context({"traceparent": environ.get("HTTP_TRACEPARENT")})
                body = _json_body(environ, max_bytes=MAX_SENSOR_WINDOW_BODY_BYTES)
                with start_span(
                    tracer, "gateway.sensor_window_ingest",
                    traceparent=environ.get("HTTP_TRACEPARENT"),
                    attributes={"operation.name": "sensor_window_ingest", "event.source": "synthetic", "transport": "http", "trace.context_status": trace.status},
                ) as span:
                    current_trace = trace_context_from_span(span) or trace.context
                    trace_id = current_trace.trace_id if current_trace is not None else None
                    traceparent = current_trace.traceparent if current_trace is not None else None
                    with bind_log_context(
                        correlation_id=trace_id, trace_id=trace_id,
                        source_class="synthetic", origin="gateway",
                    ):
                        result = service.ingest_sensor_window(
                            token, body, trace_id=trace_id, traceparent=traceparent,
                        )
                        status = HTTPStatus.OK if result["duplicate"] else HTTPStatus.CREATED
                        log_event(
                            logging.getLogger(__name__), logging.INFO,
                            service="gateway", component="gateway.http",
                            event="telemetry.window.accepted",
                            message="Sensor window durably committed",
                            attributes={
                                "operation": "sensor_window_ingest",
                                "outcome": "duplicate" if result["duplicate"] else "accepted",
                                "status_code": status.value,
                                "event_count": 1,
                            },
                            source_class="synthetic", origin="gateway",
                        )
                return _respond(start_response, status, result)
            if len(parts) == 4 and parts[:2] == ["v1", "devices"] and parts[3] == "state" and method == "GET":
                return _respond(start_response, HTTPStatus.OK, service.state(token, parts[2]))
            if len(parts) == 4 and parts[:2] == ["v1", "devices"] and parts[3] == "replay" and method == "GET":
                query = parse_qs(str(environ.get("QUERY_STRING", "")))
                if legacy_public_route:
                    values = query.get("after_sequence", ["0"])
                    if len(values) != 1 or not values[0].isdigit():
                        raise GatewayError("after_sequence must be a non-negative integer")
                    events = service.replay(token, parts[2], after_sequence=int(values[0]))
                    return _respond(start_response, HTTPStatus.OK, {
                        "device_id": parts[2],
                        "events": events,
                        "ordering": "device-sequence-ascending",
                        "replay_is_read_only": True,
                    })
                cursor_values = query.get("cursor", [])
                limit_values = query.get("limit", ["100"])
                if (
                    len(cursor_values) > 1 or len(limit_values) != 1
                    or not limit_values[0].isdigit() or not 1 <= int(limit_values[0]) <= 200
                    or "after_sequence" in query
                ):
                    raise GatewayError("canonical replay requires one opaque cursor and a limit from 1 to 200")
                page = service.replay_page(
                    token, parts[2],
                    cursor=cursor_values[0] if cursor_values else None,
                    limit=int(limit_values[0]),
                )
                return _respond(start_response, HTTPStatus.OK, {
                    "device_id": parts[2],
                    "events": page["events"],
                    "next_cursor": page["next_cursor"],
                    "ordering": "device-sequence-ascending",
                    "replay_is_read_only": True,
                })
            if len(parts) == 4 and parts[:2] == ["v1", "devices"] and parts[3] == "sensor-replay" and method == "GET":
                query = parse_qs(str(environ.get("QUERY_STRING", "")))
                boot_values = query.get("boot_id", [])
                limit_values = query.get("limit", ["100"])
                if len(boot_values) != 1 or len(limit_values) != 1 or not limit_values[0].isdigit():
                    raise GatewayError("sensor replay requires one boot_id and a valid limit")
                limit = int(limit_values[0])
                if not 1 <= limit <= 200:
                    raise GatewayError("sensor replay limit must be from 1 to 200")
                if legacy_public_route:
                    sequence_values = query.get("after_sequence", ["0"])
                    if len(sequence_values) != 1 or not sequence_values[0].isdigit():
                        raise GatewayError("after_sequence must be a non-negative integer")
                    sensor_windows = service.replay_sensor_windows(
                        token, parts[2], boot_values[0],
                        after_sequence=int(sequence_values[0]), limit=limit,
                    )
                    return _respond(start_response, HTTPStatus.OK, {
                        "device_id": parts[2],
                        "boot_id": boot_values[0],
                        "windows": sensor_windows,
                        "ordering": "boot-sequence-ascending",
                        "replay_is_read_only": True,
                    })
                cursor_values = query.get("cursor", [])
                if len(cursor_values) > 1 or "after_sequence" in query:
                    raise GatewayError("canonical sensor replay accepts only one opaque cursor")
                page = service.replay_sensor_windows_page(
                    token, parts[2], boot_values[0],
                    cursor=cursor_values[0] if cursor_values else None,
                    limit=limit,
                )
                return _respond(start_response, HTTPStatus.OK, {
                    "device_id": parts[2],
                    "boot_id": boot_values[0],
                    "windows": page["windows"],
                    "next_cursor": page["next_cursor"],
                    "ordering": "boot-sequence-ascending",
                    "replay_is_read_only": True,
                })
            if len(parts) == 3 and parts[:2] == ["v1", "devices"] and method == "DELETE":
                return _respond(start_response, HTTPStatus.OK, service.delete(token, parts[2]))
            return _respond(start_response, HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except CursorExpiredError as exc:
            return _respond(start_response, HTTPStatus.GONE, {"error": str(exc)})
        except CursorError as exc:
            return _respond(start_response, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except PermissionError:
            return _respond(start_response, HTTPStatus.FORBIDDEN, {"error": "access_denied"})
        except QueueFullError:
            return _respond(start_response, HTTPStatus.SERVICE_UNAVAILABLE, {"error": "delivery_backpressure"})
        except DeviceDeletedError as exc:
            return _respond(start_response, HTTPStatus.GONE, {"error": str(exc)})
        except ConflictError as exc:
            return _respond(start_response, HTTPStatus.CONFLICT, {"error": str(exc)})
        except GatewayError as exc:
            return _respond(start_response, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except sqlite3.Error:
            return _respond(start_response, HTTPStatus.SERVICE_UNAVAILABLE, {"error": "storage_unavailable"})

    return app


def serve(
    service: GatewayService,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    rate_limit_per_minute: int = 60,
    remote_config=None,
) -> None:
    if remote_config is not None:
        from .deployment import serve_remote
        if host != remote_config.bind_host or port != remote_config.port:
            raise ValueError("remote deployment bind settings must match the explicit deployment profile")
        serve_remote(
            create_app(service, rate_limit_per_minute=rate_limit_per_minute),
            remote_config,
        )
        return
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("gateway bind host must be a loopback IP") from exc
    if not loopback:
        raise ValueError("gateway binds to loopback only; remote access requires an explicit TLS deployment profile")
    with make_server(host, port, create_app(service, rate_limit_per_minute=rate_limit_per_minute)) as server:
        server.serve_forever()
