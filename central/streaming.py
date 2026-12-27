"""Bounded cursor-based SSE delivery for central site event streams."""
from __future__ import annotations

import json
import math
import time
from collections.abc import Iterator
from typing import Any, Callable

from .service import CentralService


def _event_frame(page: dict[str, Any], event: dict[str, Any]) -> bytes:
    payload = json.dumps(
        {
            "schema_version": 1,
            "tenant_id": page["tenant_id"],
            "site_id": page["site_id"],
            "event": {**event, "human_data": False},
            "metadata": {
                "trace_id": page.get("trace_contexts", {}).get(event["event_id"]),
            } if page.get("trace_contexts", {}).get(event["event_id"]) else {},
        },
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    return f"id: {event['id']}\nevent: telemetry\ndata: {payload}\n\n".encode("utf-8")


def _critical_event(event: dict[str, Any]) -> bool:
    state = event.get("state")
    return state not in {"current", "stale"} or event.get("fault_code") is not None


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
    batch_window_seconds: float = 0.0,
    max_batch_events: int = 16,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[bytes]:
    """Yield bounded SSE chunks; reconnect with the last delivered event ID.

    Current/stale events may share one WSGI chunk, but each retains its own
    SSE id/event/data frame. Critical or unknown states flush the pending batch
    before being yielded individually. The synchronous generator is the
    backpressure boundary: no producer thread or unbounded queue is created.
    """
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
    if (
        isinstance(batch_window_seconds, bool)
        or not isinstance(batch_window_seconds, (int, float))
        or not math.isfinite(batch_window_seconds)
        or not 0 <= batch_window_seconds <= 1
    ):
        raise ValueError("batch window must be between 0 and 1 second")
    if type(max_batch_events) is not int or not 1 <= max_batch_events <= 100:
        raise ValueError("max_batch_events must be between 1 and 100")

    cursor = after_id
    emitted = 0
    batch_frames: list[bytes] = []
    batch_started: float | None = None
    started = clock()
    next_heartbeat = started + heartbeat_seconds
    deadline = started + max_duration_seconds
    batch_window_ms = int(round(batch_window_seconds * 1000))

    def flush_batch() -> bytes | None:
        nonlocal batch_started
        if not batch_frames:
            return None
        # A standalone SSE comment exposes the configured bound without
        # changing any event payload or event type.
        chunk = f": batch-window-ms={batch_window_ms}\n\n".encode("ascii")
        chunk += b"".join(batch_frames)
        batch_frames.clear()
        batch_started = None
        return chunk

    while emitted < max_events and clock() < deadline:
        page = service.replay(certificate_sha256, after_id=cursor, limit=page_size)
        events = page["events"]
        for event in events:
            if emitted >= max_events:
                break
            now = clock()
            if (
                batch_frames
                and batch_window_seconds > 0
                and batch_started is not None
                and now - batch_started >= batch_window_seconds
            ):
                chunk = flush_batch()
                if chunk is not None:
                    yield chunk

            event_id = event["id"]
            if type(event_id) is not int or event_id <= cursor:
                raise RuntimeError("central replay returned a non-monotonic cursor")
            frame = _event_frame(page, event)
            if _critical_event(event):
                chunk = flush_batch()
                if chunk is not None:
                    yield chunk
                yield frame
            else:
                if not batch_frames:
                    batch_started = now
                batch_frames.append(frame)
                if len(batch_frames) >= max_batch_events:
                    chunk = flush_batch()
                    if chunk is not None:
                        yield chunk
            cursor = event_id
            emitted += 1
        if events:
            continue

        now = clock()
        if batch_frames and (
            batch_window_seconds == 0
            or (batch_started is not None and now - batch_started >= batch_window_seconds)
        ):
            chunk = flush_batch()
            if chunk is not None:
                yield chunk
            continue
        if now >= next_heartbeat:
            chunk = flush_batch()
            if chunk is not None:
                yield chunk
            yield b": keepalive\n\n"
            next_heartbeat = now + heartbeat_seconds
        remaining = deadline - now
        if remaining > 0:
            wait = min(poll_interval_seconds, remaining)
            if batch_frames and batch_window_seconds > 0 and batch_started is not None:
                wait = min(wait, max(0.0, batch_window_seconds - (now - batch_started)))
            if wait > 0:
                sleep(wait)

    chunk = flush_batch()
    if chunk is not None:
        yield chunk
