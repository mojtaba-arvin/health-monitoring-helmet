from __future__ import annotations

import hashlib
import math
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def valid_timestamp(value: object, *, upper_bound: float | None = None) -> bool:
    if type(value) not in (int, float):
        return False
    numeric = float(value)
    if not math.isfinite(numeric) or numeric < 0:
        return False
    return upper_bound is None or numeric <= upper_bound


def valid_manifest_timestamps(manifest: object, *, now: float) -> bool:
    if not isinstance(manifest, dict):
        return False
    created_at = manifest.get("created_at")
    snapshot_created_at = manifest.get("snapshot_created_at")
    if not valid_timestamp(created_at, upper_bound=now + 300):
        return False
    return valid_timestamp(snapshot_created_at, upper_bound=float(created_at))
