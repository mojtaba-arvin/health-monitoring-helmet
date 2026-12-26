"""HTTP parsing, bounded capacity, and optional compression for central SSE."""
from __future__ import annotations

import math
import threading
import zlib
from collections.abc import Iterator
from urllib.parse import parse_qs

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


def accepts_gzip(accept_encoding: str) -> bool:
    """Return true only for an explicit, positive gzip quality value."""
    if not isinstance(accept_encoding, str):
        return False
    for item in accept_encoding.split(","):
        parts = item.split(";")
        if parts[0].strip().lower() != "gzip":
            continue
        quality = 1.0
        for parameter in parts[1:]:
            name, separator, value = parameter.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value.strip()) if separator else 0.0
                except ValueError:
                    return False
        return math.isfinite(quality) and 0.0 < quality <= 1.0
    return False


def _gzip_stream(iterator: Iterator[bytes]) -> Iterator[bytes]:
    """Compress incrementally and flush each chunk so SSE remains live."""
    compressor = zlib.compressobj(wbits=16 + zlib.MAX_WBITS)
    completed = False
    try:
        for chunk in iterator:
            compressed = compressor.compress(chunk) + compressor.flush(zlib.Z_SYNC_FLUSH)
            if compressed:
                yield compressed
        trailer = compressor.flush(zlib.Z_FINISH)
        completed = True
        if trailer:
            yield trailer
    finally:
        if not completed:
            close = getattr(iterator, "close", None)
            if callable(close):
                close()


def _validate_stream_options(
    *, batch_window_seconds: float, max_batch_events: int,
    max_events: int, max_duration_seconds: float, gzip_enabled: bool,
) -> None:
    if (
        isinstance(batch_window_seconds, bool)
        or not isinstance(batch_window_seconds, (int, float))
        or not math.isfinite(batch_window_seconds)
        or not 0 <= batch_window_seconds <= 1
    ):
        raise ValueError("batch window must be between 0 and 1 second")
    if type(max_batch_events) is not int or not 1 <= max_batch_events <= 100:
        raise ValueError("max_batch_events must be between 1 and 100")
    if type(max_events) is not int or not 1 <= max_events <= 1000:
        raise ValueError("max_events must be between 1 and 1000")
    if (
        isinstance(max_duration_seconds, bool)
        or not isinstance(max_duration_seconds, (int, float))
        or not math.isfinite(max_duration_seconds)
        or not 1 <= max_duration_seconds <= 60
    ):
        raise ValueError("stream duration must be between 1 and 60 seconds")
    if type(gzip_enabled) is not bool:
        raise ValueError("gzip_enabled must be boolean")


def stream_request(
    service, environ, *, incident_manager=None,
    batch_window_seconds: float = 0.0,
    max_batch_events: int = 16,
    gzip_enabled: bool = False,
    max_events: int = 1000,
    max_duration_seconds: float = 25.0,
):
    _validate_stream_options(
        batch_window_seconds=batch_window_seconds,
        max_batch_events=max_batch_events,
        max_events=max_events,
        max_duration_seconds=max_duration_seconds,
        gzip_enabled=gzip_enabled,
    )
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
    stream_options = {"after_id": cursor, "page_size": page_size}
    # Keep the default call compatible with strict stream_events test adapters
    # and existing callers; only pass options that differ from stream defaults.
    if max_events != 1000:
        stream_options["max_events"] = max_events
    if max_duration_seconds != 25.0:
        stream_options["max_duration_seconds"] = max_duration_seconds
        stream_options["heartbeat_seconds"] = min(10.0, max_duration_seconds)
    if batch_window_seconds != 0:
        stream_options["batch_window_seconds"] = batch_window_seconds
    if max_batch_events != 16:
        stream_options["max_batch_events"] = max_batch_events
    iterator = stream_events(replay_service, identity, **stream_options)
    if gzip_enabled:
        iterator = _gzip_stream(iterator)

    def leased_stream():
        try:
            yield from iterator
        finally:
            _STREAM_SLOTS.release()

    return leased_stream()


def stream_headers(*, gzip_compressed: bool = False):
    headers = [
        ("Content-Type", "text/event-stream; charset=utf-8"),
        ("Cache-Control", "no-cache, no-store, no-transform"),
        ("X-Accel-Buffering", "no"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
        ("Vary", "Accept-Encoding"),
    ]
    if gzip_compressed:
        headers.append(("Content-Encoding", "gzip"))
    return headers
