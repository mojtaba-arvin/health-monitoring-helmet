"""Opaque, scope-bound cursors for stable keyset pagination."""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any


class CursorError(ValueError):
    """The supplied cursor is malformed or belongs to another resource scope."""


class CursorExpiredError(CursorError):
    """The cursor snapshot is no longer available."""


def encode_cursor(scope: str, *, after: int | str, snapshot: int) -> str:
    if not isinstance(scope, str) or not scope or len(scope) > 512:
        raise CursorError("cursor scope must be a non-empty bounded string")
    if (
        type(snapshot) is not int
        or snapshot < 0
        or (type(after) is int and (after < 0 or after > snapshot))
        or (isinstance(after, str) and len(after) > 512)
        or (type(after) is not int and not isinstance(after, str))
    ):
        raise CursorError("cursor positions must be bounded and non-negative")
    payload = {"v": 1, "scope": scope, "after": after, "snapshot": snapshot}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(
    value: str | None,
    scope: str,
    *,
    current_snapshot: int,
    default_after: int | str = 0,
) -> tuple[int | str, int]:
    if type(current_snapshot) is not int or current_snapshot < 0:
        raise CursorError("current snapshot must be a non-negative integer")
    if value is None or value == "":
        return default_after, current_snapshot
    if not isinstance(value, str) or len(value) > 2048:
        raise CursorError("cursor is malformed or too large")
    padding = "=" * (-len(value) % 4)
    try:
        raw = base64.b64decode(value + padding, altchars=b"-_", validate=True)
        payload: Any = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise CursorError("cursor is malformed") from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"v", "scope", "after", "snapshot"}
        or type(payload.get("v")) is not int or payload.get("v") != 1
        or payload.get("scope") != scope
        or (type(payload.get("after")) is not int and not isinstance(payload.get("after"), str))
        or (isinstance(payload.get("after"), str) and len(payload["after"]) > 512)
        or (type(payload.get("after")) is int and payload["after"] < 0)
        or type(payload.get("snapshot")) is not int
        or payload["snapshot"] < 0
        or (type(payload.get("after")) is int and payload["after"] > payload["snapshot"])
    ):
        raise CursorError("cursor does not match this resource scope")
    if payload["snapshot"] > current_snapshot:
        raise CursorExpiredError("cursor snapshot is no longer available")
    return payload["after"], payload["snapshot"]
