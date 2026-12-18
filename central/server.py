"""Run the central WSGI service with mandatory mutual TLS."""
from __future__ import annotations

import hashlib
import os
import ssl
from wsgiref.simple_server import WSGIRequestHandler, ThreadingWSGIServer, make_server

from .app import create_app
from .service import CentralService
from .store import CentralStore


class MutualTLSRequestHandler(WSGIRequestHandler):
    def get_environ(self):
        environ = super().get_environ()
        certificate = self.connection.getpeercert(binary_form=True)
        if certificate:
            environ["central.client_cert_sha256"] = hashlib.sha256(certificate).hexdigest()
        return environ


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} must be configured explicitly")
    return value


def main() -> None:
    store = CentralStore(
        _required("CENTRAL_DB_PATH"),
        retention_seconds=int(_required("CENTRAL_RETENTION_SECONDS")),
        tombstone_retention_seconds=int(_required("CENTRAL_TOMBSTONE_TTL_SECONDS")),
    )
    service = CentralService(
        store,
        max_batch_events=int(os.environ.get("CENTRAL_MAX_BATCH_EVENTS", "100")),
        max_batch_bytes=int(os.environ.get("CENTRAL_MAX_BATCH_BYTES", "65536")),
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_cert_chain(_required("CENTRAL_SERVER_CERT_FILE"), _required("CENTRAL_SERVER_KEY_FILE"))
    context.load_verify_locations(cafile=_required("CENTRAL_CLIENT_CA_FILE"))
    host = os.environ.get("CENTRAL_HOST", "127.0.0.1")
    port = int(os.environ.get("CENTRAL_PORT", "9443"))
    server = make_server(host, port, create_app(service), server_class=ThreadingWSGIServer,
                         handler_class=MutualTLSRequestHandler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
