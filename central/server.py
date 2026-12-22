"""Run the central WSGI service with mandatory mutual TLS."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import ssl
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server

from .app import create_app
from .incidents import IncidentManager, IncidentPrincipal
from .service import CentralService
from .store import CentralStore
from gateway.identity import IdentityManager
from gateway.store import SQLiteStore as GatewaySQLiteStore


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


def _worker_identity_manager() -> IdentityManager | None:
    path = os.environ.get("GATEWAY_DB_PATH", "")
    if not path:
        return None
    metadata_ttl = os.environ.get("GATEWAY_RETENTION_SECONDS") or os.environ.get("GATEWAY_METADATA_TTL_SECONDS")
    audit_ttl = os.environ.get("GATEWAY_AUDIT_RETENTION_SECONDS") or os.environ.get("GATEWAY_AUDIT_TTL_SECONDS")
    if not metadata_ttl or not audit_ttl:
        raise RuntimeError("Gateway metadata and audit retention settings are required for worker identity")
    gateway_store = GatewaySQLiteStore(
        path,
        retention_seconds=int(metadata_ttl),
        tombstone_retention_seconds=int(_required("GATEWAY_TOMBSTONE_TTL_SECONDS")),
        audit_retention_seconds=int(audit_ttl),
    )
    return IdentityManager(
        gateway_store,
        session_ttl_seconds=int(os.environ.get("GATEWAY_SESSION_TTL_SECONDS", "900")),
    )


def _incident_manager(store: CentralStore) -> IncidentManager | None:
    raw = os.environ.get("CENTRAL_INCIDENT_TOKENS", "")
    worker_identity_manager = _worker_identity_manager()
    if not raw and worker_identity_manager is None:
        return None
    try:
        config = json.loads(raw) if raw else {}
        if not isinstance(config, dict):
            raise ValueError("token configuration must be an object")
        principals = {}
        for token, item in config.items():
            required = {"tenant_id", "site_ids", "roles", "purposes"}
            if not isinstance(item, dict) or not required.issubset(item) or set(item) - required - {"subject_id"}:
                raise ValueError("each incident token needs tenant_id, site_ids, roles and purposes; subject_id is optional")
            if any(not isinstance(item[key], list) or any(not isinstance(value, str) for value in item[key])
                   for key in ("site_ids", "roles", "purposes")):
                raise ValueError("incident token scope values must be string arrays")
            if "subject_id" in item and (not isinstance(item["subject_id"], str) or not item["subject_id"]):
                raise ValueError("incident responder subject_id must be a non-empty string")
            principals[token] = IncidentPrincipal(
                tenant_id=item["tenant_id"], site_ids=frozenset(item["site_ids"]),
                roles=frozenset(item["roles"]), purposes=frozenset(item["purposes"]),
                subject_id=item.get("subject_id"),
            )
        return IncidentManager(
            store.path, principals,
            acknowledgement_deadline_seconds=int(os.environ.get("CENTRAL_INCIDENT_ACK_DEADLINE_SECONDS", "60")),
            max_delivery_attempts=int(os.environ.get("CENTRAL_NOTIFICATION_MAX_ATTEMPTS", "3")),
            worker_identity_manager=worker_identity_manager,
            retention_seconds=int(_required("CENTRAL_RETENTION_SECONDS")),
        )
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("CENTRAL_INCIDENT_TOKENS contains invalid scoped token configuration") from exc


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
    # Browser responder sessions use scoped bearer tokens; Gateway routes still enforce mTLS in the WSGI app.
    context.verify_mode = ssl.CERT_OPTIONAL
    context.load_cert_chain(_required("CENTRAL_SERVER_CERT_FILE"), _required("CENTRAL_SERVER_KEY_FILE"))
    context.load_verify_locations(cafile=_required("CENTRAL_CLIENT_CA_FILE"))
    incident_manager = _incident_manager(store)
    host = os.environ.get("CENTRAL_HOST", "127.0.0.1")
    port = int(os.environ.get("CENTRAL_PORT", "9443"))
    browser_origins = frozenset(
        origin.strip() for origin in os.environ.get("CENTRAL_BROWSER_ORIGINS", "").split(",")
        if origin.strip()
    )
    server = make_server(
        host, port, create_app(
            service, max_body_bytes=service.max_batch_bytes,
            incident_manager=incident_manager, allowed_browser_origins=browser_origins,
        ),
        server_class=ThreadingWSGIServer, handler_class=MutualTLSRequestHandler,
    )
    server.socket = context.wrap_socket(server.socket, server_side=True)
    stop_escalation = threading.Event()
    escalation_thread = None
    if incident_manager is not None:
        interval = int(os.environ.get("CENTRAL_INCIDENT_ESCALATION_INTERVAL_SECONDS", "5"))
        if interval < 1:
            raise RuntimeError("CENTRAL_INCIDENT_ESCALATION_INTERVAL_SECONDS must be positive")

        def run_escalation():
            while not stop_escalation.wait(interval):
                try:
                    incident_manager.escalate_due()
                except Exception:
                    logging.getLogger(__name__).exception("incident escalation cycle failed")

        escalation_thread = threading.Thread(target=run_escalation, name="incident-escalation", daemon=True)
        escalation_thread.start()
    try:
        server.serve_forever()
    finally:
        stop_escalation.set()
        if escalation_thread is not None:
            escalation_thread.join(timeout=2)
        server.server_close()


if __name__ == "__main__":
    main()
