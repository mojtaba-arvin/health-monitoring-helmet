"""Best-effort loopback client for optional service instrumentation."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .registry import SOURCE_CLASSES, STAGES


class MetricsClient:
    """Send only bounded aggregate observations to a loopback exporter.

    Methods return False when the optional exporter is unavailable. Callers must
    never make ingestion, persistence, or local alerting depend on metrics delivery.
    """

    def __init__(
        self,
        *,
        token: str,
        base_url: str = "http://127.0.0.1:9464",
        timeout: float = 0.05,
    ) -> None:
        parsed = urlsplit(base_url)
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("metrics base_url has an invalid port") from exc
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "::1"}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ValueError("metrics base_url must be an HTTP loopback origin")
        if not isinstance(token, str) or len(token) < 32 or any(ch.isspace() for ch in token):
            raise ValueError("metrics token must contain at least 32 non-whitespace characters")
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout))
            or not 0 < float(timeout) <= 5
        ):
            raise ValueError("timeout must be greater than zero and at most five seconds")
        self._url = base_url.rstrip("/") + "/observe"
        self._token = token
        self._timeout = float(timeout)

    def _send(self, operation: str, **fields: object) -> bool:
        try:
            body = json.dumps(
                {"operation": operation, **fields},
                ensure_ascii=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
            if len(body) > 4096:
                return False
            request = Request(
                self._url,
                data=body,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urlopen(request, timeout=self._timeout) as response:
                return response.status == 204
        except (
            OSError,
            URLError,
            TimeoutError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            return False

    def record_ingest(self, source_class: str) -> bool:
        return self._send("record_ingest", source_class=source_class)

    def observe_stage_latency(
        self, source_class: str, stage: str, seconds: int | float
    ) -> bool:
        return self._send(
            "observe_stage_latency",
            source_class=source_class,
            stage=stage,
            seconds=seconds,
        )

    def observe_trace(self, trace: Mapping[str, Any]) -> bool:
        """Adapt the canonical Central trace analysis without exporting trace identity."""
        try:
            from central.latency import analyze_trace

            analysis = analyze_trace(trace)
            source_class = analysis.get("source_class")
            durations = analysis.get("stage_durations_ms")
            if (
                not isinstance(source_class, str)
                or source_class not in SOURCE_CLASSES
                or not isinstance(durations, Mapping)
            ):
                return False
            samples: dict[str, float] = {}
            for raw_stage, value in durations.items():
                if not isinstance(raw_stage, str) or not raw_stage.endswith("_ms"):
                    continue
                stage = raw_stage[:-3]
                if stage not in STAGES or value is None:
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    return False
                sample = float(value)
                if not math.isfinite(sample) or sample < 0:
                    return False
                samples[stage] = sample
            if not samples:
                return False
            return self._send(
                "observe_trace",
                source_class=source_class,
                durations_ms=samples,
            )
        except (
            ImportError,
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
            RecursionError,
        ):
            return False

    def set_device_counts(self, source_class: str, online: int, offline: int) -> bool:
        return self._send(
            "set_device_counts",
            source_class=source_class,
            online=online,
            offline=offline,
        )

    def set_outbox_depth(self, component: str, depth: int) -> bool:
        return self._send("set_outbox_depth", component=component, depth=depth)

    def record_schema_error(self, component: str, source_class: str) -> bool:
        return self._send(
            "record_schema_error",
            component=component,
            source_class=source_class,
        )

    def record_alert_feedback(self, source_class: str) -> bool:
        return self._send("record_alert_feedback", source_class=source_class)
