"""Authenticated, bounded simulator client for the production Gateway sensor-window API.

Only synthetic simulation windows are accepted. The client never writes directly
to the Gateway store and retries the exact same versioned envelope so the
Gateway's event/boot/sequence idempotency remains authoritative.
"""
from __future__ import annotations

import json
import logging
import math
import socket
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from gateway.sensor_telemetry import SensorWindow
from observability.logging import bind_log_context, log_event
from observability.tracing import (
    inject_trace_context, new_trace_context, sampling_ratio_from_environment,
    safe_span_attributes, trace_context_from_span, tracing_from_environment,
)


RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
SENSOR_WINDOW_PATH = "/api/v1/sensor-windows"


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


@dataclass(frozen=True)
class GatewayReceipt:
    accepted: bool
    duplicate: bool
    event_id: str
    device_id: str
    boot_id: str
    sequence: int
    ack: str


class GatewayClientError(RuntimeError):
    """A safe, token-free Gateway transport or response error."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        attempts: int = 1,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.attempts = attempts
        self.retryable = retryable


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _urllib_transport(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float
) -> HttpResponse:
    """Use direct HTTP(S), verified TLS, no environment proxy, and no redirects."""
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(url, data=body, headers=dict(headers), method="POST")
    try:
        with opener.open(request, timeout=timeout) as response:
            return HttpResponse(
                int(response.status), dict(response.headers.items()), response.read()
            )
    except HTTPError as error:
        return HttpResponse(int(error.code), dict(error.headers.items()), error.read())


def _validate_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("base_url must be an absolute HTTP(S) origin")
    parts = urlsplit(value.strip())
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("base_url must be an HTTP(S) origin without credentials or path")
    if parts.scheme == "http" and parts.hostname not in {
        "localhost", "127.0.0.1", "::1"
    }:
        raise ValueError("plain HTTP is permitted only for loopback Gateway instances")
    return f"{parts.scheme}://{parts.netloc}"


def _header(headers: Mapping[str, str], name: str) -> str | None:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return str(value)
    return None


class SimulatorGatewayClient:
    """Send synthetic SensorWindow envelopes to an authenticated Gateway."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_seconds: float = 5.0,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.1,
        max_backoff_seconds: float = 1.0,
        transport: Callable[[str, Mapping[str, str], bytes, float], HttpResponse] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base_url = _validate_base_url(base_url)
        if not isinstance(token, str) or not token or any(ch.isspace() for ch in token):
            raise ValueError("a non-empty bearer token is required")
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be finite and positive")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        for name, value in (
            ("base_backoff_seconds", base_backoff_seconds),
            ("max_backoff_seconds", max_backoff_seconds),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValueError(f"{name} must be finite and non-negative")
        if max_backoff_seconds < base_backoff_seconds:
            raise ValueError("max_backoff_seconds cannot be smaller than the base delay")
        if not callable(sleep):
            raise ValueError("sleep must be callable")

        self._token = token
        self._timeout = float(timeout_seconds)
        self._max_attempts = max_attempts
        self._base_backoff = float(base_backoff_seconds)
        self._max_backoff = float(max_backoff_seconds)
        self._transport = transport or _urllib_transport
        self._sleep = sleep
        try:
            self._tracer = tracing_from_environment("simulator").get_tracer(
                "health-monitoring-helmet.simulator",
            )
        except RuntimeError:
            self._tracer = None

    def _delay(self, attempt: int, headers: Mapping[str, str] | None = None) -> float:
        retry_after = _header(headers or {}, "Retry-After")
        if retry_after:
            try:
                requested = float(retry_after)
            except ValueError:
                try:
                    requested = max(
                        0.0,
                        (parsedate_to_datetime(retry_after).timestamp() - time.time()),
                    )
                except (TypeError, ValueError, OverflowError):
                    requested = -1.0
            if math.isfinite(requested) and requested >= 0:
                return min(self._max_backoff, requested)
        return min(self._max_backoff, self._base_backoff * (2 ** attempt))

    def send_window(self, payload: Mapping[str, object]) -> GatewayReceipt:
        """Validate once, create a root span, then retry byte-identical data."""
        window = SensorWindow.validate(payload)
        if window.source_class != "synthetic":
            raise PermissionError("simulator client accepts only source_class=synthetic")
        if window.provenance["method"] != "simulation":
            raise PermissionError("simulator client requires simulation provenance")

        span = None
        if self._tracer is not None:
            span = self._tracer.start_span(
                "simulator.gateway.send_window",
                attributes=safe_span_attributes({
                    "service.name": "simulator",
                    "operation.name": "sensor_window_send",
                    "event.id": window.event_id,
                    "event.source": "synthetic",
                }),
            )
        try:
            trace_context = trace_context_from_span(span) or new_trace_context(
                sampling_ratio=sampling_ratio_from_environment(),
            )
            headers = inject_trace_context({
                "Accept": "application/json",
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            }, trace_context)
            with bind_log_context(
                correlation_id=trace_context.trace_id,
                trace_id=trace_context.trace_id,
                source_class=window.source_class,
                origin="simulator",
            ):
                log_event(
                    logging.getLogger(__name__), logging.INFO,
                    service="simulator", component="simulator.gateway_client",
                    event="telemetry.send.started",
                    message="Simulator began sending a synthetic sensor window",
                    attributes={"operation": "send_window", "outcome": "started"},
                    source_class=window.source_class, origin="simulator",
                )
                receipt = self._send_validated_window(window, headers)
                log_event(
                    logging.getLogger(__name__), logging.INFO,
                    service="simulator", component="simulator.gateway_client",
                    event="telemetry.send.accepted",
                    message="Gateway durably acknowledged a synthetic sensor window",
                    attributes={"operation": "send_window", "outcome": "accepted"},
                    source_class=window.source_class, origin="simulator",
                )
                return receipt
        finally:
            if span is not None:
                span.end()

    def _send_validated_window(
        self, window: SensorWindow, headers: Mapping[str, str],
    ) -> GatewayReceipt:
        body = json.dumps(
            window.as_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        url = self._base_url + SENSOR_WINDOW_PATH

        for attempt in range(self._max_attempts):
            try:
                response = self._transport(url, headers, body, self._timeout)
            except (TimeoutError, socket.timeout, URLError, OSError) as error:
                if attempt + 1 >= self._max_attempts:
                    log_event(
                        logging.getLogger(__name__), logging.ERROR,
                        service="simulator", component="simulator.gateway_client",
                        event="telemetry.send.failed",
                        message="Gateway transport failed after bounded retries",
                        attributes={"operation": "send_window", "outcome": "failed", "retry_attempt": attempt + 1},
                        error_code="network.unavailable",
                    )
                    raise GatewayClientError(
                        "Gateway transport failed after bounded retries",
                        attempts=attempt + 1,
                        retryable=True,
                    ) from error
                log_event(
                    logging.getLogger(__name__), logging.WARNING,
                    service="simulator", component="simulator.gateway_client",
                    event="telemetry.send.retry",
                    message="Gateway transport attempt failed; retry scheduled",
                    attributes={"operation": "send_window", "outcome": "retry", "retry_attempt": attempt + 1},
                )
                self._sleep(self._delay(attempt))
                continue

            if response.status in RETRYABLE_STATUSES:
                if attempt + 1 >= self._max_attempts:
                    log_event(
                        logging.getLogger(__name__), logging.ERROR,
                        service="simulator", component="simulator.gateway_client",
                        event="telemetry.send.failed",
                        message="Gateway remained unavailable after bounded retries",
                        attributes={
                            "operation": "send_window", "outcome": "failed",
                            "retry_attempt": attempt + 1, "status_code": response.status,
                        },
                        error_code="network.unavailable",
                    )
                    raise GatewayClientError(
                        "Gateway remained unavailable after bounded retries",
                        status_code=response.status,
                        attempts=attempt + 1,
                        retryable=True,
                    )
                log_event(
                    logging.getLogger(__name__), logging.WARNING,
                    service="simulator", component="simulator.gateway_client",
                    event="telemetry.send.retry",
                    message="Gateway returned a retryable status; retry scheduled",
                    attributes={
                        "operation": "send_window", "outcome": "retry",
                        "retry_attempt": attempt + 1, "status_code": response.status,
                    },
                )
                self._sleep(self._delay(attempt, response.headers))
                continue

            if response.status not in {200, 201}:
                error_code = (
                    "authorization.denied" if response.status in {401, 403}
                    else "validation.schema_invalid" if response.status in {400, 413, 415, 422}
                    else "network.unavailable"
                )
                log_event(
                    logging.getLogger(__name__), logging.ERROR,
                    service="simulator", component="simulator.gateway_client",
                    event="telemetry.send.rejected",
                    message="Gateway rejected the sensor window",
                    attributes={
                        "operation": "send_window", "outcome": "rejected",
                        "retry_attempt": attempt + 1, "status_code": response.status,
                    },
                    error_code=error_code,
                )
                raise GatewayClientError(
                    "Gateway rejected the sensor window",
                    status_code=response.status,
                    attempts=attempt + 1,
                )
            try:
                result = json.loads(response.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise GatewayClientError(
                    "Gateway returned an invalid JSON acknowledgement",
                    status_code=response.status,
                    attempts=attempt + 1,
                ) from error

            if (
                not isinstance(result, dict)
                or result.get("accepted") is not True
                or result.get("ack") != "durable-commit"
                or type(result.get("duplicate")) is not bool
                or result.get("event_id") != window.event_id
                or result.get("device_id") != window.device_id
                or result.get("boot_id") != window.boot_id
                or result.get("sequence") != window.sequence
            ):
                raise GatewayClientError(
                    "Gateway acknowledgement does not match the submitted sensor window",
                    status_code=response.status,
                    attempts=attempt + 1,
                )
            return GatewayReceipt(
                accepted=True,
                duplicate=result["duplicate"],
                event_id=window.event_id,
                device_id=window.device_id,
                boot_id=window.boot_id,
                sequence=window.sequence,
                ack=result["ack"],
            )

        raise AssertionError("bounded retry loop exited unexpectedly")
