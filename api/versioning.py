"""Canonical /api/v1 routing and time-bounded /v1 compatibility aliases."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable

from .contracts import ROUTES, RouteContract

API_VERSION = "1"
API_PREFIX = "/api/v1"
LEGACY_PREFIX = "/v1"
DEPRECATION_EPOCH = 1797897600  # 2026-12-22T00:00:00Z
SUNSET_DATE = "2027-06-22"
SUNSET_HTTP_DATE = "Tue, 22 Jun 2027 00:00:00 GMT"


@dataclass(frozen=True)
class ResolvedRoute:
    contract: RouteContract
    internal_path: str
    response_headers: tuple[tuple[str, str], ...]
    legacy_path: bool


def _matches(template: str, path: str) -> bool:
    pattern = re.sub(r"\\\{[^/]+\\\}", r"[^/]+", re.escape(template))
    return re.fullmatch(pattern, path) is not None


def resolve_public_route(service: str, method: str, path: str) -> ResolvedRoute | None:
    """Resolve canonical and legacy paths to the existing internal /v1 handler path."""
    if path == API_PREFIX or path.startswith(API_PREFIX + "/"):
        internal_path = LEGACY_PREFIX + path[len(API_PREFIX):]
        legacy_path = False
    elif path == LEGACY_PREFIX or path.startswith(LEGACY_PREFIX + "/"):
        internal_path = path
        legacy_path = True
    else:
        return None

    method = method.upper()
    for route in ROUTES:
        if route.service != service or not _matches(route.path, internal_path):
            continue
        if method not in {route.method, "OPTIONS"}:
            continue
        deprecated = legacy_path or route.deprecated
        canonical_path = route.canonical_path
        headers: list[tuple[str, str]] = [("X-API-Version", API_VERSION)]
        if deprecated:
            headers.extend([
                ("Deprecation", f"@{DEPRECATION_EPOCH}"),
                ("Sunset", SUNSET_HTTP_DATE),
                ("Link", f'<{canonical_path}>; rel="successor-version"'),
                ("X-API-Migration", f"{route.replacement_method + ' ' if route.replacement_method else ''}{canonical_path}"),
            ])
        return ResolvedRoute(route, internal_path, tuple(headers), legacy_path)
    return None


def with_response_headers(
    start_response: Callable[..., object], extra_headers: Iterable[tuple[str, str]]
) -> Callable[..., object]:
    """Wrap WSGI start_response and add API-version/deprecation metadata once."""
    additions = tuple(extra_headers)

    def wrapped(status: str, headers: list[tuple[str, str]], exc_info: object = None) -> object:
        existing = {name.lower() for name, _ in headers}
        merged = list(headers)
        merged.extend((name, value) for name, value in additions if name.lower() not in existing)
        if exc_info is None:
            return start_response(status, merged)
        return start_response(status, merged, exc_info)

    return wrapped
