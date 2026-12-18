"""Strict, hardware-independent sensor-window contract for synthetic/non-human ingest."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Mapping

from .store import GatewayError

EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
REASON_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
MAX_SQLITE_INTEGER = (1 << 63) - 1
MAX_CHANNELS = 16
MAX_SAMPLES_PER_WINDOW = 512
MAX_WINDOW_BYTES = 65_536
MODALITIES = {"ppg", "imu", "environmental", "power", "location"}
QUALITY_STATES = {"valid", "degraded", "invalid", "unavailable"}
UNITS_BY_MODALITY = {
    "ppg": {"adc_count"},
    "imu": {"milli_g", "milli_rad_s", "micro_m_s2", "micro_rad_s"},
    "environmental": {"milli_celsius", "milli_percent_rh", "pascal", "lux", "ppm", "voc_index"},
    "power": {"millivolt", "milliamp", "milliwatt", "milli_percent"},
    "location": {"microdegree", "millimeter", "floor_index"},
}


@dataclass(frozen=True)
class SensorWindow:
    """A bounded sample window with immutable source and configuration provenance."""

    event_id: str
    device_id: str
    boot_id: str
    sequence: int
    captured_at_ms: int
    profile: dict[str, Any]
    driver: dict[str, Any]
    configuration_id: int
    calibration_id: str | None
    modality: str
    source_class: str
    human_data: bool
    quality: dict[str, Any]
    provenance: dict[str, Any]
    channels: list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "event_id": self.event_id,
            "device_id": self.device_id,
            "boot_id": self.boot_id,
            "sequence": self.sequence,
            "captured_at_ms": self.captured_at_ms,
            "profile": dict(self.profile),
            "driver": dict(self.driver),
            "configuration_id": self.configuration_id,
            "calibration_id": self.calibration_id,
            "modality": self.modality,
            "source_class": self.source_class,
            "human_data": False,
            "quality": dict(self.quality),
            "provenance": dict(self.provenance),
            "channels": [dict(channel) for channel in self.channels],
        }

    @classmethod
    def validate(cls, data: Mapping[str, Any]) -> "SensorWindow":
        required = {
            "schema_version", "event_id", "device_id", "boot_id", "sequence",
            "captured_at_ms", "profile", "driver", "configuration_id",
            "calibration_id", "modality", "source_class", "human_data",
            "quality", "provenance", "channels",
        }
        if not isinstance(data, Mapping) or set(data) != required:
            raise GatewayError("sensor window has missing or unknown fields")
        if data["schema_version"] != 1 or type(data["schema_version"]) is not int:
            raise GatewayError("unsupported sensor-window schema version")
        source_class = data["source_class"]
        if (not isinstance(source_class, str)
                or source_class not in {"synthetic", "non_human_bench"}
                or data["human_data"] is not False):
            raise PermissionError("only explicitly classified synthetic/non-human windows are accepted")
        event_id, device_id, boot_id = data["event_id"], data["device_id"], data["boot_id"]
        if not isinstance(event_id, str) or not EVENT_ID.fullmatch(event_id):
            raise GatewayError("invalid immutable sensor-window event identity")
        if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
            raise GatewayError("invalid pseudonymous device identity")
        if not isinstance(boot_id, str) or not IDENTIFIER.fullmatch(boot_id):
            raise GatewayError("invalid device boot identity")
        sequence, captured = data["sequence"], data["captured_at_ms"]
        if (type(sequence) is not int or not 1 <= sequence <= MAX_SQLITE_INTEGER
                or type(captured) is not int or not 0 <= captured <= MAX_SQLITE_INTEGER):
            raise GatewayError("window sequence and capture time must be bounded integers")
        if type(data["configuration_id"]) is not int or not 1 <= data["configuration_id"] <= 0xFFFFFFFF:
            raise GatewayError("configuration_id must be a positive uint32")
        calibration_id = data["calibration_id"]
        if calibration_id is not None and (
            not isinstance(calibration_id, str) or not IDENTIFIER.fullmatch(calibration_id)
        ):
            raise GatewayError("calibration_id must be null or a bounded identifier")

        profile = data["profile"]
        if not isinstance(profile, Mapping) or set(profile) != {"profile_id", "revision", "sha256"}:
            raise GatewayError("profile binding must contain profile_id, revision and sha256")
        if (not isinstance(profile["profile_id"], str) or not IDENTIFIER.fullmatch(profile["profile_id"])
                or type(profile["revision"]) is not int or profile["revision"] <= 0
                or not isinstance(profile["sha256"], str) or not SHA256.fullmatch(profile["sha256"])):
            raise GatewayError("profile binding is invalid")

        driver = data["driver"]
        if not isinstance(driver, Mapping) or set(driver) != {"driver_id", "version"}:
            raise GatewayError("driver binding must contain driver_id and version")
        if (not isinstance(driver["driver_id"], str) or not IDENTIFIER.fullmatch(driver["driver_id"])
                or not isinstance(driver["version"], str) or not IDENTIFIER.fullmatch(driver["version"])):
            raise GatewayError("driver binding is invalid")

        modality = data["modality"]
        if not isinstance(modality, str) or modality not in MODALITIES:
            raise GatewayError("unsupported sensor modality")
        quality = data["quality"]
        if not isinstance(quality, Mapping) or set(quality) != {"state", "reason"}:
            raise GatewayError("quality must contain state and reason")
        if not isinstance(quality["state"], str) or quality["state"] not in QUALITY_STATES:
            raise GatewayError("unknown signal-quality state")
        reason = quality["reason"]
        if reason is not None and (not isinstance(reason, str) or not REASON_CODE.fullmatch(reason)):
            raise GatewayError("quality reason must be null or an uppercase bounded reason code")
        if quality["state"] == "valid" and reason is not None:
            raise GatewayError("valid quality cannot carry a fault reason")
        if quality["state"] != "valid" and not reason:
            raise GatewayError("non-valid quality requires an explicit reason")

        provenance = data["provenance"]
        if not isinstance(provenance, Mapping) or set(provenance) != {
            "source_id", "source_version", "method", "artifact_sha256", "reference"
        }:
            raise GatewayError("provenance must declare source, method, artifact and reference")
        for key in ("source_id", "source_version", "method"):
            if not isinstance(provenance[key], str) or not IDENTIFIER.fullmatch(provenance[key]):
                raise GatewayError(f"provenance {key} is invalid")
        artifact = provenance["artifact_sha256"]
        if not isinstance(artifact, str) or not SHA256.fullmatch(artifact):
            raise GatewayError("provenance artifact_sha256 must be a lowercase SHA-256 digest")
        reference = provenance["reference"]
        if not isinstance(reference, str) or not 1 <= len(reference) <= 256:
            raise GatewayError("provenance reference is required and bounded")
        if data["source_class"] == "synthetic":
            if provenance["method"] != "simulation" or not reference.startswith("fixture:"):
                raise GatewayError("synthetic sources require simulation method and a fixture reference")
        if data["source_class"] == "non_human_bench":
            if provenance["method"] != "bench_capture" or not reference.startswith("bench:"):
                raise GatewayError("non-human bench sources require bench_capture method and a bench reference")

        channels = data["channels"]
        if not isinstance(channels, list) or not 1 <= len(channels) <= MAX_CHANNELS:
            raise GatewayError("channels must contain between 1 and 16 entries")
        normalized_channels: list[dict[str, Any]] = []
        sample_total = 0
        channel_ids: set[str] = set()
        for channel in channels:
            if not isinstance(channel, Mapping) or set(channel) != {"channel_id", "unit", "samples"}:
                raise GatewayError("each channel must contain channel_id, unit and samples")
            channel_id, unit, samples = channel["channel_id"], channel["unit"], channel["samples"]
            if not isinstance(channel_id, str) or not IDENTIFIER.fullmatch(channel_id) or channel_id in channel_ids:
                raise GatewayError("channel identifiers must be unique bounded identifiers")
            if not isinstance(unit, str) or unit not in UNITS_BY_MODALITY[modality]:
                raise GatewayError("channel unit is not allowed for this modality")
            if not isinstance(samples, list) or not samples:
                raise GatewayError("each channel requires at least one sample")
            channel_ids.add(channel_id)
            normalized_samples = []
            previous_sequence = 0
            previous_timestamp = -1
            for sample in samples:
                if not isinstance(sample, Mapping) or set(sample) != {"sequence", "timestamp_ms", "value"}:
                    raise GatewayError("sample must contain sequence, timestamp_ms and value")
                sample_sequence, timestamp, value = sample["sequence"], sample["timestamp_ms"], sample["value"]
                if (type(sample_sequence) is not int or not 1 <= sample_sequence <= MAX_SQLITE_INTEGER
                        or sample_sequence <= previous_sequence
                        or type(timestamp) is not int or not 0 <= timestamp <= MAX_SQLITE_INTEGER
                        or timestamp < previous_timestamp or timestamp > captured):
                    raise GatewayError("sample sequence and timestamp must be strictly ordered and bounded")
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise GatewayError("sample values must be finite numeric values")
                if abs(value) > 1e15:
                    raise GatewayError("sample value exceeds the numeric safety bound")
                previous_sequence, previous_timestamp = sample_sequence, timestamp
                normalized_samples.append({
                    "sequence": sample_sequence,
                    "timestamp_ms": timestamp,
                    "value": value,
                })
                sample_total += 1
                if sample_total > MAX_SAMPLES_PER_WINDOW:
                    raise GatewayError("sensor window exceeds the 512-sample bound")
            normalized_channels.append({
                "channel_id": channel_id,
                "unit": unit,
                "samples": normalized_samples,
            })

        result = cls(
            event_id=event_id, device_id=device_id, boot_id=boot_id,
            sequence=sequence, captured_at_ms=captured,
            profile=dict(profile), driver=dict(driver),
            configuration_id=data["configuration_id"], calibration_id=calibration_id,
            modality=modality, source_class=source_class, human_data=False,
            quality=dict(quality), provenance=dict(provenance),
            channels=normalized_channels,
        )
        canonical = json.dumps(result.as_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(canonical.encode("utf-8")) > MAX_WINDOW_BYTES:
            raise GatewayError("canonical sensor window exceeds the 64 KiB bound")
        return result
