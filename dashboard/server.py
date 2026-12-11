"""Serve dashboard assets and the gateway API from one loopback origin."""
from __future__ import annotations

import ipaddress
import mimetypes
import os
from pathlib import Path
from wsgiref.simple_server import make_server
from typing import Any, Callable

from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore
from gateway.http import create_app as create_gateway_app

ASSETS = {"index.html", "app.js", "styles.css"}
ROOT = Path(__file__).resolve().parent


def create_app(service: GatewayService) -> Callable:
    gateway_app = create_gateway_app(service)

    def app(environ: dict[str, Any], start_response: Callable):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        asset = "index.html" if path in {"/", "/index.html"} else path.removeprefix("/")
        if method == "GET" and asset in ASSETS:
            content = (ROOT / asset).read_bytes()
            content_type = mimetypes.guess_type(asset)[0] or "application/octet-stream"
            start_response("200 OK", [
                ("Content-Type", content_type),
                ("Content-Length", str(len(content))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("Content-Security-Policy", "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'"),
            ])
            return [content]
        return gateway_app(environ, start_response)

    return app


def service_from_environment() -> GatewayService:
    tenant = os.environ.get("GATEWAY_TENANT_ID", "")
    device = os.environ.get("GATEWAY_DEVICE_TOKEN", "")
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    privacy = os.environ.get("GATEWAY_PRIVACY_TOKEN", "")
    ttl = os.environ.get("GATEWAY_METADATA_TTL_SECONDS", "")
    if not all((tenant, device, operator, privacy, ttl)):
        raise SystemExit("configure tenant, role tokens, and finite metadata TTL before starting")
    try:
        retention = int(ttl)
    except ValueError as exc:
        raise SystemExit("GATEWAY_METADATA_TTL_SECONDS must be a positive integer") from exc
    if len({device, operator, privacy}) != 3:
        raise SystemExit("device, operator, and privacy tokens must be distinct")
    store = SQLiteStore(os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
                        retention_seconds=retention)
    return GatewayService(store, {
        device: Principal(tenant, "device", frozenset({"operational_telemetry"})),
        operator: Principal(tenant, "operator", frozenset({"view_operational_state", "replay_operational_state"})),
        privacy: Principal(tenant, "privacy_operator", frozenset({"delete_operational_metadata"})),
    })


def serve(service: GatewayService, host: str = "127.0.0.1", port: int = 8765) -> None:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("dashboard server must bind to a loopback IP") from exc
    if not loopback:
        raise ValueError("dashboard server is loopback-only; remote TLS is not configured")
    with make_server(host, port, create_app(service)) as server:
        server.serve_forever()


def main() -> None:
    service = service_from_environment()
    serve(service, host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
          port=int(os.environ.get("GATEWAY_PORT", "8765")))


if __name__ == "__main__":
    main()
