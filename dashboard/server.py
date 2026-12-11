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


def create_app(service: GatewayService, *, rate_limit_per_minute: int = 60) -> Callable:
    gateway_app = create_gateway_app(service, rate_limit_per_minute=rate_limit_per_minute)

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
                ("Content-Security-Policy", "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"),
            ])
            return [content]
        return gateway_app(environ, start_response)

    return app


def service_from_environment() -> GatewayService:
    tenant = os.environ.get("GATEWAY_TENANT_ID", "").strip()
    device = os.environ.get("GATEWAY_DEVICE_TOKEN", "")
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    privacy = os.environ.get("GATEWAY_PRIVACY_TOKEN", "")
    device_ids = frozenset(
        item.strip() for item in os.environ.get("GATEWAY_DEVICE_IDS", "").split(",") if item.strip()
    )
    ttl = os.environ.get("GATEWAY_METADATA_TTL_SECONDS", "")
    tombstone_ttl = os.environ.get("GATEWAY_TOMBSTONE_TTL_SECONDS", "")
    if not all((tenant, device, operator, privacy, device_ids, ttl, tombstone_ttl)):
        raise SystemExit("configure tenant, distinct role tokens, device scopes, and both finite TTLs")
    try:
        retention = int(ttl)
        tombstone_retention = int(tombstone_ttl)
    except ValueError as exc:
        raise SystemExit("metadata and tombstone TTLs must be positive integers") from exc
    if retention <= 0 or tombstone_retention < retention:
        raise SystemExit("tombstone TTL must be positive and at least the metadata TTL")
    if len({device, operator, privacy}) != 3:
        raise SystemExit("device, operator, and privacy tokens must be distinct")
    if any(len(token) < 32 for token in (device, operator, privacy)):
        raise SystemExit("each role token must contain at least 32 characters")
    store = SQLiteStore(
        os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
        retention_seconds=retention,
        tombstone_retention_seconds=tombstone_retention,
    )
    stale_raw = os.environ.get("GATEWAY_STALE_AFTER_SECONDS", "")
    if stale_raw and (not stale_raw.isdigit() or int(stale_raw) <= 0):
        raise SystemExit("GATEWAY_STALE_AFTER_SECONDS must be positive when supplied")
    return GatewayService(store, {
        device: Principal(tenant, "device", frozenset({"operational_telemetry"}), device_ids),
        operator: Principal(
            tenant, "operator",
            frozenset({"view_operational_state", "replay_operational_state"}), device_ids,
        ),
        privacy: Principal(
            tenant, "privacy_operator", frozenset({"delete_operational_metadata"}), device_ids,
        ),
    }, stale_after_seconds=int(stale_raw) if stale_raw else None)


def serve(
    service: GatewayService,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    rate_limit_per_minute: int = 60,
) -> None:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("dashboard server must bind to a loopback IP") from exc
    if not loopback:
        raise ValueError("dashboard server is loopback-only; remote TLS is not configured")
    with make_server(host, port, create_app(service, rate_limit_per_minute=rate_limit_per_minute)) as server:
        server.serve_forever()


def main() -> None:
    service = service_from_environment()
    rate_limit = int(os.environ.get("GATEWAY_RATE_LIMIT_PER_MINUTE", "60"))
    serve(
        service,
        host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
        port=int(os.environ.get("GATEWAY_PORT", "8765")),
        rate_limit_per_minute=rate_limit,
    )


if __name__ == "__main__":
    main()
