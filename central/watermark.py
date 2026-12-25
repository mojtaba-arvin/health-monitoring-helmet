"""Bounded event-time watermark tracking.

Watermarks consume corrected UTC event time, never Gateway receive wall time.
Late and too-late outcomes are returned explicitly; this module never silently
drops or mutates an event. See ADR 0021 and ADR 0034.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class WatermarkError(ValueError):
    """Raised for invalid watermark configuration or event metadata."""


class WatermarkStatus(str, Enum):
    ON_TIME = "on_time"
    LATE_ACCEPTED = "late_accepted"
    TOO_LATE = "too_late"


@dataclass(frozen=True, slots=True)
class WatermarkDecision:
    stream_id: str
    event_time_utc_ns: int
    max_event_time_utc_ns: int
    watermark_utc_ns: int
    status: WatermarkStatus
    accepted: bool
    late_by_ns: int
    reason: str


class WatermarkTracker:
    """Track monotonic event-time watermarks independently for each stream."""

    def __init__(self, *, allowed_lateness_ns: int, max_streams: int) -> None:
        if isinstance(allowed_lateness_ns, bool) or not isinstance(allowed_lateness_ns, int):
            raise WatermarkError("allowed_lateness_ns must be an integer")
        if allowed_lateness_ns < 0:
            raise WatermarkError("allowed_lateness_ns must be >= 0")
        if isinstance(max_streams, bool) or not isinstance(max_streams, int):
            raise WatermarkError("max_streams must be an integer")
        if max_streams < 1:
            raise WatermarkError("max_streams must be >= 1")
        self._allowed_lateness_ns = allowed_lateness_ns
        self._max_streams = max_streams
        self._max_event_time_by_stream: dict[str, int] = {}

    @property
    def allowed_lateness_ns(self) -> int:
        return self._allowed_lateness_ns

    def observe(self, *, stream_id: str, event_time_utc_ns: int) -> WatermarkDecision:
        if not isinstance(stream_id, str) or not stream_id.strip():
            raise WatermarkError("stream_id must be a non-empty string")
        if isinstance(event_time_utc_ns, bool) or not isinstance(event_time_utc_ns, int):
            raise WatermarkError("event_time_utc_ns must be an integer")
        previous_max = self._max_event_time_by_stream.get(stream_id)
        if previous_max is None:
            if len(self._max_event_time_by_stream) >= self._max_streams:
                raise WatermarkError("watermark stream capacity is full")
            max_event_time = event_time_utc_ns
            self._max_event_time_by_stream[stream_id] = max_event_time
        else:
            max_event_time = max(previous_max, event_time_utc_ns)
            if max_event_time != previous_max:
                self._max_event_time_by_stream[stream_id] = max_event_time

        watermark = max_event_time - self._allowed_lateness_ns
        if event_time_utc_ns < watermark:
            late_by = watermark - event_time_utc_ns
            return WatermarkDecision(
                stream_id=stream_id,
                event_time_utc_ns=event_time_utc_ns,
                max_event_time_utc_ns=max_event_time,
                watermark_utc_ns=watermark,
                status=WatermarkStatus.TOO_LATE,
                accepted=False,
                late_by_ns=late_by,
                reason=f"event time is {late_by} ns older than the current watermark",
            )
        if previous_max is not None and event_time_utc_ns < previous_max:
            late_by = previous_max - event_time_utc_ns
            return WatermarkDecision(
                stream_id=stream_id,
                event_time_utc_ns=event_time_utc_ns,
                max_event_time_utc_ns=max_event_time,
                watermark_utc_ns=watermark,
                status=WatermarkStatus.LATE_ACCEPTED,
                accepted=True,
                late_by_ns=late_by,
                reason="event is late but within the configured allowed-lateness bound",
            )
        return WatermarkDecision(
            stream_id=stream_id,
            event_time_utc_ns=event_time_utc_ns,
            max_event_time_utc_ns=max_event_time,
            watermark_utc_ns=watermark,
            status=WatermarkStatus.ON_TIME,
            accepted=True,
            late_by_ns=0,
            reason="event time is at or ahead of the stream maximum",
        )

    def current_watermark(self, stream_id: str) -> int | None:
        if not isinstance(stream_id, str) or not stream_id.strip():
            raise WatermarkError("stream_id must be a non-empty string")
        max_event_time = self._max_event_time_by_stream.get(stream_id)
        if max_event_time is None:
            return None
        return max_event_time - self._allowed_lateness_ns

    def max_event_time(self, stream_id: str) -> int | None:
        if not isinstance(stream_id, str) or not stream_id.strip():
            raise WatermarkError("stream_id must be a non-empty string")
        return self._max_event_time_by_stream.get(stream_id)

    def snapshot(self) -> dict[str, int]:
        """Return a defensive copy of each stream's maximum observed event time."""
        return dict(self._max_event_time_by_stream)
