#!/usr/bin/env python3
"""Build a deterministic, fail-closed resource budget from a hardware profile.

Only declared profile values are calculated. Measured values remain UNKNOWN
until separate accepted evidence is integrated; unknown values are never
normalized to zero.
"""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

TOOL_ID = "health-monitoring-helmet-profile-budget"
TOOL_VERSION = "1.0.0"

RAIL_MEASURED_METRICS = (
    "average_current_ma",
    "peak_current_ma",
    "startup_peak_current_ma",
    "duty_cycle_percent",
)
DEVICE_MEASURED_METRICS = RAIL_MEASURED_METRICS + (
    "flash_bytes",
    "ram_bytes",
    "runtime_cost_us",
)
FIRMWARE_MEASURED_METRICS = ("flash_bytes", "ram_bytes", "runtime_cost_us")


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not result.is_finite():
        return None
    return result


def _decimal_text(value: Decimal) -> str:
    normalized = value.normalize()
    rendered = format(normalized, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _declared(value: Any, reason: str) -> dict[str, str]:
    parsed = _decimal(value)
    if parsed is None:
        return {"state": "UNKNOWN", "reason": reason}
    return {"state": "DECLARED", "value": _decimal_text(parsed)}


def _declared_integer(value: Any, reason: str) -> dict[str, str]:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return {"state": "UNKNOWN", "reason": reason}
    return {"state": "DECLARED", "value": str(value)}


def _measured_unknown(scope: str, metric: str) -> dict[str, str]:
    return {
        "state": "UNKNOWN",
        "reason": f"No accepted {scope} measurement evidence declares {metric}.",
    }


def _measured_values(scope: str, metrics: tuple[str, ...]) -> dict[str, dict[str, str]]:
    return {metric: _measured_unknown(scope, metric) for metric in metrics}


def _unknown(path: str, reason: str) -> dict[str, str]:
    return {"path": path, "reason": reason}


def _unique_unknowns(items: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for item in items:
        if item["path"] not in seen:
            seen.add(item["path"])
            result.append(item)
    return result


def _required_decimal(value: Any, path: str) -> Decimal:
    parsed = _decimal(value)
    if parsed is None or parsed <= 0:
        raise ValueError(f"{path} must be a positive declared number")
    return parsed


def _identifier(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{path} must be a non-empty identifier")
    return value


def build_budget(profile: dict[str, Any], profile_sha256: str | None = None) -> dict[str, Any]:
    """Calculate declared rail limits and per-channel payload rates."""
    profile_id = _identifier(profile.get("profile_id"), "profile_id")
    revision = profile.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError("revision must be a positive integer")

    if profile_sha256 is None:
        canonical = json.dumps(
            profile,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=lambda value: _decimal_text(value) if isinstance(value, Decimal) else str(value),
        ).encode("utf-8")
        profile_sha256 = hashlib.sha256(canonical).hexdigest()
    if len(profile_sha256) != 64 or any(ch not in "0123456789abcdef" for ch in profile_sha256):
        raise ValueError("profile_sha256 must be a lowercase SHA-256 digest")

    raw_rails = profile.get("power_rails", [])
    raw_devices = profile.get("devices", [])
    if not isinstance(raw_rails, list) or not isinstance(raw_devices, list):
        raise ValueError("power_rails and devices must be arrays")

    rail_by_id: dict[str, dict[str, Any]] = {}
    for rail in raw_rails:
        rail_id = _identifier(rail.get("rail_id"), "power_rails[].rail_id")
        if rail_id in rail_by_id:
            raise ValueError(f"duplicate power rail identifier: {rail_id}")
        rail_by_id[rail_id] = rail

    device_ids: set[str] = set()
    devices_by_rail: dict[str, list[dict[str, Any]]] = {rail_id: [] for rail_id in rail_by_id}
    device_outputs: list[dict[str, Any]] = []
    unknowns: list[dict[str, str]] = []
    declarations_complete = bool(raw_rails) and bool(raw_devices)
    if not raw_rails:
        unknowns.append(_unknown("power_rails", "No power rails are declared in the profile."))
    if not raw_devices:
        unknowns.append(_unknown("devices", "No device descriptors are declared in the profile."))

    for device in raw_devices:
        device_id = _identifier(device.get("device_id"), "devices[].device_id")
        if device_id in device_ids:
            raise ValueError(f"duplicate device identifier: {device_id}")
        device_ids.add(device_id)
        role = device.get("role", "UNKNOWN")
        electrical = device.get("electrical") or {}
        measurement = device.get("measurement") or {}

        rail_id = electrical.get("power_rail_id")
        if isinstance(rail_id, str) and rail_id in rail_by_id:
            rail_value = {"state": "DECLARED", "value": rail_id}
            devices_by_rail[rail_id].append(device)
        else:
            reason = (
                f"Device {device_id} has no declared power_rail_id."
                if not rail_id
                else f"Device {device_id} references unknown power rail {rail_id}."
            )
            rail_value = {"state": "UNKNOWN", "reason": reason}
            unknowns.append(_unknown(f"devices.{device_id}.electrical.power_rail_id", reason))
            declarations_complete = False

        current = _decimal(electrical.get("max_current_ma"))
        if current is None or current <= 0:
            current_value = {
                "state": "UNKNOWN",
                "reason": f"Device {device_id} has no positive declared max_current_ma.",
            }
            unknowns.append(
                _unknown(
                    f"devices.{device_id}.electrical.max_current_ma",
                    "Maximum device current draw is not declared.",
                )
            )
            declarations_complete = False
        else:
            current_value = {"state": "DECLARED", "value": _decimal_text(current)}

        sample_rate = _decimal((measurement.get("sample_rate_hz") or {}).get("max"))
        if sample_rate is None or sample_rate <= 0:
            sample_rate_value = {
                "state": "UNKNOWN",
                "reason": "Maximum sample rate is not declared.",
            }
            unknowns.append(
                _unknown(
                    f"devices.{device_id}.measurement.sample_rate_hz.max",
                    "Maximum sample rate is not declared.",
                )
            )
            declarations_complete = False
        else:
            sample_rate_value = {"state": "DECLARED", "value": _decimal_text(sample_rate)}

        resolution = measurement.get("resolution_bits")
        if isinstance(resolution, bool) or not isinstance(resolution, int) or resolution <= 0:
            resolution_value = {
                "state": "UNKNOWN",
                "reason": "Measurement resolution_bits is not declared.",
            }
            unknowns.append(
                _unknown(
                    f"devices.{device_id}.measurement.resolution_bits",
                    "Measurement resolution is not declared.",
                )
            )
            declarations_complete = False
        else:
            resolution_value = {"state": "DECLARED", "value": str(resolution)}

        if sample_rate is not None and sample_rate > 0 and isinstance(resolution, int) and not isinstance(resolution, bool) and resolution > 0:
            per_channel_payload = {
                "state": "DECLARED",
                "value": _decimal_text(sample_rate * Decimal(resolution)),
            }
        else:
            per_channel_payload = {
                "state": "UNKNOWN",
                "reason": "Per-channel payload rate requires declared maximum sample rate and resolution.",
            }

        aggregate_payload = {
            "state": "UNKNOWN",
            "reason": "Channel count and framing/transport overhead are not declared; aggregate throughput is not inferred.",
        }
        unknowns.append(
            _unknown(
                f"devices.{device_id}.measurement.channel_count",
                "Channel count is not declared; only per-channel payload rate can be calculated.",
            )
        )

        device_unknowns = [
            _unknown(
                f"devices.{device_id}.measured.{metric}",
                f"No accepted measurement evidence declares {metric}.",
            )
            for metric in DEVICE_MEASURED_METRICS
        ]
        unknowns.extend(device_unknowns)
        device_outputs.append(
            {
                "device_id": device_id,
                "role": role,
                "power_rail_id": rail_value,
                "declared_max_current_ma": current_value,
                "measurement": {
                    "quantity": measurement.get("quantity") or "UNKNOWN",
                    "sample_rate_hz_max": sample_rate_value,
                    "resolution_bits": resolution_value,
                    "per_channel_payload_bps": per_channel_payload,
                    "aggregate_payload_bps": aggregate_payload,
                },
                "measured": _measured_values(f"device {device_id}", DEVICE_MEASURED_METRICS),
                "unknowns": device_unknowns
                + [
                    _unknown(
                        f"devices.{device_id}.measurement.channel_count",
                        "Channel count and framing/transport overhead are not declared.",
                    )
                ],
            }
        )

    rail_outputs: list[dict[str, Any]] = []
    for rail_id, rail in rail_by_id.items():
        voltage = _required_decimal(rail.get("voltage_v"), f"power_rails.{rail_id}.voltage_v")
        maximum_current = _required_decimal(
            rail.get("max_current_ma"),
            f"power_rails.{rail_id}.max_current_ma",
        )
        assigned_devices = devices_by_rail[rail_id]
        device_currents = [
            _decimal((device.get("electrical") or {}).get("max_current_ma"))
            for device in assigned_devices
        ]
        if assigned_devices and all(value is not None and value > 0 for value in device_currents):
            total_current = sum((value for value in device_currents if value is not None), Decimal(0))
            total_value = {"state": "DECLARED", "value": _decimal_text(total_current)}
            headroom_value = {
                "state": "DECLARED",
                "value": _decimal_text(maximum_current - total_current),
            }
            capacity_status = (
                "EXCEEDS_DECLARED_LIMIT"
                if total_current > maximum_current
                else "WITHIN_DECLARED_LIMIT"
            )
        else:
            reason = (
                "At least one assigned device has unknown maximum current draw."
                if assigned_devices
                else "No devices are explicitly assigned to this rail; aggregate load is unknown."
            )
            total_value = {"state": "UNKNOWN", "reason": reason}
            headroom_value = {"state": "UNKNOWN", "reason": reason}
            capacity_status = "UNKNOWN"
            unknowns.append(
                _unknown(
                    f"power_rails.{rail_id}.declared_device_current_total_ma",
                    reason,
                )
            )
            declarations_complete = False

        rail_unknowns = [
            _unknown(
                f"power_rails.{rail_id}.measured.{metric}",
                f"No accepted measurement evidence declares {metric}.",
            )
            for metric in RAIL_MEASURED_METRICS
        ]
        unknowns.extend(rail_unknowns)
        rail_outputs.append(
            {
                "rail_id": rail_id,
                "declared_voltage_v": {"state": "DECLARED", "value": _decimal_text(voltage)},
                "declared_max_current_ma": {
                    "state": "DECLARED",
                    "value": _decimal_text(maximum_current),
                },
                "declared_max_power_mw": {
                    "state": "DECLARED",
                    "value": _decimal_text(voltage * maximum_current),
                },
                "assigned_device_ids": [
                    device["device_id"] for device in assigned_devices
                ],
                "declared_device_current_total_ma": total_value,
                "declared_current_headroom_ma": headroom_value,
                "capacity_status": capacity_status,
                "measured": _measured_values(f"rail {rail_id}", RAIL_MEASURED_METRICS),
                "unknowns": rail_unknowns,
            }
        )

    firmware_unknowns = [
        _unknown(
            f"firmware_resources.{metric}",
            f"No accepted firmware measurement evidence declares {metric}.",
        )
        for metric in FIRMWARE_MEASURED_METRICS
    ]
    unknowns.extend(firmware_unknowns)
    assumptions = [
        {
            "assumption_id": "A-POWER-001",
            "statement": "Declared rail power is voltage_v multiplied by max_current_ma.",
            "basis": "The exact profile revision's power_rails[].voltage_v and max_current_ma declarations.",
            "evidence_state": "DECLARED_PROFILE_ONLY",
            "evidence_refs": [],
        },
        {
            "assumption_id": "A-DATA-001",
            "statement": "Per-channel raw payload rate is maximum sample_rate_hz multiplied by resolution_bits.",
            "basis": "The exact device descriptor's measurement.sample_rate_hz.max and resolution_bits declarations.",
            "evidence_state": "DECLARED_PROFILE_ONLY",
            "evidence_refs": [],
        },
    ]

    return {
        "schema_version": 1,
        "budget_status": "DECLARED_LIMITS_ONLY" if declarations_complete else "PARTIAL",
        "profile": {
            "profile_id": profile_id,
            "revision": revision,
            "status": profile.get("status", "UNKNOWN"),
            "sha256": profile_sha256,
        },
        "rails": rail_outputs,
        "devices": device_outputs,
        "firmware_resources": {
            "measured": _measured_values("firmware", FIRMWARE_MEASURED_METRICS),
            "unknowns": firmware_unknowns,
        },
        "assumptions": assumptions,
        "unknowns": _unique_unknowns(unknowns),
        "provenance": {
            "tool_id": TOOL_ID,
            "tool_version": TOOL_VERSION,
            "profile_sha256": profile_sha256,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path, help="Source hardware-profile JSON")
    parser.add_argument("--output", type=Path, help="Output budget JSON path; defaults to stdout")
    args = parser.parse_args(argv)

    try:
        raw = args.profile.read_bytes()
        profile = json.loads(raw.decode("utf-8"), parse_float=Decimal)
        budget = build_budget(profile, hashlib.sha256(raw).hexdigest())
        rendered = json.dumps(budget, indent=2, sort_keys=True) + "\n"
        if args.output is None:
            sys.stdout.write(rendered)
        else:
            args.output.write_text(rendered, encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        print(f"profile budget error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
