"""Run the central WSGI service with mandatory mutual TLS."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import ssl
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server

from .app import create_app
from .service import CentralService
from .store import CentralStore


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16
    max_concurrent_requests = 16

    def __init__(self, *args, **kwargs):
        self._request_slots = threading.BoundedSemaphore(self.max_concurrent_requests)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._request_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._request_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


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


def _store() -> CentralStore:
    return CentralStore(
        _required("CENTRAL_DB_PATH"),
        retention_seconds=int(_required("CENTRAL_RETENTION_SECONDS")),
        tombstone_retention_seconds=int(_required("CENTRAL_TOMBSTONE_TTL_SECONDS")),
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Self-hosted central Gateway service")
    commands = parser.add_subparsers(dest="command")
    provision = commands.add_parser("provision", help="register one site Gateway from trusted local administration")
    provision.add_argument("--tenant", required=True)
    provision.add_argument("--site", required=True)
    provision.add_argument("--gateway", required=True)
    provision.add_argument("--certificate-sha256", required=True)
    rotate = commands.add_parser("rotate-certificate", help="rotate a site's client certificate with revision fencing")
    rotate.add_argument("--tenant", required=True)
    rotate.add_argument("--site", required=True)
    rotate.add_argument("--gateway", required=True)
    rotate.add_argument("--certificate-sha256", required=True)
    rotate.add_argument("--expected-revision", required=True, type=int)
    revoke = commands.add_parser("revoke", help="revoke a site Gateway identity with revision fencing")
    revoke.add_argument("--tenant", required=True)
    revoke.add_argument("--site", required=True)
    revoke.add_argument("--gateway", required=True)
    revoke.add_argument("--expected-revision", required=True, type=int)
    args = parser.parse_args(argv)

    store = _store()
    if args.command == "provision":
        site = store.register_site_gateway(args.tenant, args.site, args.gateway, args.certificate_sha256)
        print(json.dumps({"tenant_id": site.tenant_id, "site_id": site.site_id,
                          "gateway_id": site.gateway_id, "identity_revision": site.identity_revision}))
        return
    if args.command == "rotate-certificate":
        site = store.rotate_site_gateway_certificate(
            args.tenant, args.site, args.gateway, args.certificate_sha256,
            expected_revision=args.expected_revision,
        )
        print(json.dumps({"tenant_id": site.tenant_id, "site_id": site.site_id,
                          "gateway_id": site.gateway_id, "identity_revision": site.identity_revision}))
        return
    if args.command == "revoke":
        store.revoke_site_gateway(args.tenant, args.site, args.gateway,
                                  expected_revision=args.expected_revision)
        print(json.dumps({"tenant_id": args.tenant, "site_id": args.site,
                          "gateway_id": args.gateway, "revoked": True}))
        return

    service = CentralService(
        store,
        max_batch_events=int(os.environ.get("CENTRAL_MAX_BATCH_EVENTS", "100")),
        max_batch_bytes=int(os.environ.get("CENTRAL_MAX_BATCH_BYTES", "65536")),
        freshness_seconds=int(os.environ.get("CENTRAL_FRESHNESS_SECONDS", "120")),
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_cert_chain(_required("CENTRAL_SERVER_CERT_FILE"), _required("CENTRAL_SERVER_KEY_FILE"))
    context.load_verify_locations(cafile=_required("CENTRAL_CLIENT_CA_FILE"))
    host = os.environ.get("CENTRAL_HOST", "127.0.0.1")
    port = int(os.environ.get("CENTRAL_PORT", "9443"))
    server = make_server(host, port, create_app(service, max_body_bytes=service.max_batch_bytes), server_class=ThreadingWSGIServer,
                         handler_class=MutualTLSRequestHandler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
