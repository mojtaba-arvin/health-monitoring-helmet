#!/usr/bin/env python3
"""Reject oversized committed blobs except exact, expiring legacy blob pins."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Final

ROOT = Path(__file__).resolve().parents[1]
MAX_BLOB_BYTES: Final = 200 * 1024
BASELINE_PATH: Final = ".orchestrator/size-guard-baseline.json"
FORBIDDEN_SUFFIXES: Final = {
    ".parquet",
    ".csv",
    ".npz",
    ".npy",
    ".pcap",
    ".log",
    ".wav",
    ".flac",
    ".mp4",
    ".bin",
}
_BLOB_SHA_RE: Final = re.compile(r"^[0-9a-f]{40}$")
_BASELINE_KEYS: Final = {
    "schema_version",
    "max_blob_bytes",
    "tracking_issue",
    "expires_on",
    "exceptions",
}
_EXCEPTION_KEYS: Final = {"path", "blob_sha", "size_bytes", "reason"}


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _load_legacy_baseline(
    repo_root: Path,
    *,
    today: date | None = None,
) -> tuple[dict[str, tuple[str, int]], int | None, date | None]:
    """Load exact blob exceptions; malformed, broad, stale, or expired data fails closed."""
    baseline_path = repo_root / BASELINE_PATH
    if not baseline_path.exists():
        return {}, None, None
    try:
        payload = json.loads(
            baseline_path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"cannot read {BASELINE_PATH}: {exc}") from exc

    if not isinstance(payload, dict) or set(payload) != _BASELINE_KEYS:
        raise ValueError("baseline fields do not match schema version 1")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise ValueError("baseline schema_version must be integer 1")
    if type(payload["max_blob_bytes"]) is not int or payload["max_blob_bytes"] != MAX_BLOB_BYTES:
        raise ValueError("baseline may not change the 200 KiB blob limit")
    tracking_issue = payload["tracking_issue"]
    if type(tracking_issue) is not int or tracking_issue <= 0:
        raise ValueError("tracking_issue must be a positive Issue number")
    raw_expiry = payload["expires_on"]
    if not isinstance(raw_expiry, str) or not re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", raw_expiry):
        raise ValueError("expires_on must use YYYY-MM-DD format")
    try:
        expires_on = date.fromisoformat(raw_expiry)
    except ValueError as exc:
        raise ValueError("expires_on must be a valid ISO calendar date") from exc
    if expires_on <= (today or date.today()):
        raise ValueError("legacy size baseline has expired")
    raw_exceptions = payload["exceptions"]
    if not isinstance(raw_exceptions, list) or not raw_exceptions:
        raise ValueError("baseline exceptions must be a non-empty list")

    exceptions: dict[str, tuple[str, int]] = {}
    for item in raw_exceptions:
        if not isinstance(item, dict) or set(item) != _EXCEPTION_KEYS:
            raise ValueError(
                "each exception must contain exactly path, blob_sha, size_bytes, reason"
            )
        path = item["path"]
        blob_sha = item["blob_sha"]
        size_bytes = item["size_bytes"]
        reason = item["reason"]
        if not isinstance(path, str) or not path:
            raise ValueError("exception path must be a non-empty relative path")
        parsed_path = PurePosixPath(path)
        if (
            parsed_path.is_absolute()
            or parsed_path.as_posix() != path
            or ".." in parsed_path.parts
            or "\\" in path
        ):
            raise ValueError(f"exception path is not a normalized repository path: {path!r}")
        if path == BASELINE_PATH:
            raise ValueError("the baseline manifest cannot exempt itself")
        if not isinstance(blob_sha, str) or not _BLOB_SHA_RE.fullmatch(blob_sha):
            raise ValueError(f"exception for {path!r} must pin a full lowercase blob SHA")
        if type(size_bytes) is not int or size_bytes <= MAX_BLOB_BYTES:
            raise ValueError(f"exception for {path!r} must pin an oversized byte count")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"exception for {path!r} requires a reason")
        if path in exceptions:
            raise ValueError(f"duplicate legacy exception path: {path}")
        exceptions[path] = (blob_sha, size_bytes)
    return exceptions, tracking_issue, expires_on


def check_repository(repo_root: Path, *, today: date | None = None) -> int:
    listing = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-s", "-z"],
        check=True,
        capture_output=True,
    ).stdout
    try:
        exceptions, tracking_issue, expires_on = _load_legacy_baseline(
            repo_root, today=today
        )
    except ValueError as exc:
        print(f"size-guard baseline error: {exc}", file=sys.stderr)
        return 1

    violations: list[str] = []
    used_exceptions: set[str] = set()
    entries = [entry for entry in listing.split(b"\0") if entry]
    for entry in entries:
        metadata, raw_path = entry.split(b"\t", maxsplit=1)
        mode, blob_sha_bytes, stage = metadata.split()
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if stage != b"0":
            violations.append(f"{path}: unresolved index stage")
            continue
        if any(path.lower().endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            violations.append(f"{path}: raw data/recording extension is forbidden")
            continue
        if mode in {b"120000", b"160000"}:
            continue
        blob_sha = blob_sha_bytes.decode("ascii")
        size = int(
            subprocess.run(
                ["git", "-C", str(repo_root), "cat-file", "-s", blob_sha],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        if size <= MAX_BLOB_BYTES:
            continue
        expected = exceptions.get(path)
        if expected == (blob_sha, size):
            used_exceptions.add(path)
            print(
                f"size-guard: exact legacy blob pinned for {path} "
                f"(Issue #{tracking_issue}, expires {expires_on})",
                file=sys.stderr,
            )
            continue
        if expected is not None:
            violations.append(
                f"{path}: legacy exception SHA/size changed; optimize the asset and "
                "remove its baseline entry"
            )
        else:
            violations.append(
                f"{path}: committed blob is {size} bytes; limit is {MAX_BLOB_BYTES}"
            )

    stale = set(exceptions) - used_exceptions
    for path in sorted(stale):
        violations.append(
            f"{path}: stale legacy size exception; optimize/remove the asset and "
            "delete its baseline entry"
        )
    if violations:
        print("\n".join(violations), file=sys.stderr)
        return 1
    print(
        f"size-guard: {len(entries)} index entries checked; "
        f"{len(used_exceptions)} exact legacy blob exception(s) used"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Git repository to inspect (defaults to this project's repository)",
    )
    args = parser.parse_args()
    return check_repository(args.root.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
