"""Bounded WSGI API for the mutual-TLS central Gateway service."""
from __future__ import annotations

import json
from typing import Any, Callable
from urllib.parse import parse_qs

from .service import CentralService
from .streaming_http import StreamCapacityError, stream_headers, stream_request
from .store import (CentralAuthorizationError, CentralConflictError,
                    CentralDeletedDeviceError, CentralError, CentralStorageError)

MAX_BODY_BYTES = 65536


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _response(start_response: Callable, status: str, payload: dict[str, Any]) -> list[bytes]:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    start_response(status, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
    ])
    return [body]


def create_app(service: CentralService, *, max_body_bytes: int = MAX_BODY_BYTES):
    if type(max_body_bytes) is not int or not 1024 <= max_body_bytes <= 4 * 1024 * 1024:
        raise ValueError("max_body_bytes must be between 1024 and 4 MiB")

    def app(environ: dict[str, Any], start_response: Callable) -> list[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if method == "GET" and path == "/healthz":
            return _response(start_response, "200 OK", service.store.health())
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
                return _response(start_response, "200 OK", result)
            if method == "GET" and path == "/v1/stream":
                try:
                    stream = stream_request(service, environ)
                except PermissionError:
                    return _response(start_response, "401 Unauthorized", {"error": "mutual_tls_identity_required"})
                except ValueError:
                    return _response(start_response, "400 Bad Request", {"error": "invalid_stream_cursor"})
                except StreamCapacityError:
                    return _response(start_response, "503 Service Unavailable", {"error": "stream_capacity_exhausted"})
                start_response("200 OK", stream_headers())
                return stream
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
