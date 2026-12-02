"""Python batch API for the shared Rust protocol codec."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Final

from . import _binary_path

MAX_FRAME_LEN: Final = 512
MAX_PAYLOAD_LEN: Final = 456


@dataclass(frozen=True)
class DecodedFrame:
    """Authenticated protocol metadata and deterministic-CBOR payload."""

    device_id: int
    key_epoch: int
    sequence: int
    monotonic_timestamp_us: int
    message_type: int
    payload: bytes


def _run(line: str) -> str:
    result = subprocess.run(
        [str(_binary_path())],
        input=line + "\n",
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Rust protocol bridge failed ({result.returncode})")
    output = result.stdout.splitlines()
    if len(output) != 1 or not output[0].startswith("ok:"):
        raise ValueError("protocol frame rejected by the Rust codec")
    return output[0][3:]


def _check_uint(value: int, bits: int, name: str) -> None:
    if type(value) is not int or value < 0 or value >= 1 << bits:
        raise ValueError(f"{name} must be an unsigned {bits}-bit integer")


def encode_frame(
    key: bytes,
    device_id: int,
    key_epoch: int,
    sequence: int,
    monotonic_timestamp_us: int,
    payload: bytes,
) -> bytes:
    """Encode one authenticated frame using the shared Rust codec."""
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("key must be exactly 32 bytes")
    if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_PAYLOAD_LEN:
        raise ValueError("payload must contain 1..456 bytes")
    _check_uint(device_id, 64, "device_id")
    _check_uint(key_epoch, 32, "key_epoch")
    _check_uint(sequence, 64, "sequence")
    _check_uint(monotonic_timestamp_us, 64, "monotonic_timestamp_us")
    if device_id == 0 or key_epoch == 0 or sequence == 0:
        raise ValueError("device_id, key_epoch and sequence must be non-zero")
    line = (
        f"encode {key.hex()} {device_id} {key_epoch} {sequence} "
        f"{monotonic_timestamp_us} {payload.hex()}"
    )
    frame = bytes.fromhex(_run(line))
    if len(frame) > MAX_FRAME_LEN:
        raise RuntimeError("Rust codec returned an oversized frame")
    return frame


def decode_frame(key: bytes, frame: bytes) -> DecodedFrame:
    """Verify CRC and AEAD, then return one decoded frame from Rust."""
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("key must be exactly 32 bytes")
    if not isinstance(frame, bytes) or not 1 <= len(frame) <= MAX_FRAME_LEN:
        raise ValueError("frame must contain 1..512 bytes")
    values = _run(f"decode {key.hex()} {frame.hex()}").split(":")
    if len(values) != 6:
        raise RuntimeError("Rust codec returned a malformed decoded frame")
    try:
        device_id, key_epoch, sequence, timestamp, message_type = map(int, values[:5])
        payload = bytes.fromhex(values[5])
    except ValueError as exc:
        raise RuntimeError("Rust codec returned malformed frame metadata") from exc
    return DecodedFrame(
        device_id=device_id,
        key_epoch=key_epoch,
        sequence=sequence,
        monotonic_timestamp_us=timestamp,
        message_type=message_type,
        payload=payload,
    )
