"""Python batch bridge to the exact Rust helmet-core validation contract."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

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


# Protocol functions use the same Rust codec binary as the firmware crate.
from .protocol import DecodedFrame, decode_frame, encode_frame

__all__ = [
    "DecodedFrame",
    "Observation",
    "decode_frame",
    "encode_frame",
    "validate_batch",
    "validate_trace_batch",
]
