"""Bounded cursor-based SSE delivery for central site event streams."""
from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any, Callable

from .service import CentralService


def stream_events(
    service: CentralService,
    certificate_sha256: str,
    *,
    after_id: int = 0,
    page_size: int = 100,
    max_events: int = 1000,
    max_duration_seconds: float = 25.0,
    heartbeat_seconds: float = 10.0,
    poll_interval_seconds: float = 0.25,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[bytes]:
    """Yield a bounded SSE response; reconnect with the last event ID to resume."""
    if type(after_id) is not int or after_id < 0:
        raise ValueError("after_id must be a non-negative integer")
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    if type(max_events) is not int or not 1 <= max_events <= 1000:
        raise ValueError("max_events must be between 1 and 1000")
    if not 1 <= max_duration_seconds <= 60:
        raise ValueError("stream duration must be between 1 and 60 seconds")
    if not 1 <= heartbeat_seconds <= max_duration_seconds:
        raise ValueError("heartbeat interval is outside the stream duration")
    if not 0.05 <= poll_interval_seconds <= 2:
        raise ValueError("poll interval is outside the supported bound")

    cursor = after_id
    emitted = 0
    started = clock()
    next_heartbeat = started + heartbeat_seconds
    deadline = started + max_duration_seconds

    while emitted < max_events and clock() < deadline:
        page = service.replay(certificate_sha256, after_id=cursor, limit=page_size)
        events = page["events"]
        for event in events:
            if emitted >= max_events:
                break
            event_id = event["id"]
            if type(event_id) is not int or event_id <= cursor:
                raise RuntimeError("central replay returned a non-monotonic cursor")
            payload = json.dumps(
                {
                    "schema_version": 1,
                    "tenant_id": page["tenant_id"],
                    "site_id": page["site_id"],
                    "event": {**event, "human_data": False},
                },
                sort_keys=True, separators=(",", ":"), allow_nan=False,
            )
            yield f"id: {event_id}\nevent: telemetry\ndata: {payload}\n\n".encode("utf-8")
            cursor = event_id
            emitted += 1
        if events:
            continue
        now = clock()
        if now >= next_heartbeat:
            yield b": keepalive\n\n"
            next_heartbeat = now + heartbeat_seconds
        remaining = deadline - now
        if remaining > 0:
            sleep(min(poll_interval_seconds, remaining))
