"""HTTP parsing and headers for the central SSE endpoint."""
from __future__ import annotations

from urllib.parse import parse_qs
import threading

from .streaming import stream_events


class StreamCapacityError(RuntimeError):
    pass


_STREAM_SLOTS = threading.BoundedSemaphore(8)


class _ScopedReplayService:
    def __init__(self, service, tenant_id: str, site_id: str) -> None:
        self.service = service
        self.tenant_id = tenant_id
        self.site_id = site_id

    def replay(self, _identity, *, after_id: int, limit: int):
        return self.service.replay_for_scope(
            self.tenant_id, self.site_id, after_id=after_id, limit=limit,
        )


def stream_request(service, environ, *, incident_manager=None):
    query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
    after_values = query.get("after_id", ["0"])
    limit_values = query.get("limit", ["100"])
    site_values = query.get("site_id", [])
    if len(after_values) != 1 or len(limit_values) != 1 or len(site_values) > 1:
        raise ValueError("duplicate stream query parameter")
    try:
        query_cursor = int(after_values[0])
        page_size = int(limit_values[0])
        header_cursor = environ.get("HTTP_LAST_EVENT_ID")
        cursor = int(header_cursor) if header_cursor not in (None, "") else query_cursor
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid stream cursor or limit") from exc
    if cursor < 0 or not 1 <= page_size <= 100:
        raise ValueError("stream cursor or limit is outside the supported bound")

    authorization = environ.get("HTTP_AUTHORIZATION", "")
    token = authorization[7:] if isinstance(authorization, str) and authorization.startswith("Bearer ") else ""
    if token:
        if incident_manager is None or len(site_values) != 1 or not site_values[0]:
            raise PermissionError("operator stream token and one site scope are required")
        try:
            tenant_id, site_id = incident_manager.stream_scope(token, site_values[0])
        except ValueError as exc:
            raise PermissionError("operator stream scope denied") from exc
        service.replay_for_scope(tenant_id, site_id, after_id=cursor, limit=1)
        replay_service = _ScopedReplayService(service, tenant_id, site_id)
        identity = None
    else:
        certificate = environ.get("central.client_cert_sha256")
        if not isinstance(certificate, str):
            raise PermissionError("mutual TLS identity or scoped operator token required")
        site = service.site(certificate)
        if site_values and site_values[0] != site["site_id"]:
            raise PermissionError("requested site does not match the Gateway certificate scope")
        service.replay(certificate, after_id=cursor, limit=1)
        replay_service = service
        identity = certificate

    if not _STREAM_SLOTS.acquire(blocking=False):
        raise StreamCapacityError("central live-stream capacity is full")
    iterator = stream_events(replay_service, identity, after_id=cursor, page_size=page_size)

    def leased_stream():
        try:
            yield from iterator
        finally:
            _STREAM_SLOTS.release()

    return leased_stream()


def stream_headers():
    return [
        ("Content-Type", "text/event-stream; charset=utf-8"),
        ("Cache-Control", "no-cache, no-store, no-transform"),
        ("X-Accel-Buffering", "no"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
    ]
