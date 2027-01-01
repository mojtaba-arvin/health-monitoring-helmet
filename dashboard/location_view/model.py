"""Provider-neutral, fail-closed location snapshot validation."""
from __future__ import annotations

import math
from typing import Any

SOURCES = {"gnss", "uwb", "ble", "wifi", "fused", "unknown"}
EVIDENCE = {"simulated", "physical"}
FRESHNESS = {"fresh", "stale", "missing"}
UNKNOWN_REASONS = {
    "NO_FIX", "NO_ANCHORS", "NO_BEACONS", "NO_ACCESS_POINTS",
    "INSUFFICIENT_EVIDENCE", "PROVIDER_UNAVAILABLE", "NOT_CONFIGURED",
    "CONFLICTING_SOURCES",
}


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def validate_snapshot(snapshot: Any) -> dict[str, Any]:
    """Validate a versioned location snapshot without inventing coordinates or quality."""
    if not isinstance(snapshot, dict) or set(snapshot) != {
        "schema_version", "snapshot_id", "generated_at_utc_us", "evidence_scope", "points"
    }:
        raise ValueError("location snapshot has missing or unknown fields")
    if snapshot["schema_version"] != 1 or snapshot["evidence_scope"] not in {
        "SOFTWARE_SIMULATION_ONLY", "MIXED_EVIDENCE", "PHYSICAL_SOURCE_UNCERTIFIED"
    }:
        raise ValueError("unsupported location snapshot version or evidence scope")
    if not isinstance(snapshot["snapshot_id"], str) or not snapshot["snapshot_id"]:
        raise ValueError("snapshot_id is required")
    if isinstance(snapshot["generated_at_utc_us"], bool) or not isinstance(snapshot["generated_at_utc_us"], int) or snapshot["generated_at_utc_us"] <= 0:
        raise ValueError("generated_at_utc_us must be a positive integer")
    if not isinstance(snapshot["points"], list) or len(snapshot["points"]) > 64:
        raise ValueError("points must be a bounded list")
    if snapshot["evidence_scope"] == "SOFTWARE_SIMULATION_ONLY" and any(
        not isinstance(point, dict) or point.get("evidence_class") != "simulated"
        for point in snapshot["points"]
    ):
        raise ValueError("software-only snapshot cannot contain physical evidence")
    seen: set[str] = set()
    for point in snapshot["points"]:
        if not isinstance(point, dict) or set(point) != {
            "point_id", "source", "evidence_class", "freshness", "position",
            "accuracy_m", "confidence", "timestamp_utc_us", "last_valid_utc_us"
        }:
            raise ValueError("location point has missing or unknown fields")
        point_id = point["point_id"]
        if not isinstance(point_id, str) or not point_id or point_id in seen:
            raise ValueError("point_id must be unique and non-empty")
        seen.add(point_id)
        if point["source"] not in SOURCES or point["evidence_class"] not in EVIDENCE:
            raise ValueError("unsupported location source or evidence class")
        if point["freshness"] not in FRESHNESS:
            raise ValueError("unsupported freshness state")
        accuracy = point["accuracy_m"]
        confidence = point["confidence"]
        if accuracy is not None and _finite_number(accuracy, "accuracy_m") <= 0:
            raise ValueError("accuracy_m must be positive")
        if confidence is not None and not 0 <= _finite_number(confidence, "confidence") <= 1:
            raise ValueError("confidence must be normalized between zero and one")
        timestamp = point["timestamp_utc_us"]
        last_valid = point["last_valid_utc_us"]
        position = point["position"]
        if point["freshness"] == "missing":
            if timestamp is not None or last_valid is not None or accuracy is not None or confidence is not None:
                raise ValueError("missing positions cannot carry time, accuracy, or confidence")
            if not isinstance(position, dict) or position.get("kind") != "unknown" or position.get("reason") not in UNKNOWN_REASONS or set(position) != {"kind", "reason"}:
                raise ValueError("missing positions require a typed unknown reason")
            continue
        if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in (timestamp, last_valid)):
            raise ValueError("observed positions require positive timestamps")
        if last_valid < timestamp:
            raise ValueError("last-valid timestamp cannot precede the observation")
        if not isinstance(position, dict):
            raise ValueError("known positions require a typed position")
        kind = position.get("kind")
        if kind == "geographic":
            if set(position) != {"kind", "latitude_deg", "longitude_deg", "reference"} or position["reference"] != "WGS84":
                raise ValueError("geographic position must declare WGS84 coordinates")
            lat = _finite_number(position["latitude_deg"], "latitude_deg")
            lon = _finite_number(position["longitude_deg"], "longitude_deg")
            if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise ValueError("geographic coordinates are out of range")
        elif kind == "indoor":
            if set(position) != {"kind", "zone_id", "floor", "floor_id", "x_m", "y_m", "coordinate_frame_id"}:
                raise ValueError("indoor position has missing or unknown fields")
            if isinstance(position["zone_id"], bool) or not isinstance(position["zone_id"], int) or position["zone_id"] <= 0:
                raise ValueError("indoor zone_id must be positive")
            if isinstance(position["floor"], bool) or not isinstance(position["floor"], int):
                raise ValueError("indoor floor must be an integer")
            for key in ("floor_id", "coordinate_frame_id"):
                if not isinstance(position[key], str) or not position[key] or len(position[key]) > 64:
                    raise ValueError(f"{key} must be a bounded identifier")
            for key in ("x_m", "y_m"):
                if not 0 <= _finite_number(position[key], key) <= 1000:
                    raise ValueError(f"{key} is outside the local floor-plan frame")
        else:
            raise ValueError("observed positions must be geographic or indoor")
        if point["source"] == "unknown":
            raise ValueError("unknown source cannot claim a known position")
    return snapshot


def load_demo_snapshot(path) -> dict[str, Any]:
    """Load and validate the repository-pinned synthetic demonstration snapshot."""
    import json
    from pathlib import Path

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_snapshot(payload)
