"""Same-origin static dashboard and fixed loopback read-only API proxy."""
from __future__ import annotations

import ipaddress
import os
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, urlopen

DASHBOARD = Path(__file__).resolve().parent
DEVICE_ROUTE = re.compile(r"^/v1/devices/[A-Za-z0-9][A-Za-z0-9._-]{0,63}/(state|replay)$")


def allowed_proxy_path(path: str) -> bool:
    parsed = urlsplit(path)
    if not DEVICE_ROUTE.fullmatch(parsed.path):
        return False
    if parsed.query:
        values = parse_qs(parsed.query, strict_parsing=True)
        if set(values) != {"after_sequence"} or len(values["after_sequence"]) != 1:
            return False
        if not values["after_sequence"][0].isdigit():
            return False
    return True


def create_server(*, host: str = "127.0.0.1", port: int = 8766,
                  gateway_port: int = 8765) -> ThreadingHTTPServer:
    try:
        if not ipaddress.ip_address(host).is_loopback:
            raise ValueError("dashboard proxy binds to loopback only")
    except ValueError as exc:
        if "loopback only" in str(exc):
            raise
        raise ValueError("dashboard proxy binds to a loopback IP only") from exc
    if type(gateway_port) is not int or not 1 <= gateway_port <= 65535:
        raise ValueError("gateway_port must be a valid TCP port")

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(DASHBOARD), **kwargs)

        def log_message(self, format, *args):
            # Avoid retaining device identifiers or query metadata in access logs.
            return

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path.startswith("/v1/"):
                if not allowed_proxy_path(self.path):
                    self.send_error(404)
                    return
                authorization = self.headers.get("Authorization", "")
                if not authorization.startswith("Bearer ") or len(authorization) < 39:
                    self.send_error(401)
                    return
                target = f"http://127.0.0.1:{gateway_port}{self.path}"
                request = Request(target, headers={
                    "Authorization": authorization,
                    "Accept": "application/json",
                }, method="GET")
                try:
                    with urlopen(request, timeout=5) as response:
                        status = response.status
                        content_type = response.headers.get("Content-Type", "application/json")
                        body = response.read(64 * 1024 + 1)
                except HTTPError as exc:
                    status = exc.code
                    content_type = exc.headers.get("Content-Type", "application/json")
                    body = exc.read(64 * 1024 + 1)
                except URLError:
                    self.send_error(502, "local gateway unavailable")
                    return
                if len(body) > 64 * 1024:
                    self.send_error(502, "gateway response exceeds proxy limit")
                    return
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path not in {"/", "/index.html", "/app.js", "/styles.css"}:
                self.send_error(404)
                return
            if parsed.path == "/":
                self.path = "/index.html"
            super().do_GET()

        def do_POST(self):
            self.send_error(405)

        def do_PUT(self):
            self.send_error(405)

        def do_DELETE(self):
            self.send_error(405)

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    port = int(os.environ.get("HELMET_DASHBOARD_PORT", "8766"))
    gateway_port = int(os.environ.get("HELMET_GATEWAY_PORT", "8765"))
    with create_server(port=port, gateway_port=gateway_port) as server:
        print(f"dashboard listening on http://127.0.0.1:{port}")
        server.serve_forever()


if __name__ == "__main__":
    main()
