"""Explicit mTLS HTTPS transport for the synthetic-only gateway outbox."""
from __future__ import annotations

import json
import math
import re
import secrets
import ssl
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from observability.tracing import (
    TraceContext, extract_trace_context, start_span, trace_context_from_span, tracing_from_environment,
)

from .delivery import BatchOutcome
from .store import GatewayError

_REASON = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_STATES = {"current", "stale", "unavailable", "invalid", "fault", "danger"}
_FAULT_CODES = {
    "sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
    "storage_fault", "watchdog_reset", "brownout",
}
_MAX_SQLITE_INTEGER = (1 << 63) - 1
_EVENT_FIELDS = {
    "event_id", "device_id", "sequence", "device_timestamp_ms",
    "state", "fault_code", "source_class", "human_data",
}
_RESPONSE_FIELDS = {
    "protocol_version", "acknowledgement", "accepted_event_ids", "retryable", "permanent",
}


@dataclass(frozen=True)
class HttpsTransportConfig:
    """All network and mTLS settings must be supplied explicitly by the caller."""

    endpoint_url: str
    tenant_id: str
    ca_bundle: Path
    client_certificate: Path
    client_key: Path
    timeout_seconds: float
    max_request_bytes: int
    max_response_bytes: int

    def __post_init__(self) -> None:
        try:
            parsed = urlsplit(self.endpoint_url)
            _ = parsed.port
        except (TypeError, ValueError) as exc:
            raise GatewayError("upstream endpoint URL is invalid") from exc
        if (
            parsed.scheme.lower() != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise GatewayError("upstream endpoint must be HTTPS without userinfo, query, or fragment")
        if not isinstance(self.tenant_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", self.tenant_id):
            raise GatewayError("an explicit bounded tenant identifier is required")
        if (
            type(self.timeout_seconds) not in (int, float)
            or not math.isfinite(self.timeout_seconds)
            or self.timeout_seconds <= 0
            or type(self.max_request_bytes) is not int
            or self.max_request_bytes <= 0
            or type(self.max_response_bytes) is not int
            or self.max_response_bytes <= 0
        ):
            raise GatewayError("timeout and request/response byte limits must be finite and positive")
        for path in (self.ca_bundle, self.client_certificate, self.client_key):
            if not isinstance(path, (str, Path)) or not Path(path).is_file():
                raise GatewayError("CA bundle, client certificate, and private key must be explicit existing files")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpsUpstreamTransport:
    """mTLS client; no endpoint or credentials are loaded implicitly."""

    def __init__(self, config: HttpsTransportConfig) -> None:
        self.config = config
        try:
            self._tracer = tracing_from_environment("gateway").get_tracer(
                "health-monitoring-helmet.gateway.transport",
            )
        except RuntimeError:
            self._tracer = None
        context = ssl.create_default_context(cafile=str(config.ca_bundle))
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(
            certfile=str(config.client_certificate),
            keyfile=str(config.client_key),
        )
        self._opener = build_opener(
            ProxyHandler({}),
            HTTPSHandler(context=context),
            _NoRedirect(),
        )

    @staticmethod
    def _retry_all(event_ids: set[str], reason: str) -> BatchOutcome:
        return BatchOutcome(frozenset(), {event_id: reason for event_id in event_ids},
                            {}, True, "http-response")

    @staticmethod
    def _http_failure(status: int, event_ids: set[str]) -> BatchOutcome:
        if 300 <= status < 400:
            reason = "redirect_rejected"
            permanent = {event_id: reason for event_id in event_ids}
            return BatchOutcome(frozenset(), {}, permanent, True, "http-response")
        if status in {401, 403, 408, 425, 429} or status >= 500:
            return HttpsUpstreamTransport._retry_all(event_ids, "upstream_unavailable")
        permanent = {event_id: "upstream_rejected" for event_id in event_ids}
        return BatchOutcome(frozenset(), {}, permanent, True, "http-response")

    def send_batch(self, tenant_id: str, events: Sequence[Mapping[str, Any]]) -> BatchOutcome:
        if tenant_id != self.config.tenant_id:
            raise GatewayError("HTTPS transport tenant scope does not match the delivery worker")
        if not isinstance(events, Sequence) or isinstance(events, (str, bytes)) or not events:
            raise GatewayError("HTTPS delivery requires a non-empty event batch")
        event_ids: set[str] = set()
        normalized = []
        trace_contexts: list[dict[str, str]] = []
        request_parent_traceparent: str | None = None
        for event in events:
            if not isinstance(event, Mapping):
                raise GatewayError("upstream event contains missing or unknown fields")
            event_keys = set(event)
            allowed_event_keys = (
                _EVENT_FIELDS,
                _EVENT_FIELDS | {"trace_id"},
                _EVENT_FIELDS | {"trace_id", "_traceparent"},
            )
            if not any(event_keys == allowed for allowed in allowed_event_keys):
                raise GatewayError("upstream event contains missing or unknown fields")
            event_id = event.get("event_id")
            device_id = event.get("device_id")
            sequence = event.get("sequence")
            timestamp = event.get("device_timestamp_ms")
            state = event.get("state")
            fault = event.get("fault_code")
            if (
                not isinstance(event_id, str)
                or not _EVENT_ID.fullmatch(event_id)
                or event_id in event_ids
                or not isinstance(device_id, str)
                or not _DEVICE_ID.fullmatch(device_id)
                or type(sequence) is not int or sequence <= 0 or sequence > _MAX_SQLITE_INTEGER
                or type(timestamp) is not int or timestamp < 0 or timestamp > _MAX_SQLITE_INTEGER
                or not isinstance(state, str) or state not in _STATES
                or (fault is not None and (not isinstance(fault, str) or fault not in _FAULT_CODES))
                or (state in {"unavailable", "invalid", "fault"} and fault is None)
                or (state not in {"unavailable", "invalid", "fault"} and fault is not None)
                or event.get("source_class") != "synthetic"
                or event.get("human_data") is not False
            ):
                raise GatewayError("only unique, validated synthetic non-human events may be exported")
            event_ids.add(event_id)
            event_payload = dict(event)
            trace_id = event_payload.pop("trace_id", None)
            parent_traceparent = event_payload.pop("_traceparent", None)
            if parent_traceparent is not None:
                parsed_parent = extract_trace_context({"traceparent": parent_traceparent})
                if parsed_parent.status != "valid" or (
                    trace_id is not None and parsed_parent.context.trace_id != trace_id
                ):
                    raise GatewayError("upstream event parent trace metadata is invalid")
                trace_id = parsed_parent.context.trace_id
            if trace_id is not None:
                if (
                    not isinstance(trace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", trace_id)
                    or trace_id == "0" * 32
                ):
                    raise GatewayError("upstream event trace metadata is invalid")
                trace_contexts.append({"event_id": event_id, "trace_id": trace_id})
                if request_parent_traceparent is None:
                    request_parent_traceparent = (
                        parent_traceparent
                        or TraceContext(trace_id, secrets.token_hex(8)).traceparent
                    )
            normalized.append(event_payload)

        envelope = {
            "protocol_version": 1,
            "tenant_id": tenant_id,
            "events": normalized,
        }
        if trace_contexts:
            envelope["trace_contexts"] = trace_contexts
        raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        if len(raw) > self.config.max_request_bytes:
            raise GatewayError("upstream request exceeds the configured byte limit")

        response_bytes = b""
        with start_span(
            self._tracer, "gateway.upstream_delivery",
            traceparent=request_parent_traceparent,
            attributes={"operation.name": "upstream_delivery", "transport": "https"},
        ) as span:
            current_trace = trace_context_from_span(span)
            if current_trace is not None:
                request_traceparent = current_trace.traceparent
            elif request_parent_traceparent is not None:
                parent = extract_trace_context({"traceparent": request_parent_traceparent}).context
                request_traceparent = TraceContext(
                    parent.trace_id, secrets.token_hex(8), parent.trace_flags,
                ).traceparent
            else:
                request_traceparent = None
            request = Request(
                self.config.endpoint_url,
                data=raw,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "health-monitoring-helmet-gateway/1",
                    **({"traceparent": request_traceparent} if request_traceparent else {}),
                },
                method="POST",
            )
            try:
                with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                    status = int(response.status)
                    if not 200 <= status < 300:
                        return self._http_failure(status, event_ids)
                    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    if content_type != "application/json":
                        return self._retry_all(event_ids, "invalid_upstream_response")
                    response_bytes = response.read(self.config.max_response_bytes + 1)
            except HTTPError as exc:
                return self._http_failure(int(exc.code), event_ids)

        if len(response_bytes) > self.config.max_response_bytes:
            return self._retry_all(event_ids, "response_too_large")

        def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = value
            return result

        try:
            response = json.loads(response_bytes.decode("utf-8"), object_pairs_hook=unique_keys)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return self._retry_all(event_ids, "invalid_upstream_response")
        if not isinstance(response, dict) or set(response) != _RESPONSE_FIELDS:
            return self._retry_all(event_ids, "invalid_upstream_response")
        if type(response["protocol_version"]) is not int or response["protocol_version"] != 1:
            return self._retry_all(event_ids, "unsupported_upstream_protocol")
        if response["acknowledgement"] != "durable-commit":
            return self._retry_all(event_ids, "durable_ack_missing")

        accepted = response["accepted_event_ids"]
        retryable = response["retryable"]
        permanent = response["permanent"]
        if (
            not isinstance(accepted, list)
            or any(not isinstance(item, str) for item in accepted)
            or len(accepted) != len(set(accepted))
            or not isinstance(retryable, dict)
            or not isinstance(permanent, dict)
            or any(not isinstance(key, str) or not isinstance(value, str) or not _REASON.fullmatch(value)
                   for mapping in (retryable, permanent) for key, value in mapping.items())
        ):
            return self._retry_all(event_ids, "invalid_upstream_response")
        accepted_ids = set(accepted)
        retryable_ids = set(retryable)
        permanent_ids = set(permanent)
        if (
            accepted_ids & retryable_ids
            or accepted_ids & permanent_ids
            or retryable_ids & permanent_ids
            or accepted_ids | retryable_ids | permanent_ids != event_ids
        ):
            return self._retry_all(event_ids, "invalid_upstream_response")
        return BatchOutcome(frozenset(accepted_ids), retryable, permanent, True, "durable-commit")
