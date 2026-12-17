"""Tenant-scoped, redacted fleet reporting with reproducible provenance."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import uuid
from typing import Any

from gateway.notifications import FleetNotificationManager
from gateway.service import GatewayService

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class FleetReportError(ValueError):
    """A report request violates its scope or export contract."""


class FleetReportingService:
    def __init__(
        self,
        service: GatewayService,
        events: FleetNotificationManager,
        *,
        clock=time.time,
    ) -> None:
        self.service = service
        self.events = events
        self.clock = clock

    def export(
        self,
        token: str,
        *,
        tenant_id: str,
        since: float,
        until: float,
        device_ids: list[str] | None = None,
        format: str = "json",
    ) -> dict[str, Any]:
        principal = self.service.authenticate(
            token, role="operator", purpose="view_device_inventory"
        )
        if principal.tenant_id != tenant_id:
            raise PermissionError("access denied")
        allowed = set(principal.device_ids)
        if device_ids is not None and (
            not isinstance(device_ids, list)
            or not device_ids
            or any(not isinstance(item, str) or not _ID.fullmatch(item) for item in device_ids)
            or len(set(device_ids)) != len(device_ids)
        ):
            raise FleetReportError("device_ids must be a non-empty list of unique opaque identifiers")
        selected = allowed if device_ids is None else set(device_ids)
        if not selected or not selected <= allowed:
            raise PermissionError("access denied")
        if not isinstance(format, str) or format not in {"json", "csv"}:
            raise FleetReportError("report format must be json or csv")
        rows = self.events.list_events(
            tenant_id, selected, since=since, until=until, limit=10000
        )
        report_id = str(uuid.uuid4())
        generated_at = float(self.clock())
        records = [
            {
                "event_id": row["event_id"],
                "device_id": row["device_id"],
                "event_type": row["event_type"],
                "severity": row["severity"],
                "occurred_at": row["occurred_at"],
                "state": row["state"],
                "acknowledged_at": row["acknowledged_at"],
                "details": row["details"],
            }
            for row in rows
        ]
        if format == "json":
            content = json.dumps(records, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        else:
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(
                stream,
                fieldnames=[
                    "event_id", "device_id", "event_type", "severity", "occurred_at",
                    "state", "acknowledged_at", "details",
                ],
                lineterminator="\n",
            )
            writer.writeheader()
            for record in records:
                item = dict(record)
                item["details"] = json.dumps(item["details"], sort_keys=True, separators=(",", ":"))
                writer.writerow(item)
            content = stream.getvalue()
        content_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
        provenance = {
            "schema_version": 1,
            "report_id": report_id,
            "tenant_id": tenant_id,
            "device_ids": sorted(selected),
            "since": float(since),
            "until": float(until),
            "generated_at": generated_at,
            "row_count": len(records),
            "format": format,
            "content_sha256": content_sha256,
        }
        provenance["provenance_sha256"] = hashlib.sha256(
            json.dumps(provenance, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        self.service.audit_writer.record(
            principal, action="device_inventory_read", resource_type="service",
            resource_id="fleet-report", purpose="view_device_inventory", outcome="success",
        )
        return {"report_id": report_id, "format": format, "content": content, "provenance": provenance}
