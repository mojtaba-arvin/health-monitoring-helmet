"""HTTP parsing and headers for the central SSE endpoint."""
from __future__ import annotations

from urllib.parse import parse_qs

from .streaming import stream_events


def stream_request(service, environ):
    query = parse_qs(environ.get("QUERY_STRING", ""), strict_parsing=True)
    after_values = query.get("after_id", ["0"])
    limit_values = query.get("limit", ["100"])
    if len(after_values) != 1 or len(limit_values) != 1:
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
    certificate = environ.get("central.client_cert_sha256")
    if not isinstance(certificate, str):
        raise PermissionError("mutual TLS identity required")
    # Validate the identity before response headers are committed.
    service.site(certificate)
    return stream_events(service, certificate, after_id=cursor, page_size=page_size)


def stream_headers():
    return [
        ("Content-Type", "text/event-stream; charset=utf-8"),
        ("Cache-Control", "no-cache, no-store, no-transform"),
        ("X-Accel-Buffering", "no"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
    ]
