#!/usr/bin/env python3
"""Generate deterministic OpenAPI 3.1 documents from api.contracts.ROUTES."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.contracts import ROUTES, SCHEMAS, RouteContract, routes_for_service  # noqa: E402
from api.versioning import SUNSET_DATE  # noqa: E402


def _path_parameters(path: str) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "in": "path",
            "required": True,
            "schema": {"type": "string"},
            "description": f"Opaque {name.replace('_', ' ')} identifier.",
        }
        for name in re.findall(r"\{([^}]+)\}", path)
    ]


def _traceparent_parameter() -> dict[str, Any]:
    """Describe the optional W3C trace context request header."""
    return {
        "name": "traceparent",
        "in": "header",
        "required": False,
        "description": "Optional W3C Trace Context 1.1 parent. Invalid or absent values do not block ingestion.",
        "schema": {
            "type": "string",
            "pattern": "^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$",
            "maxLength": 55,
        },
    }


def _idempotency_parameter(route: RouteContract) -> dict[str, Any]:
    """Describe the required idempotency key for non-repeatable operations."""
    return {
        "name": "Idempotency-Key",
        "in": "header",
        "required": True,
        "schema": {
            "type": "string",
            "minLength": route.idempotency_key_min_length,
            "maxLength": 128,
        },
        "description": "Stable client-generated key for safe retries of this non-repeatable operation.",
    }


def _operation(route: RouteContract) -> dict[str, Any]:
    parameters = _path_parameters(route.canonical_path)
    if route.pagination:
        parameters.extend([
            {
                "name": "cursor",
                "in": "query",
                "required": False,
                "schema": {"type": "string"},
                "description": "Opaque continuation cursor returned by the previous page.",
            },
            {
                "name": "limit",
                "in": "query",
                "required": False,
                "schema": {"type": "integer", "minimum": 1, "maximum": 200, "default": 100},
            },
        ])
    if route.operation_id in {"ingestGatewayEvent", "ingestSensorWindow", "ingestCentralEvent"}:
        parameters.append(_traceparent_parameter())
    if route.idempotency_required:
        parameters.append(_idempotency_parameter(route))

    operation: dict[str, Any] = {
        "operationId": route.operation_id,
        "summary": route.summary,
        "tags": list(route.tags),
        "parameters": parameters,
        "responses": {},
        "x-legacy-path": route.path,
        "x-legacy-sunset": SUNSET_DATE,
        "x-rate-limit-scope": route.rate_limit_scope,
        "x-idempotency-required": route.idempotency_required,
    }
    if route.deprecated:
        operation["deprecated"] = True
        operation["x-replacement-method"] = route.replacement_method
    if route.auth == "bearer":
        operation["security"] = [{"BearerAuth": []}]
    elif route.auth == "mtls":
        operation["security"] = [{"MutualTLS": []}]
    else:
        operation["security"] = []

    if route.request_schema:
        operation["requestBody"] = {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {"$ref": f"#/components/schemas/{route.request_schema}"}
                }
            },
        }

    if route.response_schema == "EventStream":
        success_content = {
            "text/event-stream": {"schema": {"type": "string"}}
        }
    else:
        success_content = {
            "application/json": {
                "schema": {"$ref": f"#/components/schemas/{route.response_schema}"}
            }
        }
    success_codes = ["200", "201"] if route.method == "POST" else ["200"]
    for code in success_codes:
        operation["responses"][code] = {
            "description": "Successful operation.",
            "content": success_content,
        }
    for code, description in (
        ("400", "Invalid request or cursor."),
        ("401", "Authentication is required or invalid."),
        ("403", "The authenticated principal is outside the resource scope."),
        ("404", "The resource or route does not exist."),
        ("409", "The operation conflicts with current state or an idempotency key was reused."),
        ("410", "The supplied continuation cursor has expired."),
        ("413", "The request body exceeds the configured limit."),
        ("429", "The principal or device exceeded its rate limit."),
        ("503", "The service is temporarily unavailable."),
    ):
        operation["responses"][code] = {
            "description": description,
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
        }
    return operation


def build_spec(service: str) -> dict[str, Any]:
    if service not in {"gateway", "central"}:
        raise ValueError(f"unknown API service: {service}")
    paths: dict[str, dict[str, Any]] = {}
    for route in routes_for_service(service):
        item = paths.setdefault(route.canonical_path, {})
        method = route.method.lower()
        if method in item:
            raise ValueError(f"duplicate route contract: {service} {route.method} {route.path}")
        item[method] = _operation(route)
    schemas = deepcopy(SCHEMAS)
    if service == "central":
        schemas["EventIngest"]["properties"]["trace_contexts"] = {
            "type": "array",
            "maxItems": 100,
            "items": {"$ref": "#/components/schemas/TraceContextReference"},
            "description": "Internal per-event correlation metadata; never part of the firmware telemetry payload.",
        }
        schemas["ReplayPage"]["properties"]["trace_contexts"] = {
            "type": "object",
            "description": "Internal event_id-to-trace_id correlation metadata; excluded from each event payload.",
            "additionalProperties": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
        }
        schemas["EventStream"]["description"] = (
            "Server-sent event stream; media type text/event-stream. "
            "Each data envelope carries trace_id only in its metadata object, "
            "never in the versioned telemetry event object."
        )
        schemas["TraceContextReference"] = {
            "type": "object",
            "additionalProperties": False,
            "required": ["event_id", "trace_id"],
            "properties": {
                "event_id": {"type": "string", "maxLength": 128},
                "trace_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            },
        }

    return {
        "openapi": "3.1.0",
        "jsonSchemaDialect": "https://json-schema.org/draft/2020-12/schema",
        "info": {
            "title": f"Amin-Negar (سامانه ایمن‌نگر) {service.title()} API",
            "version": "1.0.0",
            "description": (
                "Canonical public API. The former /v1 paths remain compatible until "
                f"{SUNSET_DATE} and return deprecation and migration headers."
            ),
        },
        "servers": [{"url": "/"}],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer"},
                "MutualTLS": {"type": "mutualTLS"},
            },
            "schemas": schemas,
        },
    }


def render_spec(service: str) -> str:
    return json.dumps(build_spec(service), indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if checked-in specs are stale")
    args = parser.parse_args()
    outputs = {
        ROOT / "schemas" / "api" / "gateway-openapi-3.1.json": render_spec("gateway"),
        ROOT / "schemas" / "api" / "central-openapi-3.1.json": render_spec("central"),
    }
    stale = []
    for path, content in outputs.items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if stale:
        print("OpenAPI artifacts are stale: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
