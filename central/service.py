"""Authenticated site-scoped batch ingestion and read APIs."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Mapping

from .auth import validate_fingerprint
from api.cursors import decode_cursor, encode_cursor
from observability.logging import bind_log_context, log_event
from observability.tracing import validate_event_trace_contexts
from .store import (CentralAuthorizationError, CentralError, CentralStore,
                    SiteGateway)

_EVENT_FIELDS = {
    "event_id", "device_id", "sequence", "device_timestamp_ms",
    "state", "fault_code", "source_class", "human_data",
}
_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_STATES = {"current", "stale", "unavailable", "invalid", "fault", "danger"}
_FAULT_CODES = {
    "sensor_disconnected", "link_lost", "clock_invalid", "frame_invalid",
    "storage_fault", "watchdog_reset", "brownout",
}
_MAX_SQLITE_INTEGER = (1 << 63) - 1


class CentralService:
    def __init__(self, store: CentralStore, *, max_batch_events: int = 100,
                 max_batch_bytes: int = 65536, freshness_seconds: int = 120, clock=time.time) -> None:
        if type(max_batch_events) is not int or not 1 <= max_batch_events <= 1000:
            raise CentralError("max_batch_events must be between 1 and 1000")
        if type(max_batch_bytes) is not int or not 1024 <= max_batch_bytes <= 4 * 1024 * 1024:
            raise CentralError("max_batch_bytes must be between 1024 and 4 MiB")
        if type(freshness_seconds) is not int or freshness_seconds <= 0:
            raise CentralError("freshness_seconds must be explicitly positive")
        self.store = store
        self.max_batch_events = max_batch_events
        self.max_batch_bytes = max_batch_bytes
        self.freshness_seconds = freshness_seconds
        self._clock = clock

    def register_site_gateway(self, tenant_id: str, site_id: str, gateway_id: str,
                              certificate_sha256: str) -> SiteGateway:
        return self.store.register_site_gateway(tenant_id, site_id, gateway_id, certificate_sha256)

    def _site(self, certificate_sha256: str) -> SiteGateway:
        try:
            fingerprint = validate_fingerprint(certificate_sha256)
        except ValueError as exc:
            raise CentralAuthorizationError("authenticated client certificate is required") from exc
        site = self.store.site_for_certificate(fingerprint)
        if site is None or not site.enabled:
            raise CentralAuthorizationError("client certificate is not registered to an active site Gateway")
        return site

    @staticmethod
    def _validate_event(event: Any) -> dict[str, Any]:
        if not isinstance(event, Mapping) or set(event) != _EVENT_FIELDS:
            raise CentralError("event contains missing or unknown fields")
        event_id = event.get("event_id")
        device_id = event.get("device_id")
        sequence = event.get("sequence")
        timestamp = event.get("device_timestamp_ms")
        state = event.get("state")
        fault = event.get("fault_code")
        if (
            not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id)
            or not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id)
            or type(sequence) is not int or not 1 <= sequence <= _MAX_SQLITE_INTEGER
            or type(timestamp) is not int or not 0 <= timestamp <= _MAX_SQLITE_INTEGER
            or not isinstance(state, str) or state not in _STATES
            or (fault is not None and (not isinstance(fault, str) or fault not in _FAULT_CODES))
            or (state in {"unavailable", "invalid", "fault"} and fault is None)
            or (state not in {"unavailable", "invalid", "fault"} and fault is not None)
            or event.get("source_class") != "synthetic"
            or event.get("human_data") is not False
        ):
            raise CentralError("only bounded synthetic/non-human events with explicit fault semantics are accepted")
        return dict(event)

    def ingest_envelope(
        self, certificate_sha256: str, envelope: Any, *,
        raw_size: int | None = None, request_trace_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(envelope, dict):
            raise CentralError("batch envelope contains missing or unknown fields")
        envelope_keys = set(envelope)
        required_keys = {"protocol_version", "tenant_id", "events"}
        if envelope_keys not in (required_keys, required_keys | {"trace_contexts"}):
            raise CentralError("batch envelope contains missing or unknown fields")
        if type(envelope.get("protocol_version")) is not int or envelope["protocol_version"] != 1:
            raise CentralError("unsupported batch protocol version")
        tenant_id = envelope.get("tenant_id")
        if not isinstance(tenant_id, str) or not _IDENTIFIER.fullmatch(tenant_id):
            raise CentralError("an explicit tenant identifier is required")
        events = envelope.get("events")
        if not isinstance(events, list) or not 1 <= len(events) <= self.max_batch_events:
            raise CentralError("batch event count is outside the configured limit")
        try:
            encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise CentralError("batch must contain finite JSON values") from exc
        if len(encoded) > self.max_batch_bytes or (raw_size is not None and raw_size > self.max_batch_bytes):
            raise CentralError("batch exceeds the configured byte limit")
        site = self._site(certificate_sha256)
        if site.tenant_id != tenant_id:
            raise CentralAuthorizationError("batch tenant does not match the authenticated site Gateway")
        normalized = [self._validate_event(event) for event in events]
        event_ids = [event["event_id"] for event in normalized]
        if len(event_ids) != len(set(event_ids)):
            raise CentralError("batch contains duplicate event IDs")
        try:
            trace_ids = validate_event_trace_contexts(event_ids, envelope.get("trace_contexts"))
            if request_trace_id is not None:
                if not isinstance(request_trace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_trace_id) or request_trace_id == "0" * 32:
                    raise ValueError("request trace identifier is invalid")
                if not trace_ids and len(event_ids) == 1:
                    trace_ids[event_ids[0]] = request_trace_id
        except ValueError as exc:
            raise CentralError("batch trace metadata is invalid") from exc
        accepted = self.store.ingest_batch(site, normalized, trace_ids=trace_ids)
        correlation_trace = request_trace_id or next(iter(trace_ids.values()), None)
        with bind_log_context(
            correlation_id=correlation_trace,
            trace_id=correlation_trace,
            source_class="synthetic",
            origin="central",
        ):
            log_event(
                logging.getLogger(__name__), logging.INFO,
                service="central", component="central.service",
                event="telemetry.batch.committed",
                message="Central durably committed telemetry batch",
                attributes={
                    "operation": "batch_ingest",
                    "outcome": "accepted",
                    "event_count": len(accepted),
                },
                source_class="synthetic", origin="central",
            )
        return {
            "protocol_version": 1,
            "acknowledgement": "durable-commit",
            "accepted_event_ids": accepted,
            "retryable": {},
            "permanent": {},
        }

    def _freshness(self, last_received_at: float | None) -> dict[str, Any]:
        if last_received_at is None:
            return {"age_seconds": None, "freshness": "unknown", "connectivity": "no_recent_events"}
        age = max(0, int(float(self._clock()) - float(last_received_at)))
        return {
            "age_seconds": age,
            "freshness": "fresh" if age <= self.freshness_seconds else "stale",
            "connectivity": "recently_seen" if age <= self.freshness_seconds else "no_recent_events",
        }

    def site(self, certificate_sha256: str) -> dict[str, Any]:
        site = self._site(certificate_sha256)
        status = self.store.site_status(site.tenant_id, site.site_id)
        status.update(self._freshness(status["last_received_at"]))
        return {
            "tenant_id": site.tenant_id, "site_id": site.site_id,
            "gateway_id": site.gateway_id, **status,
        }

    def fleet(self, certificate_sha256: str) -> dict[str, Any]:
        site = self._site(certificate_sha256)
        site_view = self.site(certificate_sha256)
        devices = self.store.fleet(site.tenant_id, site.site_id)
        for device in devices:
            device.update(self._freshness(device["last_received_at"]))
        return {"tenant_id": site.tenant_id, "site_id": site.site_id,
                "gateway_id": site.gateway_id, "site": site_view, "devices": devices}

    def fleet_page(
        self,
        certificate_sha256: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise CentralError("fleet page size is outside the supported bound")
        site = self._site(certificate_sha256)
        current_snapshot = self.store.latest_event_id(site.tenant_id, site.site_id)
        scope = f"central.fleet:{site.tenant_id}:{site.site_id}"
        after_device_id, snapshot_id = decode_cursor(
            cursor,
            scope,
            current_snapshot=current_snapshot,
            default_after="",
        )
        if not isinstance(after_device_id, str):
            raise CentralError("fleet cursor position is invalid")
        devices, has_more = self.store.fleet_page(
            site.tenant_id,
            site.site_id,
            after_device_id=after_device_id,
            snapshot_id=snapshot_id,
            limit=limit,
        )
        for device in devices:
            device.update(self._freshness(device["last_received_at"]))
        next_cursor = (
            encode_cursor(scope, after=devices[-1]["device_id"], snapshot=snapshot_id)
            if has_more and devices
            else None
        )
        site_view = self.site(certificate_sha256)
        return {
            "tenant_id": site.tenant_id,
            "site_id": site.site_id,
            "gateway_id": site.gateway_id,
            "site": site_view,
            "devices": devices,
            "next_cursor": next_cursor,
        }

    def device(self, certificate_sha256: str, device_id: str) -> dict[str, Any] | None:
        site = self._site(certificate_sha256)
        if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
            raise CentralError("device identifier is invalid")
        device = self.store.device(site.tenant_id, site.site_id, device_id)
        if device is not None:
            device.update(self._freshness(device["last_received_at"]))
            device["tenant_id"] = site.tenant_id
            device["site_id"] = site.site_id
        return device

    def worker_device_snapshot(self, tenant_id: str, site_id: str, device_id: str) -> dict[str, Any]:
        """Return an operational-only projection for a server-authorized worker assignment."""
        if (
            not isinstance(tenant_id, str) or not _IDENTIFIER.fullmatch(tenant_id)
            or not isinstance(site_id, str) or not _IDENTIFIER.fullmatch(site_id)
            or not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id)
        ):
            raise CentralAuthorizationError("worker device scope is invalid")
        device = self.store.device(tenant_id, site_id, device_id)
        if device is None:
            return {
                "device_id": device_id,
                "state": "unavailable",
                "fault_code": None,
                "source_class": "synthetic",
                **self._freshness(None),
            }
        return {
            "device_id": device_id,
            "state": device["state"],
            "fault_code": device["fault_code"],
            "source_class": device["source_class"],
            **self._freshness(device["last_received_at"]),
        }

    def replay_snapshot(self, certificate_sha256: str) -> tuple[str, str, int]:
        site = self._site(certificate_sha256)
        snapshot_id = self.store.latest_event_id(site.tenant_id, site.site_id)
        return site.tenant_id, site.site_id, snapshot_id

    def replay(
        self,
        certificate_sha256: str,
        *,
        after_id: int = 0,
        snapshot_id: int | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        site = self._site(certificate_sha256)
        if snapshot_id is None:
            snapshot_id = max(
                after_id,
                self.store.latest_event_id(site.tenant_id, site.site_id),
            )
        rows = self.store.replay(
            site.tenant_id, site.site_id,
            after_id=after_id, snapshot_id=snapshot_id, limit=limit + 1,
        )
        has_more = len(rows) > limit
        events = rows[:limit]
        trace_contexts = {
            event["event_id"]: event.pop("trace_id")
            for event in events if event.get("trace_id") is not None
        }
        return {
            "tenant_id": site.tenant_id,
            "site_id": site.site_id,
            "events": events,
            "trace_contexts": trace_contexts,
            "next_cursor": events[-1]["id"] if events else after_id,
            "snapshot_id": snapshot_id,
            "has_more": has_more,
        }

    def replay_for_scope(self, tenant_id: str, site_id: str, *,
                         after_id: int = 0, limit: int = 100) -> dict[str, Any]:
        if not isinstance(tenant_id, str) or not tenant_id or not isinstance(site_id, str) or not site_id:
            raise CentralAuthorizationError("tenant and site scope are required")
        status = self.store.site_status(tenant_id, site_id)
        if status["gateway_count"] < 1:
            raise CentralAuthorizationError("site has no active Gateway identity")
        events = self.store.replay(tenant_id, site_id, after_id=after_id, limit=limit)
        return {"tenant_id": tenant_id, "site_id": site_id,
                "events": events, "next_cursor": events[-1]["id"] if events else after_id}

    def delete_device(self, certificate_sha256: str, device_id: str) -> None:
        site = self._site(certificate_sha256)
        if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
            raise CentralError("device identifier is invalid")
        self.store.delete_device(site.tenant_id, site.site_id, device_id)
