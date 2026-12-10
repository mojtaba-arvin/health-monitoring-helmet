"""Python batch bridge to the exact Rust helmet-core validation contract."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Optional

_STATUS_CODES = {
    "valid": 0,
    "fault": 1,
    "missing": 2,
    "stale": 3,
    "saturated": 4,
    "invalid": 5,
    "transport_fault": 6,
    "device_fault": 7,
    "fifo_overrun": 8,
}
_STATUS_NAMES = {
    1: "Fault",
    2: "Missing",
    3: "Stale",
    4: "Saturated",
    5: "Invalid",
    6: "TransportFault",
    7: "DeviceFault",
    8: "FifoOverrun",
}


@dataclass(frozen=True)
class Observation:
    """One sample-ordering and validity case passed to the Rust core."""

    previous: Optional[tuple[int, int]]
    current: tuple[int, int]
    status: str = "valid"


def _binary_path() -> Path:
    configured = os.environ.get("HELMET_CORE_VALIDATOR")
    if configured:
        path = Path(configured)
        if path.is_file():
            return path
        raise FileNotFoundError(f"HELMET_CORE_VALIDATOR does not exist: {path}")

    root = Path(__file__).resolve().parents[4]
    names = ["helmet-py.exe", "helmet-py"] if os.name == "nt" else ["helmet-py"]
    candidates = [
        root / "target" / profile / name
        for profile in ("debug", "release")
        for name in names
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Rust validator binary not found; run 'cargo build -p helmet-py --locked' first"
    )


def _encode(observation: Observation) -> str:
    try:
        status_code = _STATUS_CODES[observation.status]
    except KeyError as exc:
        raise ValueError(f"unknown input status: {observation.status}") from exc

    if len(observation.current) != 2:
        raise ValueError("current must contain timestamp and sequence")
    current_timestamp, current_sequence = observation.current
    previous = observation.previous
    if previous is None:
        has_previous, previous_timestamp, previous_sequence = 0, 0, 0
    else:
        if len(previous) != 2:
            raise ValueError("previous must contain timestamp and sequence")
        has_previous = 1
        previous_timestamp, previous_sequence = previous

    values = (
        current_timestamp,
        current_sequence,
        previous_timestamp,
        previous_sequence,
    )
    if any(type(value) is not int or value < 0 or value > 0xFFFFFFFFFFFFFFFF for value in values):
        raise ValueError("timestamps and sequence numbers must be unsigned 64-bit integers")

    return (
        f"v1 {has_previous} {previous_timestamp} {previous_sequence} "
        f"{current_timestamp} {current_sequence} {status_code}"
    )


def _decode(code: int) -> Optional[str]:
    if code == 0:
        return None
    if code == 20:
        return "NonMonotonicTimestamp"
    if code == 21:
        return "NonIncreasingSequence"
    if 101 <= code <= 108:
        return f"InputFault:{_STATUS_NAMES[code - 100]}"
    raise RuntimeError(f"Rust validator returned an unknown protocol code: {code}")


def validate_batch(observations: Iterable[Observation]) -> list[Optional[str]]:
    """Validate many observations with one Rust process invocation.

    Returns None for success, or a stable error identifier matching the Rust
    core's ProcessingError variants.
    """
    cases = list(observations)
    if not cases:
        return []

    payload = "\n".join(_encode(case) for case in cases) + "\n"
    result = subprocess.run(
        [str(_binary_path())],
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Rust validator failed ({result.returncode}): {result.stderr.strip()}")

    lines = result.stdout.splitlines()
    if len(lines) != len(cases):
        raise RuntimeError(
            f"Rust validator returned {len(lines)} results for {len(cases)} observations"
        )
    try:
        return [_decode(int(line)) for line in lines]
    except ValueError as exc:
        raise RuntimeError("Rust validator returned a malformed result") from exc


def validate_trace_batch(observations: Iterable[Observation]) -> list[Optional[str]]:
    """Validate trace ordering before status handling through the same Rust core.

    Unlike the legacy v1 bridge command, this trace mode checks timestamp and
    sequence monotonicity even when a row carries an explicit fault status.
    """
    cases = list(observations)
    if not cases:
        return []
    payload = "\n".join(_encode(case).replace("v1 ", "t1 ", 1) for case in cases) + "\n"
    result = subprocess.run(
        [str(_binary_path())],
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Rust trace validator failed ({result.returncode}): {result.stderr.strip()}")
    lines = result.stdout.splitlines()
    if len(lines) != len(cases):
        raise RuntimeError(
            f"Rust trace validator returned {len(lines)} results for {len(cases)} observations"
        )
    try:
        return [_decode(int(line)) for line in lines]
    except ValueError as exc:
        raise RuntimeError("Rust trace validator returned a malformed result") from exc


def _encode_hal_record(record: Mapping[str, object]) -> str:
    modality = record.get("modality")
    read_kind = record.get("read_kind")
    status = record.get("status")
    if not isinstance(modality, str) or modality not in {"ppg", "imu"}:
        raise ValueError(f"unsupported HAL modality: {modality}")
    if not isinstance(read_kind, str) or read_kind not in {"sample", "unavailable"}:
        raise ValueError(f"unsupported HAL read kind: {read_kind}")
    if not isinstance(status, str) or status not in _STATUS_CODES:
        raise ValueError(f"unknown HAL input status: {status}")
    status_code = _STATUS_CODES[status]

    def unsigned(field: str, maximum: int) -> int:
        value = record.get(field)
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError(f"{field} must be an unsigned integer <= {maximum}")
        return value

    timestamp = unsigned("timestamp_us", 0xFFFFFFFFFFFFFFFF)
    sequence = unsigned("sequence", 0xFFFFFFFFFFFFFFFF)
    configuration_id = unsigned("configuration_id", 0xFFFFFFFF)
    raw_fields = (
        ("channel_id", "led_slot_id", "raw_count")
        if modality == "ppg"
        else ("acceleration_counts", "angular_rate_counts")
    )
    raw_values = [record.get(field) for field in raw_fields]
    if read_kind == "unavailable":
        if status == "valid":
            raise ValueError("unavailable HAL reads require a non-valid status")
        if modality == "ppg":
            if any(value is not None for value in raw_values):
                raise ValueError("unavailable PPG reads require null raw fields")
        elif any(
            not isinstance(value, (list, tuple))
            or len(value) != 3
            or any(axis is not None for axis in value)
            for value in raw_values
        ):
            raise ValueError("unavailable IMU vectors require three null elements")
        return (
            f"r1 {modality} unavailable {timestamp} {sequence} "
            f"{status_code} {configuration_id}"
        )

    if any(value is None for value in raw_values):
        raise ValueError("HAL sample reads require all raw fields")
    if modality == "ppg":
        channel_id = unsigned("channel_id", 0xFF)
        led_slot_id = unsigned("led_slot_id", 0xFF)
        raw_count = unsigned("raw_count", 0xFFFFFFFF)
        return (
            f"r1 ppg sample {timestamp} {sequence} {status_code} "
            f"{configuration_id} {channel_id} {led_slot_id} {raw_count}"
        )

    vectors: list[list[int]] = []
    for field in raw_fields:
        value = record.get(field)
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise ValueError(f"{field} must contain exactly three i16 counts")
        vector = []
        for axis in value:
            if type(axis) is not int or not -0x8000 <= axis <= 0x7FFF:
                raise ValueError(f"{field} values must be signed 16-bit integers")
            vector.append(axis)
        vectors.append(vector)
    values = vectors[0] + vectors[1]
    return (
        f"r1 imu sample {timestamp} {sequence} {status_code} "
        f"{configuration_id} " + " ".join(str(value) for value in values)
    )


def replay_hal_batch(records: Iterable[Mapping[str, object]]) -> list[str]:
    """Materialize trace rows through the actual Rust helmet-hal sample types."""
    cases = list(records)
    if not cases:
        return []
    encoded = [_encode_hal_record(record) for record in cases]
    payload = "\n".join(encoded) + "\n"
    result = subprocess.run(
        [str(_binary_path())],
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Rust HAL replay failed ({result.returncode}): {result.stderr.strip()}")
    lines = result.stdout.splitlines()
    expected = ["ok " + line[3:] for line in encoded]
    if lines != expected:
        raise RuntimeError("Rust helmet-hal replay rejected or changed a trace record")
    return lines


# Protocol functions use the same Rust codec binary as the firmware crate.
from .protocol import DecodedFrame, decode_frame, encode_frame

__all__ = [
    "DecodedFrame",
    "Observation",
    "decode_frame",
    "encode_frame",
    "validate_batch",
    "validate_trace_batch",
    "replay_hal_batch",
]
