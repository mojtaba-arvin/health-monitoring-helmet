"""Small standard-library HTTP adapter; loopback-only unless a reviewed TLS proxy is used."""
from __future__ import annotations

import ipaddress
import json
from wsgiref.simple_server import make_server
from typing import Any, Callable

from .service import GatewayService
from .store import GatewayError


def create_app(service: GatewayService) -> Callable:
    def app(environ: dict[str, Any], start_response: Callable):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if method == "GET" and path == "/healthz":
            return _respond(start_response, "200 OK", {"status": "ok"})
        token = _bearer(environ.get("HTTP_AUTHORIZATION"))
        try:
            if method == "POST" and path == "/v1/events":
                length = int(environ.get("CONTENT_LENGTH") or "0")
                if length <= 0 or length > 4096:
                    raise GatewayError("invalid request size")
                body = environ["wsgi.input"].read(length)
                data = json.loads(body.decode("utf-8"))
                result = service.ingest(token, data)
                return _respond(start_response, "201 Created", result)
            parts = [part for part in path.split("/") if part]
            if len(parts) == 4 and parts[:2] == ["v1", "devices"] and parts[3] == "state" and method == "GET":
                return _respond(start_response, "200 OK", service.state(token, parts[2]))
            if len(parts) == 4 and parts[:2] == ["v1", "devices"] and parts[3] == "replay" and method == "GET":
                query = environ.get("QUERY_STRING", "")
                after = int(query.removeprefix("after_sequence=") or "0")
                return _respond(start_response, "200 OK", {"events": service.replay(token, parts[2], after_sequence=after)})
            if len(parts) == 3 and parts[:2] == ["v1", "devices"] and method == "DELETE":
                return _respond(start_response, "200 OK", service.delete(token, parts[2]))
            return _respond(start_response, "404 Not Found", {"error": "not_found"})
        except PermissionError:
            return _respond(start_response, "403 Forbidden", {"error": "access_denied"})
        except (GatewayError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return _respond(start_response, "400 Bad Request", {"error": "invalid_request"})

    return app


def _bearer(value: str | None) -> str | None:
    if not value or not value.startswith("Bearer "):
        return None
    return value[7:]


def _respond(start_response: Callable, status: str, value: dict[str, Any]):
    body = json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
    start_response(status, [("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(body))), ("Cache-Control", "no-store")])
    return [body]


def serve(service: GatewayService, host: str = "127.0.0.1", port: int = 8765) -> None:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("gateway bind host must be a loopback IP; remote TLS deployment is not configured") from exc
    if not loopback:
        raise ValueError("gateway binds to loopback only; remote access requires reviewed TLS/auth configuration")
    with make_server(host, port, create_app(service)) as server:
        server.serve_forever()
