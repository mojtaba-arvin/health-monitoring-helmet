"""Loopback-only authenticated Prometheus text exporter."""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import socket
from typing import Any, Callable
from wsgiref.simple_server import WSGIServer, make_server

from .registry import MetricsRegistry, MetricsValidationError


class _IPv6WSGIServer(WSGIServer):
    address_family = socket.AF_INET6


MAX_OBSERVATION_BYTES = 4096
MIN_TOKEN_LENGTH = 32
METRICS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {value}")


def _loopback(remote_addr: Any) -> bool:
    if not isinstance(remote_addr, str):
        return False
    try:
        return ipaddress.ip_address(remote_addr).is_loopback
    except ValueError:
        return False


def _authorized(environ: dict[str, Any], token: str) -> bool:
    header = environ.get("HTTP_AUTHORIZATION", "")
    if not isinstance(header, str):
        return False
    scheme, separator, supplied = header.partition(" ")
    return bool(
        separator
        and scheme.lower() == "bearer"
        and supplied
        and hmac.compare_digest(supplied, token)
    )


def _response(
    start_response: Callable[..., Any],
    status: str,
    body: bytes,
    content_type: str = "text/plain; charset=utf-8",
    extra_headers: list[tuple[str, str]] | None = None,
) -> list[bytes]:
    headers = [
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    start_response(status, headers)
    return [body]


def _read_observation(environ: dict[str, Any]) -> dict[str, Any]:
    content_type = str(environ.get("CONTENT_TYPE", "")).split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise ValueError("application/json is required")
    raw_length = environ.get("CONTENT_LENGTH")
    if not isinstance(raw_length, str) or not raw_length.isdecimal():
        raise ValueError("a bounded Content-Length is required")
    length = int(raw_length)
    if not 1 <= length <= MAX_OBSERVATION_BYTES:
        raise ValueError("observation body length is outside the limit")
    stream = environ.get("wsgi.input")
    if stream is None:
        raise ValueError("request body is unavailable")
    raw = stream.read(length)
    if not isinstance(raw, bytes) or len(raw) != length:
        raise ValueError("request body is incomplete")
    payload = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_constant,
    )
    if not isinstance(payload, dict):
        raise ValueError("observation must be a JSON object")
    return payload


def _apply_observation(registry: MetricsRegistry, payload: dict[str, Any]) -> None:
    operation = payload.get("operation")
    if not isinstance(operation, str):
        raise ValueError("operation is required")
    expected_fields = {
        "record_ingest": {"operation", "source_class"},
        "observe_stage_latency": {"operation", "source_class", "stage", "seconds"},
        "observe_trace": {"operation", "source_class", "durations_ms"},
        "set_device_counts": {"operation", "source_class", "online", "offline"},
        "set_outbox_depth": {"operation", "component", "depth"},
        "record_schema_error": {"operation", "component", "source_class"},
        "record_alert_feedback": {"operation", "source_class"},
    }
    expected = expected_fields.get(operation)
    if expected is None or set(payload) != expected:
        raise ValueError("unknown operation or unexpected observation fields")
    if operation == "record_ingest":
        registry.record_ingest(payload["source_class"])
    elif operation == "observe_stage_latency":
        registry.observe_stage_latency(
            payload["source_class"], payload["stage"], payload["seconds"]
        )
    elif operation == "observe_trace":
        durations = payload["durations_ms"]
        if not isinstance(durations, dict):
            raise ValueError("durations_ms must be an object")
        registry.observe_stage_latencies_ms(payload["source_class"], durations)
    elif operation == "set_device_counts":
        registry.set_device_counts(
            payload["source_class"], payload["online"], payload["offline"]
        )
    elif operation == "set_outbox_depth":
        registry.set_outbox_depth(payload["component"], payload["depth"])
    elif operation == "record_schema_error":
        registry.record_schema_error(payload["component"], payload["source_class"])
    elif operation == "record_alert_feedback":
        registry.record_alert_feedback(payload["source_class"])


def create_app(
    *,
    token: str,
    registry: MetricsRegistry | None = None,
) -> Callable[..., Any]:
    """Create the WSGI app; the token is mandatory for both scrape and writes."""
    if not isinstance(token, str) or len(token) < MIN_TOKEN_LENGTH or any(
        character.isspace() for character in token
    ):
        raise ValueError(
            "METRICS_SCRAPE_TOKEN must contain at least 32 non-whitespace characters"
        )
    metrics = registry if registry is not None else MetricsRegistry()

    def app(
        environ: dict[str, Any],
        start_response: Callable[..., Any],
    ) -> list[bytes]:
        if not _loopback(environ.get("REMOTE_ADDR")):
            return _response(
                start_response, "403 Forbidden", b"loopback access only\n"
            )
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = environ.get("PATH_INFO", "/")
        if path == "/healthz":
            if method != "GET":
                return _response(
                    start_response,
                    "405 Method Not Allowed",
                    b"method not allowed\n",
                    extra_headers=[("Allow", "GET")],
                )
            return _response(start_response, "200 OK", b"ok\n")
        if path == "/metrics":
            if method != "GET":
                return _response(
                    start_response,
                    "405 Method Not Allowed",
                    b"method not allowed\n",
                    extra_headers=[("Allow", "GET")],
                )
            if not _authorized(environ, token):
                return _response(
                    start_response,
                    "401 Unauthorized",
                    b"authorization required\n",
                    extra_headers=[("WWW-Authenticate", "Bearer")],
                )
            return _response(
                start_response,
                "200 OK",
                metrics.render().encode("utf-8"),
                METRICS_CONTENT_TYPE,
            )
        if path == "/observe":
            if method != "POST":
                return _response(
                    start_response,
                    "405 Method Not Allowed",
                    b"method not allowed\n",
                    extra_headers=[("Allow", "POST")],
                )
            if not _authorized(environ, token):
                return _response(
                    start_response,
                    "401 Unauthorized",
                    b"authorization required\n",
                    extra_headers=[("WWW-Authenticate", "Bearer")],
                )
            try:
                payload = _read_observation(environ)
                _apply_observation(metrics, payload)
            except (
                MetricsValidationError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                ValueError,
                TypeError,
                OverflowError,
                RecursionError,
            ):
                return _response(
                    start_response,
                    "400 Bad Request",
                    b"invalid metrics observation\n",
                )
            return _response(start_response, "204 No Content", b"")
        return _response(start_response, "404 Not Found", b"not found\n")

    return app


def run_server() -> None:
    token = os.environ.get("METRICS_SCRAPE_TOKEN", "")
    if len(token) < MIN_TOKEN_LENGTH or any(character.isspace() for character in token):
        raise RuntimeError(
            "METRICS_SCRAPE_TOKEN must be set to at least 32 non-whitespace characters"
        )
    host = os.environ.get("METRICS_EXPORTER_HOST", "127.0.0.1")
    try:
        if not ipaddress.ip_address(host).is_loopback:
            raise ValueError
    except ValueError as exc:
        raise RuntimeError(
            "METRICS_EXPORTER_HOST must be a loopback IP address"
        ) from exc
    try:
        port = int(os.environ.get("METRICS_EXPORTER_PORT", "9464"))
    except ValueError as exc:
        raise RuntimeError("METRICS_EXPORTER_PORT must be an integer") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("METRICS_EXPORTER_PORT must be between 1 and 65535")
    server_class = _IPv6WSGIServer if ":" in host else WSGIServer
    with make_server(
        host,
        port,
        create_app(token=token),
        server_class=server_class,
    ) as server:
        server.serve_forever()


if __name__ == "__main__":
    run_server()
