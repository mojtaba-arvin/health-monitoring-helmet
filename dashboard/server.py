"""Serve the local dashboard, profile registry API, and gateway API on one origin."""
from __future__ import annotations

import hmac
import hashlib
import ipaddress
import json
import logging
import mimetypes
import os
import signal
import re
import sqlite3
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from typing import Any, Callable
from wsgiref.simple_server import make_server

from observability.logging import bind_log_context, log_event
from observability.tracing import extract_trace_context
from gateway.http import (
    _check_origin,
    _require_session_csrf,
    create_app as create_gateway_app,
)
from gateway.device_registry import (
    DeviceRegistry,
    DeviceRegistryConflictError,
    DeviceRegistryError,
    DeviceRegistryNotFoundError,
    DeviceRegistryStateError,
    DeviceRegistryValidationError,
)
from gateway.profile_registry import (
    ProfileConflictError,
    ProfileNotFoundError,
    ProfileRegistry,
    ProfileRegistryError,
    ProfileStateError,
    ProfileValidationError,
)
from gateway.identity import IdentityManager
from gateway.service import GatewayService, Principal
from gateway.store import GatewayError, SQLiteStore
from dashboard.location_view import load_demo_snapshot
from dashboard.profile_simulation import (
    build_catalog_profile,
    catalog_profile_options,
    catalog_transport_options,
    load_simulation_catalog,
    run_profile_simulation,
)

try:
    from dashboard.trace_import import TraceImportError, TraceImportManager
    from dashboard.data_import import DataImportError, DataImportManager
except ModuleNotFoundError:
    from trace_import import TraceImportError, TraceImportManager
    from data_import import DataImportError, DataImportManager

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8765
MAX_PROFILE_BODY_BYTES = 1_000_000
MAX_TRACE_IMPORT_BODY_BYTES = 12 * 1024 * 1024
MAX_DATA_IMPORT_BODY_BYTES = 12 * 1024 * 1024
MAX_NATIVE_RESOLVER_RESPONSE_BYTES = 64_000
NATIVE_RESOLVER_TIMEOUT_SECONDS = 5
NATIVE_RESOLVER_VERSION = "1.1.0"
PROFILE_ACTOR = "dashboard-operator"
SETUP_WIZARD_TEMPLATE = ROOT / "setup_wizard" / "index.html"
ASSETS = {
    "/": ROOT / "index.html",
    "/index.html": ROOT / "index.html",
    "/app.js": ROOT / "app.js",
    "/styles.css": ROOT / "styles.css",
    "/profile_builder.js": ROOT / "profile_builder.js",
    "/profile_builder.css": ROOT / "profile_builder.css",
    "/transport_setup.js": ROOT / "transport_setup" / "transport_setup.js",
    "/transport_setup.css": ROOT / "transport_setup" / "transport_setup.css",
    "/profile_simulation.js": ROOT / "profile_simulation.js",
    "/profile_simulation.css": ROOT / "profile_simulation.css",
    "/setup_wizard.js": ROOT / "setup_wizard" / "setup_wizard.js",
    "/setup_wizard.css": ROOT / "setup_wizard" / "setup_wizard.css",
    "/device_inventory.js": ROOT / "device_inventory.js",
    "/device_inventory_worker.js": ROOT / "device_inventory_worker.js",
    "/device_inventory.css": ROOT / "device_inventory.css",
    "/diagnostics.js": ROOT / "diagnostics.js",
    "/maintenance.js": ROOT / "maintenance.js",
    "/telemetry_view.js": ROOT / "telemetry_view.js",
    "/live_stream.js": ROOT / "live_stream.js",
    "/live_stream.css": ROOT / "live_stream.css",
    "/telemetry_view.css": ROOT / "telemetry_view.css",
    "/trace_inspector.js": ROOT / "trace_inspector.js",
    "/trace_import.js": ROOT / "trace_import.js",
    "/trace_import.css": ROOT / "trace_import.css",
    "/data_import.js": ROOT / "data_import.js",
    "/data_import.css": ROOT / "data_import.css",
    "/accessibility.js": ROOT / "accessibility.js",
    "/accessibility.css": ROOT / "accessibility.css",
    "/i18n/en.json": ROOT / "i18n" / "en.json",
    "/i18n/fa.json": ROOT / "i18n" / "fa.json",
    "/location-view.js": ROOT / "location_view" / "location_view.js",
    "/location-view.css": ROOT / "location_view" / "location_view.css",
    "/location-view/demo_snapshot.json": ROOT / "location_view" / "fixtures" / "demo_snapshot.json",
    "/location-view/floorplans/floor-1.svg": ROOT / "location_view" / "floorplans" / "floor-1.svg",
    "/location-view/floorplans/floor-2.svg": ROOT / "location_view" / "floorplans" / "floor-2.svg",
    "/location-view/floorplans/floor-1.geojson": ROOT / "location_view" / "floorplans" / "floor-1.geojson",
    "/location-view/floorplans/floor-2.geojson": ROOT / "location_view" / "floorplans" / "floor-2.geojson",
    "/trace-fixtures/manifest.json": ROOT / "trace-fixtures" / "manifest.json",
    "/trace-fixtures/synthetic-demo.json": ROOT / "trace-fixtures" / "synthetic-demo.json",
    "/responder/": ROOT / "responder" / "index.html",
    "/responder/index.html": ROOT / "responder" / "index.html",
    "/responder/app.js": ROOT / "responder" / "app.js",
    "/responder/styles.css": ROOT / "responder" / "styles.css",
    "/responder/manifest.webmanifest": ROOT / "responder" / "manifest.webmanifest",
    "/responder/service-worker.js": ROOT / "responder" / "service-worker.js",
}
PROFILE_TEMPLATE = ROOT / "templates" / "profile_builder.html"
PROFILE_SIMULATION_TEMPLATE = ROOT / "templates" / "profile_simulation.html"
DEVICE_TEMPLATE = ROOT / "templates" / "device_inventory.html"
DIAGNOSTICS_TEMPLATE = ROOT / "templates" / "device_diagnostics.html"
TELEMETRY_TEMPLATE = ROOT / "templates" / "telemetry_view.html"
TRACE_IMPORT_TEMPLATE = ROOT / "templates" / "trace_import.html"
DATA_IMPORT_TEMPLATE = ROOT / "templates" / "data_import.html"
LOCATION_VIEW_TEMPLATE = ROOT / "location_view" / "index.html"
LOCATION_VIEW_SNAPSHOT = ROOT / "location_view" / "fixtures" / "demo_snapshot.json"
HARDWARE_CATALOG = ROOT.parent / "docs" / "hardware" / "supported-matrix.yaml"
SECURITY_HEADERS = [
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    (
        "Content-Security-Policy",
        "default-src 'self'; connect-src 'self'; script-src 'self'; "
        "style-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'",
    ),
]


class ProfileApiError(ValueError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProfileApiError("400 Bad Request", f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ProfileApiError("400 Bad Request", f"non-finite JSON value is not permitted: {value}")


def _read_json_object(environ: dict[str, Any]) -> dict[str, Any]:
    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise ProfileApiError("415 Unsupported Media Type", "Content-Type must be application/json")
    raw_length = environ.get("CONTENT_LENGTH", "")
    try:
        length = int(raw_length or "0")
    except (TypeError, ValueError) as exc:
        raise ProfileApiError("400 Bad Request", "Content-Length is invalid") from exc
    if length <= 0:
        raise ProfileApiError("400 Bad Request", "a JSON request body is required")
    if length > MAX_PROFILE_BODY_BYTES:
        raise ProfileApiError("413 Payload Too Large", "profile request exceeds the 1 MB limit")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ProfileApiError("400 Bad Request", "request body ended before Content-Length")
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProfileApiError("400 Bad Request", "request body must be valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ProfileApiError("400 Bad Request", "request body must be a JSON object")
    return payload


def _json_response(
    start_response: Callable,
    status: str,
    payload: dict[str, Any],
    extra_headers: list[tuple[str, str]] | None = None,
) -> list[bytes]:
    body = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        *SECURITY_HEADERS,
        ("Vary", "Authorization"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    start_response(status, headers)
    return [body]


def _central_api_origin() -> str:
    raw = os.environ.get("CENTRAL_API_ORIGIN", "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("CENTRAL_API_ORIGIN must be a valid HTTPS origin") from exc
    if (not raw.isascii() or parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment):
        raise ValueError("CENTRAL_API_ORIGIN must be an exact HTTPS origin")
    host = parsed.hostname.lower()
    if ":" in host:
        host = "[" + host + "]"
    authority = host + ((":" + str(port)) if port and port != 443 else "")
    return "https://" + authority


def _revision_payload(record: Any) -> dict[str, Any]:
    return {
        "profile": record.profile,
        "revision": record.revision,
        "sha256": record.sha256,
        "schema_sha256": record.schema_sha256,
        "status": record.status,
        "created_at": record.created_at,
        "created_by": record.created_by,
    }


def _compatibility_preview(record: Any) -> dict[str, Any]:
    profile = record.profile
    capabilities = profile.get("capabilities", {})
    available = set(capabilities.get("available", []))
    required = list(capabilities.get("required", []))
    missing = [item for item in required if item not in available]
    unresolved = list(profile.get("unknowns", []))
    drivers = []
    for device in profile.get("devices", []):
        unresolved.extend(device.get("unknowns", []))
        drivers.append({
            "device_id": device.get("device_id"),
            "role": device.get("role"),
            "driver_id": device.get("driver", {}).get("id"),
            "driver_version": device.get("driver", {}).get("version"),
            "implementation": "UNVERIFIED",
        })
    return {
        "mode": "DECLARATIVE_ONLY",
        "native_resolver_invoked": False,
        "missing_declared_capabilities": missing,
        "drivers": drivers,
        "unresolved_fields": unresolved,
        "selection_eligible": record.status == "TARGET_BUILD_VERIFIED",
        "physical_support": "NOT_ESTABLISHED",
        "notice": (
            "This summary compares declarations only. It is not the native compatibility "
            "resolver, target-build evidence, simulator evidence, or physical HIL."
        ),
    }



def _native_resolver_unavailable(
    message: str = "native compatibility resolver is unavailable",
    *,
    invoked: bool = False,
) -> tuple[str, dict[str, Any]]:
    return "503 Service Unavailable", {
        "error": message,
        "code": "NATIVE_RESOLVER_UNAVAILABLE",
        "native_resolver_invoked": invoked,
    }


def _validate_native_resolver_response(
    response: Any,
    *,
    expected_profile_sha256: str,
) -> dict[str, Any]:
    if not isinstance(response, dict):
        raise ValueError("native resolver response must be an object")
    if response.get("schema_version") != 1:
        raise ValueError("native resolver response schema version mismatch")
    if response.get("resolver_version") != NATIVE_RESOLVER_VERSION:
        raise ValueError("native resolver response version mismatch")
    if response.get("profile_sha256") != expected_profile_sha256:
        raise ValueError("native resolver response profile digest mismatch")
    status = response.get("status")
    if not isinstance(status, str) or status not in {"compatible", "incompatible", "indeterminate"}:
        raise ValueError("native resolver response status is invalid")
    if type(response.get("startup_allowed")) is not bool:
        raise ValueError("native resolver response startup_allowed must be boolean")
    if response["startup_allowed"] != (response["status"] == "compatible"):
        raise ValueError("native resolver startup decision contradicts its status")
    if type(response.get("overflowed")) is not bool:
        raise ValueError("native resolver overflowed flag must be boolean")
    counts = response.get("counts")
    if not isinstance(counts, dict) or set(counts) != {"errors", "warnings", "indeterminate"}:
        raise ValueError("native resolver diagnostic counts are invalid")
    if any(type(value) is not int or value < 0 for value in counts.values()):
        raise ValueError("native resolver diagnostic counts must be non-negative integers")
    diagnostics = response.get("diagnostics")
    if not isinstance(diagnostics, list) or len(diagnostics) > 64:
        raise ValueError("native resolver diagnostics exceed the response limit")
    for item in diagnostics:
        if not isinstance(item, dict) or set(item) != {"code", "severity", "role", "resource", "message"}:
            raise ValueError("native resolver diagnostic shape is invalid")
        if not isinstance(item["code"], str) or not item["code"] or len(item["code"]) > 64:
            raise ValueError("native resolver diagnostic code is invalid")
        severity = item["severity"]
        if not isinstance(severity, str) or severity not in {"error", "warning", "indeterminate"}:
            raise ValueError("native resolver diagnostic severity is invalid")
        if not isinstance(item["message"], str) or not item["message"] or len(item["message"]) > 512:
            raise ValueError("native resolver diagnostic message is invalid")
        for field in ("role", "resource"):
            if item[field] is not None and (
                not isinstance(item[field], str) or len(item[field]) > 128
            ):
                raise ValueError(f"native resolver diagnostic {field} is invalid")
    catalog = response.get("driver_catalog")
    if not isinstance(catalog, dict) or set(catalog) != {"status", "entries", "resolution"}:
        raise ValueError("native driver catalog response is missing or malformed")
    if catalog["status"] not in {"empty", "available"}:
        raise ValueError("native driver catalog status is invalid")
    entries = catalog["entries"]
    if not isinstance(entries, list) or len(entries) > 512:
        raise ValueError("native driver catalog entries exceed the response limit")
    for entry in entries:
        required = {
            "driver_id", "version", "vendor", "model", "source_url", "source_revision",
            "supported_roles", "supported_interfaces", "license_spdx", "conformance",
            "profile_schema", "minimum_bus_frequency_hz", "known_limitations",
        }
        if not isinstance(entry, dict) or set(entry) != required:
            raise ValueError("native driver catalog entry shape is invalid")
        if any(not isinstance(entry[field], str) or not entry[field] or len(entry[field]) > 512
               for field in ("driver_id", "version", "vendor", "model", "source_url", "source_revision", "license_spdx", "conformance")):
            raise ValueError("native driver catalog entry contains invalid text")
        if (
            not isinstance(entry["supported_roles"], list)
            or not entry["supported_roles"]
            or len(entry["supported_roles"]) > 64
            or any(not isinstance(value, str) or not value or len(value) > 64 for value in entry["supported_roles"])
            or not isinstance(entry["supported_interfaces"], list)
            or not entry["supported_interfaces"]
            or any(not isinstance(value, str) or not value or len(value) > 32 for value in entry["supported_interfaces"])
        ):
            raise ValueError("native driver catalog roles or interfaces are invalid")
        if (
            not isinstance(entry["known_limitations"], list)
            or len(entry["known_limitations"]) > 64
            or any(not isinstance(value, str) or len(value) > 512 for value in entry["known_limitations"])
        ):
            raise ValueError("native driver catalog limitations are invalid")
        schema_range = entry["profile_schema"]
        if (
            not isinstance(schema_range, dict)
            or set(schema_range) != {"minimum", "maximum"}
            or type(schema_range["minimum"]) is not int
            or type(schema_range["maximum"]) is not int
            or schema_range["minimum"] < 1
            or schema_range["minimum"] > schema_range["maximum"]
        ):
            raise ValueError("native driver catalog profile schema range is invalid")
        minimum_frequency = entry["minimum_bus_frequency_hz"]
        if minimum_frequency is not None and (type(minimum_frequency) is not int or minimum_frequency <= 0):
            raise ValueError("native driver catalog minimum bus frequency is invalid")
    if (catalog["status"] == "empty") != (len(entries) == 0):
        raise ValueError("native driver catalog status contradicts its entries")
    resolution = catalog["resolution"]
    if resolution is not None:
        if not isinstance(resolution, dict) or resolution.get("status") not in {"resolved", "catalog_empty", "not_resolved"}:
            raise ValueError("native driver catalog resolution status is invalid")
        if resolution["status"] == "resolved" and any(
            not isinstance(resolution.get(field), str) or not resolution[field]
            for field in ("bus_id", "driver_id", "version", "source_revision", "source_url", "conformance", "license_spdx")
        ):
            raise ValueError("resolved driver catalog result is incomplete")
        if resolution["status"] == "resolved" and catalog["status"] != "available":
            raise ValueError("an empty catalog cannot resolve a driver")
        if resolution["status"] == "catalog_empty" and catalog["status"] != "empty":
            raise ValueError("catalog_empty resolution contradicts catalog entries")
        if resolution["status"] == "not_resolved" and catalog["status"] != "available":
            raise ValueError("not_resolved status requires a populated catalog")
    mock = response.get("mock_adapters")
    if mock is not None:
        if not isinstance(mock, dict) or mock.get("status") not in {"resolved", "not_resolved"}:
            raise ValueError("native mock adapter result status is invalid")
        if mock["status"] == "resolved":
            if set(mock) != {"status", "profile_id", "revision", "profile_sha256", "scenario", "bindings"}:
                raise ValueError("resolved mock adapter result shape is invalid")
            if not isinstance(mock["profile_id"], str) or not mock["profile_id"] or len(mock["profile_id"]) > 128:
                raise ValueError("resolved mock adapter profile identity is invalid")
            if type(mock["revision"]) is not int or mock["revision"] <= 0:
                raise ValueError("resolved mock adapter revision is invalid")
            if mock["profile_sha256"] != expected_profile_sha256:
                raise ValueError("resolved mock adapter digest mismatch")
            scenario = mock["scenario"]
            if not isinstance(scenario, dict) or set(scenario) != {
                "scenario_id", "seed", "frame_count", "timestamp_step_us",
            }:
                raise ValueError("resolved mock scenario shape is invalid")
            if (
                type(scenario["scenario_id"]) is not int
                or type(scenario["seed"]) is not int
                or type(scenario["frame_count"]) is not int
                or not 1 <= scenario["frame_count"] <= 256
                or type(scenario["timestamp_step_us"]) is not int
                or not 1 <= scenario["timestamp_step_us"] <= 4_294_967_295
            ):
                raise ValueError("resolved mock scenario bounds are invalid")
            bindings = mock["bindings"]
            if not isinstance(bindings, list) or not bindings or len(bindings) > 128:
                raise ValueError("resolved mock adapter bindings are invalid")
            for binding in bindings:
                if not isinstance(binding, dict) or set(binding) != {
                    "instance_id", "role", "adapter_id", "adapter_version", "driver",
                    "transport_kind", "scenario_id", "evidence_scope", "physical_hil_eligible",
                }:
                    raise ValueError("resolved mock adapter binding shape is invalid")
                for field in ("instance_id", "role", "adapter_id", "adapter_version", "evidence_scope"):
                    if not isinstance(binding[field], str) or not binding[field] or len(binding[field]) > 128:
                        raise ValueError(f"resolved mock adapter {field} is invalid")
                if type(binding["scenario_id"]) is not int or binding["scenario_id"] != scenario["scenario_id"]:
                    raise ValueError("mock adapter scenario binding does not match the profile scenario")
                if binding["physical_hil_eligible"] is not False:
                    raise ValueError("mock adapters must never satisfy physical HIL evidence")
                if binding["transport_kind"] is not None and not isinstance(binding["transport_kind"], str):
                    raise ValueError("mock adapter transport kind is invalid")
                driver = binding["driver"]
                if driver is not None and (
                    not isinstance(driver, dict)
                    or set(driver) != {"driver_id", "version", "bus_id"}
                    or any(not isinstance(driver[field], str) or not driver[field] for field in driver)
                ):
                    raise ValueError("mock adapter driver binding is invalid")
        else:
            if set(mock) != {"status", "code", "message"}:
                raise ValueError("unresolved mock adapter result shape is invalid")
            if not isinstance(mock["code"], str) or not mock["code"] or len(mock["code"]) > 128:
                raise ValueError("unresolved mock adapter error code is invalid")
            if not isinstance(mock["message"], str) or not mock["message"] or len(mock["message"]) > 512:
                raise ValueError("unresolved mock adapter error message is invalid")
    return response


def _run_native_resolver(
    executable: str | None,
    *,
    profile: dict[str, Any],
    profile_sha256: str,
    requirements: dict[str, Any],
    profile_revision: int = 1,
) -> tuple[str, dict[str, Any]]:
    if not executable:
        return _native_resolver_unavailable()
    binary = Path(executable)
    if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
        return _native_resolver_unavailable("configured native resolver executable is missing or not executable")
    request = {
        "schema_version": 1,
        "resolver_version": NATIVE_RESOLVER_VERSION,
        "profile_sha256": profile_sha256,
        "profile_revision": profile_revision,
        "profile": profile,
        "requirements": requirements,
    }
    try:
        payload = json.dumps(
            request, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        return "400 Bad Request", {"error": "native resolver request is not finite JSON"}
    if not payload or len(payload) > MAX_PROFILE_BODY_BYTES:
        return "413 Payload Too Large", {"error": "native resolver request exceeds the byte limit"}
    invoked = False
    try:
        process = subprocess.Popen(
            [str(binary), "resolve-json"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
            close_fds=True,
            cwd=str(ROOT.parent),
            env={
                "PATH": os.environ.get("PATH", ""),
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            },
            bufsize=0,
        )
        invoked = True
        output = bytearray()
        output_limit = threading.Event()
        io_failure = threading.Event()

        def write_request() -> None:
            try:
                stream = process.stdin
                if stream is None:
                    raise OSError("native resolver stdin is unavailable")
                remaining = memoryview(payload)
                while remaining:
                    written = stream.write(remaining)
                    if written is None or written <= 0:
                        raise OSError("native resolver request write was incomplete")
                    remaining = remaining[written:]
            except (BrokenPipeError, OSError):
                io_failure.set()
            finally:
                if process.stdin is not None:
                    try:
                        process.stdin.close()
                    except OSError:
                        io_failure.set()

        def read_response() -> None:
            try:
                stream = process.stdout
                if stream is None:
                    raise OSError("native resolver stdout is unavailable")
                while True:
                    chunk = stream.read(4096)
                    if not chunk:
                        break
                    if len(output) + len(chunk) > MAX_NATIVE_RESOLVER_RESPONSE_BYTES:
                        output_limit.set()
                        process.kill()
                        break
                    output.extend(chunk)
            except OSError:
                io_failure.set()

        writer = threading.Thread(target=write_request, daemon=True)
        reader = threading.Thread(target=read_response, daemon=True)
        writer.start()
        reader.start()
        try:
            return_code = process.wait(timeout=NATIVE_RESOLVER_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            writer.join(timeout=1)
            reader.join(timeout=1)
            raise TimeoutError("native resolver timed out")
        writer.join(timeout=1)
        reader.join(timeout=1)
        if writer.is_alive() or reader.is_alive():
            process.kill()
            return _native_resolver_unavailable("native resolver exceeded its I/O deadline", invoked=True)
        if output_limit.is_set():
            return _native_resolver_unavailable("native resolver exceeded its output limit", invoked=True)
        if io_failure.is_set() or return_code != 0:
            return _native_resolver_unavailable("native resolver failed to read or process the request", invoked=True)
        stdout = bytes(output)
    except (OSError, subprocess.TimeoutExpired, TimeoutError):
        return _native_resolver_unavailable(invoked=invoked)
    try:
        response = json.loads(
            stdout.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
        if isinstance(response, dict) and response.get("status") == "invalid_request":
            error = response.get("error")
            if not isinstance(error, dict) or not isinstance(error.get("code"), str):
                raise ValueError("native resolver error response is malformed")
            return "400 Bad Request", {
                "error": "native resolver rejected the request",
                "code": error["code"],
                "native_resolver_invoked": True,
            }
        result = _validate_native_resolver_response(
            response, expected_profile_sha256=profile_sha256,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ProfileApiError, TypeError, ValueError):
        return _native_resolver_unavailable("native resolver returned malformed or mismatched output", invoked=True)
    result["native_resolver_invoked"] = True
    result["physical_support"] = "NOT_ESTABLISHED"
    result["hardware_activation"] = "NOT_PERFORMED"
    return "200 OK", result


def _run_native_transport_selector(
    executable: str | None,
    *,
    profile: dict[str, Any],
    profile_sha256: str,
    profile_revision: int,
    mode: str,
    requested_transport: str | None,
) -> tuple[str, dict[str, Any]]:
    extensions = profile.get("extensions")
    extension = (
        extensions.get("org.health-monitoring-helmet.transport.v1")
        if isinstance(extensions, dict) else None
    )
    if not isinstance(extension, dict):
        return "422 Unprocessable Entity", {
            "error": "saved profile has no versioned transport compatibility extension",
            "code": "TRANSPORT_PROFILE_EXTENSION_MISSING",
            "native_selector_invoked": False,
        }
    if set(extension) != {"schema_version", "supported_transports", "policy"}:
        return "422 Unprocessable Entity", {
            "error": "transport profile extension has unknown or missing fields",
            "code": "TRANSPORT_PROFILE_EXTENSION_INVALID",
            "native_selector_invoked": False,
        }
    if type(extension.get("schema_version")) is not int or extension.get("schema_version") != 1:
        return "422 Unprocessable Entity", {
            "error": "transport profile extension schema version is unsupported",
            "code": "TRANSPORT_PROFILE_EXTENSION_VERSION_UNSUPPORTED",
            "native_selector_invoked": False,
        }
    supported = extension.get("supported_transports")
    allowed_transports = {"ble", "wifi", "lte", "lora"}
    if (
        not isinstance(supported, list)
        or any(not isinstance(item, str) or item not in allowed_transports for item in supported)
        or len(set(supported)) != len(supported)
    ):
        return "422 Unprocessable Entity", {
            "error": "supported_transports must be a unique list of known transport identifiers",
            "code": "TRANSPORT_PROFILE_EXTENSION_INVALID",
            "native_selector_invoked": False,
        }
    policy = extension.get("policy")
    if not isinstance(policy, dict):
        return "422 Unprocessable Entity", {
            "error": "transport profile policy is missing or invalid",
            "code": "TRANSPORT_PROFILE_POLICY_INVALID",
            "native_selector_invoked": False,
        }
    if not executable:
        return "503 Service Unavailable", {
            "error": "native transport selector is unavailable",
            "code": "NATIVE_SELECTOR_UNAVAILABLE",
            "native_selector_invoked": False,
        }
    binary = Path(executable)
    if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
        return "503 Service Unavailable", {
            "error": "configured native selector executable is missing or not executable",
            "code": "NATIVE_SELECTOR_UNAVAILABLE",
            "native_selector_invoked": False,
        }

    request = {
        "schema_version": 1,
        "scope": "simulation",
        "mode": mode,
        "requested_transport": requested_transport,
        "profile_compatibility": supported,
        "policy": policy,
    }
    try:
        payload = json.dumps(
            request, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        return "400 Bad Request", {
            "error": "native selector request is not finite JSON",
            "code": "INVALID_SELECTOR_REQUEST",
            "native_selector_invoked": False,
        }
    if not payload or len(payload) > 64 * 1024:
        return "413 Payload Too Large", {
            "error": "native selector request exceeds the byte limit",
            "code": "SELECTOR_REQUEST_TOO_LARGE",
            "native_selector_invoked": False,
        }
    try:
        process = subprocess.run(
            [str(binary), "select-transport-json"],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=NATIVE_RESOLVER_TIMEOUT_SECONDS,
            check=False,
            shell=False,
            close_fds=True,
            cwd=str(ROOT.parent),
            env={
                "PATH": os.environ.get("PATH", ""),
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            },
        )
    except (OSError, subprocess.TimeoutExpired):
        return "503 Service Unavailable", {
            "error": "native transport selector could not complete within its deadline",
            "code": "NATIVE_SELECTOR_UNAVAILABLE",
            "native_selector_invoked": True,
        }
    if process.returncode != 0 or len(process.stdout) > 32 * 1024:
        return "503 Service Unavailable", {
            "error": "native transport selector failed or exceeded its output limit",
            "code": "NATIVE_SELECTOR_UNAVAILABLE",
            "native_selector_invoked": True,
        }
    try:
        response = json.loads(
            process.stdout.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return "503 Service Unavailable", {
            "error": "native transport selector returned malformed JSON",
            "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
            "native_selector_invoked": True,
        }
    if not isinstance(response, dict) or response.get("schema_version") != 1:
        return "503 Service Unavailable", {
            "error": "native transport selector response schema is invalid",
            "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
            "native_selector_invoked": True,
        }
    if response.get("status") == "invalid_request":
        error = response.get("error")
        if not isinstance(error, dict) or not isinstance(error.get("code"), str):
            return "503 Service Unavailable", {
                "error": "native transport selector error response is malformed",
                "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
                "native_selector_invoked": True,
            }
        return "422 Unprocessable Entity", {
            "error": "native transport selector rejected the request",
            "code": error["code"],
            "native_selector_invoked": True,
        }
    if (
        response.get("selector_version") != "1.0.0"
        or response.get("status") not in {"selected", "store_and_forward"}
        or response.get("scope") != "SOFTWARE_SIMULATION_ONLY"
        or response.get("physical_support") != "NOT_ESTABLISHED"
        or response.get("hardware_activation") != "NOT_PERFORMED"
        or not isinstance(response.get("reason_code"), str)
        or not response.get("reason_code")
        or not isinstance(response.get("provider_statuses"), list)
        or len(response["provider_statuses"]) != 4
        or not isinstance(response.get("rejected_alternatives"), list)
        or len(response["rejected_alternatives"]) > 4
    ):
        return "503 Service Unavailable", {
            "error": "native transport selector response failed contract validation",
            "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
            "native_selector_invoked": True,
        }
    selected = response.get("selected")
    if response["status"] == "selected":
        if not isinstance(selected, dict) or selected.get("transport") not in supported:
            return "503 Service Unavailable", {
                "error": "native selector chose a provider outside the saved profile compatibility list",
                "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
                "native_selector_invoked": True,
            }
        if (
            type(selected.get("quality_percent")) is not int
            or not 0 <= selected["quality_percent"] <= 100
            or type(selected.get("confidence_percent")) is not int
            or not 0 <= selected["confidence_percent"] <= 100
            or type(selected.get("latency_ms")) is not int
            or selected["latency_ms"] < 0
            or type(selected.get("bandwidth_kbps")) is not int
            or selected["bandwidth_kbps"] < 0
            or selected.get("evidence_scope") != "SOFTWARE_SIMULATION_ONLY"
        ):
            return "503 Service Unavailable", {
                "error": "selected provider metrics or evidence scope are invalid",
                "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
                "native_selector_invoked": True,
            }
        if mode == "manual" and selected.get("transport") != requested_transport:
            return "503 Service Unavailable", {
                "error": "native selector did not honor the explicit manual selection",
                "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
                "native_selector_invoked": True,
            }
    elif selected is not None:
        return "503 Service Unavailable", {
            "error": "store-and-forward response must not contain a selected provider",
            "code": "NATIVE_SELECTOR_RESPONSE_INVALID",
            "native_selector_invoked": True,
        }
    response["profile_id"] = profile.get("profile_id")
    response["profile_revision"] = profile_revision
    response["profile_sha256"] = profile_sha256
    response["native_selector_invoked"] = True
    return "200 OK", response

def _profile_api(
    environ: dict[str, Any],
    start_response: Callable,
    *,
    registry: ProfileRegistry | None,
    service: GatewayService,
    operator_token: str | None,
    rate_limit_per_minute: int,
    request_times: dict[str, deque[float]],
    request_lock: threading.Lock,
    profile_native_resolver: str | None,
) -> list[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")
    if registry is None:
        return _json_response(
            start_response, "503 Service Unavailable",
            {"error": "profile registry API is not configured"},
        )
    remote = environ.get("REMOTE_ADDR", "127.0.0.1")
    try:
        if not ipaddress.ip_address(remote).is_loopback:
            return _json_response(
                start_response, "403 Forbidden", {"error": "profile API is loopback-only"},
            )
    except ValueError:
        return _json_response(
            start_response, "403 Forbidden", {"error": "profile API is loopback-only"},
        )

    authorization = environ.get("HTTP_AUTHORIZATION", "")
    scheme, separator, supplied = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        supplied = ""
    if not supplied:
        return _json_response(
            start_response, "401 Unauthorized", {"error": "operator authorization required"},
            [("WWW-Authenticate", "Bearer")],
        )
    static_operator = bool(
        operator_token and hmac.compare_digest(supplied, operator_token)
    )
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        try:
            origin_present = _check_origin(environ)
            _require_session_csrf(service, supplied, environ, origin_present)
        except PermissionError:
            return _json_response(
                start_response, "403 Forbidden", {"error": "origin or CSRF validation failed"},
            )

    def authorize_profile(
        purpose: str, profile_id: str | None = None
    ) -> tuple[str, Any | None]:
        if static_operator:
            try:
                principal = service.authenticate(
                    supplied, role="operator", purpose="view_operational_state",
                )
            except PermissionError as exc:
                raise ProfileApiError("403 Forbidden", "profile authorization denied") from exc
            actor_id = PROFILE_ACTOR
        else:
            try:
                principal = service.authenticate(
                    supplied, role="operator", purpose=purpose, profile_id=profile_id,
                )
            except PermissionError as exc:
                raise ProfileApiError("403 Forbidden", "profile authorization denied") from exc
            actor_id = principal.user_id or PROFILE_ACTOR
        service.audit_writer.record(
            principal,
            action="profile_access",
            resource_type="profile",
            resource_id=profile_id,
            purpose=purpose,
            outcome="accepted",
        )
        return actor_id, principal

    subject = service.rate_limit_subject(supplied)
    rate_keys = [remote]
    if subject.startswith("user:"):
        rate_keys.append(subject)
    now = time.monotonic()
    with request_lock:
        for rate_key in rate_keys:
            history = request_times.setdefault(rate_key, deque())
            while history and history[0] <= now - 60:
                history.popleft()
            history.append(now)
        if any(len(request_times[rate_key]) > rate_limit_per_minute for rate_key in rate_keys):
            return _json_response(
                start_response, "429 Too Many Requests",
                {"error": "profile API rate limit exceeded"},
            )

    simulation_prefix = "/v1/profile-simulation"
    if path == f"{simulation_prefix}/catalog":
        if method != "GET":
            return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
        try:
            authorize_profile("view_profile")
            catalog, catalog_sha256 = load_simulation_catalog()
            return _json_response(
                start_response,
                "200 OK",
                {
                    "catalog_version": catalog.get("catalog_version"),
                    "catalog_sha256": catalog_sha256,
                    "profiles": catalog_profile_options(catalog),
                    "transports": catalog_transport_options(catalog),
                    "evidence_scope": "SOFTWARE_SIMULATION_ONLY",
                    "physical_support": "NOT_ESTABLISHED",
                },
            )
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except (OSError, ValueError, json.JSONDecodeError):
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "simulation catalog could not be loaded"},
            )

    if path == f"{simulation_prefix}/setup-preview":
        if method != "GET":
            return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
        try:
            authorize_profile("view_profile")
            query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
            allowed_query = {"component_id", "catalog_sha256", "mode", "requested_transport"}
            if set(query) - allowed_query:
                raise ProfileApiError("400 Bad Request", "setup preview contains unknown query parameters")
            component_id = query.get("component_id", [""])[0]
            expected_catalog_sha256 = query.get("catalog_sha256", [""])[0]
            mode = query.get("mode", ["auto"])[0]
            requested_transport = query.get("requested_transport", [""])[0] or None
            if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", component_id) is None:
                raise ProfileApiError("400 Bad Request", "catalog component identifier is invalid")
            if re.fullmatch(r"[a-f0-9]{64}", expected_catalog_sha256) is None:
                raise ProfileApiError("400 Bad Request", "catalog_sha256 is required")
            if mode not in {"auto", "manual"}:
                raise ProfileApiError("400 Bad Request", "mode must be auto or manual")
            if mode == "auto" and requested_transport is not None:
                raise ProfileApiError("400 Bad Request", "auto mode must not request a transport")
            catalog, catalog_sha256 = load_simulation_catalog()
            if not hmac.compare_digest(expected_catalog_sha256, catalog_sha256):
                return _json_response(
                    start_response, "409 Conflict",
                    {
                        "error": "catalog revision is stale; reload the setup wizard",
                        "code": "CATALOG_REVISION_STALE",
                        "catalog_sha256": catalog_sha256,
                        "invalidate_previous_result": True,
                    },
                )
            options = {item["id"]: item for item in catalog_profile_options(catalog)}
            option = options.get(component_id)
            if option is None:
                raise ProfileApiError("404 Not Found", "catalog component was not found")
            if not option["selectable"]:
                return _json_response(
                    start_response, "422 Unprocessable Entity",
                    {
                        "error": option["reason"] or "catalog component is not selectable",
                        "code": "UNSUPPORTED_CATALOG_PROFILE",
                        "component_id": component_id,
                        "alternatives": option["alternatives"],
                        "catalog_sha256": catalog_sha256,
                    },
                )
            transport_options = catalog_transport_options(catalog)
            supported_transports = [item["id"] for item in transport_options]
            if mode == "manual" and requested_transport not in supported_transports:
                return _json_response(
                    start_response, "422 Unprocessable Entity",
                    {
                        "error": "manual transport is not an available catalog-pinned simulation fixture",
                        "code": "UNSUPPORTED_SIMULATED_TRANSPORT",
                        "requested_transport": requested_transport,
                        "available_transports": supported_transports,
                        "physical_support": "NOT_ESTABLISHED",
                    },
                )
            profile, requirements, _initial_profile_sha256, option = build_catalog_profile(
                catalog, component_id,
            )
            profile.setdefault("extensions", {})
            profile["extensions"]["org.health-monitoring-helmet.transport.v1"] = {
                    "schema_version": 1,
                    "supported_transports": supported_transports,
                    "policy": {
                        "version": 1,
                        "priority": ["ble", "wifi", "lte", "lora"],
                        "preference": "configured_order",
                        "allow_degraded": True,
                        "minimum_quality_percent": None,
                        "minimum_confidence_percent": None,
                        "minimum_bandwidth_kbps": None,
                        "maximum_latency_ms": None,
                        "required_payload_bytes": 32,
                        "cost_scores": [4, 3, 2, 1],
                        "power_scores": [1, 2, 3, 4],
                    },
            }
            canonical_profile = json.dumps(
                profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
            )
            profile_sha256 = hashlib.sha256(canonical_profile.encode("utf-8")).hexdigest()
            native_status, native_result = _run_native_resolver(
                profile_native_resolver,
                profile=profile,
                profile_sha256=profile_sha256,
                profile_revision=1,
                requirements=requirements,
            )
            if native_status != "200 OK":
                return _json_response(start_response, native_status, native_result)
            mock_adapters = native_result.get("mock_adapters")
            if not isinstance(mock_adapters, dict) or mock_adapters.get("status") != "resolved":
                return _json_response(
                    start_response, "422 Unprocessable Entity",
                    {
                        "error": (mock_adapters or {}).get("message", "native mock adapter resolution failed"),
                        "code": (mock_adapters or {}).get("code", "MOCK_ADAPTER_RESOLUTION_FAILED"),
                        "component_id": component_id,
                        "alternatives": option["alternatives"],
                        "catalog_sha256": catalog_sha256,
                    },
                )
            transport_status, transport_result = _run_native_transport_selector(
                profile_native_resolver,
                profile=profile,
                profile_sha256=profile_sha256,
                profile_revision=1,
                mode=mode,
                requested_transport=requested_transport,
            )
            if transport_status != "200 OK":
                return _json_response(start_response, transport_status, transport_result)
            simulation = run_profile_simulation(
                profile,
                profile_sha256,
                profile_revision=1,
                mock_adapters=mock_adapters,
                scenario=mock_adapters["scenario"],
            )
            return _json_response(
                start_response, "200 OK",
                {
                    "workspace": {
                        "kind": "LOCAL_EPHEMERAL_SIMULATION",
                        "persisted": False,
                        "tenant_created": False,
                        "gateway_registered": False,
                    },
                    "component": option,
                    "transport_options": transport_options,
                    "transport_selection": transport_result,
                    "simulation": simulation,
                    "catalog_version": catalog.get("catalog_version"),
                    "catalog_sha256": catalog_sha256,
                    "profile_revision": 1,
                    "profile_sha256": profile_sha256,
                    "evidence_scope": "SOFTWARE_SIMULATION_ONLY",
                    "physical_support": "NOT_ESTABLISHED",
                    "hardware_activation": "NOT_PERFORMED",
                    "site_reference_policy": "CLIENT_MEMORY_ONLY_METADATA",
                },
            )
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return _json_response(
                start_response, "422 Unprocessable Entity",
                {"error": "setup preview could not be resolved; reload the catalog and retry"},
            )

    if path.startswith(f"{simulation_prefix}/") and path.endswith("/preview"):
        if method != "GET":
            return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
        try:
            authorize_profile("view_profile")
            component_id = path[len(simulation_prefix) + 1 : -len("/preview")]
            if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", component_id) is None:
                raise ProfileApiError("400 Bad Request", "catalog component identifier is invalid")
            query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
            expected_catalog_sha256 = query.get("catalog_sha256", [""])[0]
            if re.fullmatch(r"[a-f0-9]{64}", expected_catalog_sha256) is None:
                raise ProfileApiError("400 Bad Request", "catalog_sha256 is required")
            catalog, catalog_sha256 = load_simulation_catalog()
            if not hmac.compare_digest(expected_catalog_sha256, catalog_sha256):
                return _json_response(
                    start_response,
                    "409 Conflict",
                    {
                        "error": "catalog revision is stale; reload the simulation catalog",
                        "code": "CATALOG_REVISION_STALE",
                        "catalog_version": catalog.get("catalog_version"),
                        "catalog_sha256": catalog_sha256,
                        "invalidate_previous_result": True,
                    },
                )
            options = {item["id"]: item for item in catalog_profile_options(catalog)}
            option = options.get(component_id)
            if option is None:
                raise ProfileApiError("404 Not Found", "catalog component was not found")
            if not option["selectable"]:
                return _json_response(
                    start_response,
                    "422 Unprocessable Entity",
                    {
                        "error": option["reason"] or "catalog component is not supported by the mock resolver",
                        "code": "UNSUPPORTED_CATALOG_PROFILE",
                        "component_id": component_id,
                        "alternatives": option["alternatives"],
                        "catalog_sha256": catalog_sha256,
                    },
                )
            profile, requirements, profile_sha256, option = build_catalog_profile(catalog, component_id)
            native_status, native_result = _run_native_resolver(
                profile_native_resolver,
                profile=profile,
                profile_sha256=profile_sha256,
                profile_revision=1,
                requirements=requirements,
            )
            if native_status != "200 OK":
                return _json_response(start_response, native_status, native_result)
            mock_adapters = native_result.get("mock_adapters")
            if not isinstance(mock_adapters, dict) or mock_adapters.get("status") != "resolved":
                return _json_response(
                    start_response,
                    "422 Unprocessable Entity",
                    {
                        "error": (mock_adapters or {}).get("message", "native mock adapter resolution failed"),
                        "code": (mock_adapters or {}).get("code", "MOCK_ADAPTER_RESOLUTION_FAILED"),
                        "component_id": component_id,
                        "alternatives": option["alternatives"],
                        "catalog_sha256": catalog_sha256,
                    },
                )
            result = run_profile_simulation(
                profile,
                profile_sha256,
                profile_revision=1,
                mock_adapters=mock_adapters,
                scenario=mock_adapters["scenario"],
            )
            result.update({
                "catalog_version": catalog.get("catalog_version"),
                "catalog_sha256": catalog_sha256,
                "component_id": component_id,
                "component": option,
                "simulation_preset_id": option["simulation_preset_id"],
                "simulation_scope": option["simulation_scope"],
                "physical_support": "NOT_ESTABLISHED",
                "hardware_activation": "NOT_PERFORMED",
                "limitations": option["limitations"],
                "revision_guard": {
                    "catalog_sha256": catalog_sha256,
                    "profile_revision": 1,
                    "profile_sha256": profile_sha256,
                },
            })
            return _json_response(start_response, "200 OK", result)
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except (OSError, ValueError, json.JSONDecodeError):
            return _json_response(
                start_response, "422 Unprocessable Entity",
                {"error": "catalog simulation could not be resolved"},
            )

    prefix = "/v1/profiles"
    if path == prefix:
        if method == "GET":
            try:
                _actor_id, principal = authorize_profile("view_profile")
                tenant_id = principal.tenant_id if principal is not None else "local"
                profiles = registry.list_profiles(tenant_id=tenant_id, include_deprecated=False)
                if principal is not None:
                    profiles = [
                        profile for profile in profiles
                        if profile.get("profile_id") in principal.profile_ids
                    ]
                return _json_response(
                    start_response, "200 OK", {"profiles": profiles},
                )
            except ProfileApiError as exc:
                return _json_response(start_response, exc.status, {"error": exc.message})
            except ProfileRegistryError:
                return _json_response(
                    start_response, "500 Internal Server Error",
                    {"error": "profile registry operation failed"},
                )
        if method == "POST":
            try:
                profile = _read_json_object(environ)
                profile_id = profile.get("profile_id")
                if not isinstance(profile_id, str) or re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", profile_id) is None:
                    raise ProfileApiError("400 Bad Request", "profile_id must be a lowercase stable identifier")
                actor_id, principal = authorize_profile("manage_profile", profile_id)
                tenant_id = principal.tenant_id if principal is not None else "local"
                if profile.get("status", "DRAFT") != "DRAFT":
                    raise ProfileApiError("409 Conflict", "Dashboard can create DRAFT profiles only")
                if profile.get("revision", 1) != 1:
                    raise ProfileApiError("409 Conflict", "new profiles must begin at revision 1")
                provenance = profile.get("provenance")
                if not isinstance(provenance, dict):
                    raise ProfileApiError("400 Bad Request", "profile provenance is required")
                if provenance.get("created_by", actor_id) not in {PROFILE_ACTOR, actor_id}:
                    raise ProfileApiError("400 Bad Request", "profile actor does not match the authorized principal")
                profile["status"] = "DRAFT"
                profile["revision"] = 1
                provenance["created_by"] = actor_id
                record = registry.create(profile, actor_id=actor_id, tenant_id=tenant_id)
                return _json_response(
                    start_response, "201 Created", _revision_payload(record),
                    [("Location", f"/v1/profiles/{record.profile['profile_id']}")],
                )
            except ProfileApiError as exc:
                return _json_response(start_response, exc.status, {"error": exc.message})
            except ProfileValidationError as exc:
                return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
            except (ProfileConflictError, ProfileStateError) as exc:
                return _json_response(start_response, "409 Conflict", {"error": str(exc)})
            except ProfileRegistryError:
                return _json_response(
                    start_response, "500 Internal Server Error",
                    {"error": "profile registry operation failed"},
                )
        return _json_response(
            start_response, "405 Method Not Allowed", {"error": "method not allowed"},
            [("Allow", "GET, POST")],
        )

    if path == f"{prefix}/import":
        if method != "POST":
            return _json_response(
                start_response, "405 Method Not Allowed", {"error": "method not allowed"},
                [("Allow", "POST")],
            )
        try:
            payload = _read_json_object(environ)
            if "payload" not in payload:
                raise ProfileApiError("400 Bad Request", "payload is required")
            new_profile_id = payload.get("new_profile_id")
            if new_profile_id is None and isinstance(payload["payload"], dict):
                new_profile_id = payload["payload"].get("profile_id")
            if new_profile_id is not None and (
                not isinstance(new_profile_id, str)
                or re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", new_profile_id) is None
            ):
                raise ProfileApiError("400 Bad Request", "new_profile_id must be a lowercase stable identifier")
            if not static_operator and new_profile_id is None:
                raise ProfileApiError("400 Bad Request", "new_profile_id is required for scoped session imports")
            actor_id, principal = authorize_profile("manage_profile", new_profile_id)
            tenant_id = principal.tenant_id if principal is not None else "local"
            record = registry.import_profile(
                payload["payload"], actor_id=actor_id, new_profile_id=new_profile_id,
                tenant_id=tenant_id,
            )
            return _json_response(start_response, "201 Created", _revision_payload(record))
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except ProfileValidationError as exc:
            return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
        except (ProfileConflictError, ProfileStateError) as exc:
            return _json_response(start_response, "409 Conflict", {"error": str(exc)})
        except ProfileRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "profile registry operation failed"},
            )

    if not path.startswith(prefix + "/"):
        return _json_response(start_response, "404 Not Found", {"error": "profile route not found"})
    suffix = path[len(prefix) + 1:]
    parts = suffix.split("/")
    profile_id = parts[0]
    if (
        not profile_id
        or re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", profile_id) is None
        or len(parts) > 2
    ):
        return _json_response(start_response, "404 Not Found", {"error": "profile route not found"})

    try:
        _actor_id, principal = authorize_profile("view_profile", profile_id)
        tenant_id = principal.tenant_id if principal is not None else "local"
        if len(parts) == 1 and method == "GET":
            return _json_response(
                start_response, "200 OK", _revision_payload(registry.get(profile_id, tenant_id=tenant_id)),
            )
        if len(parts) == 2 and parts[1] == "export" and method == "GET":
            exported = registry.export_profile(profile_id, tenant_id=tenant_id).encode("utf-8")
            return _json_response(
                start_response, "200 OK", {"export": json.loads(exported)},
                [("Content-Disposition", f'attachment; filename="{profile_id}.json"')],
            )
        if len(parts) == 2 and parts[1] == "compatibility-preview" and method == "GET":
            return _json_response(
                start_response, "200 OK", _compatibility_preview(registry.get(profile_id, tenant_id=tenant_id)),
            )
        if len(parts) == 2 and parts[1] == "transport-selection-preview" and method == "POST":
            try:
                request_body = _read_json_object(environ)
                if set(request_body) != {"mode", "requested_transport"}:
                    raise ProfileApiError(
                        "400 Bad Request",
                        "transport preview requires exactly mode and requested_transport",
                    )
                mode = request_body.get("mode")
                requested_transport = request_body.get("requested_transport")
                if not isinstance(mode, str) or mode not in {"auto", "manual"}:
                    raise ProfileApiError("400 Bad Request", "mode must be auto or manual")
                if mode == "manual":
                    if not isinstance(requested_transport, str) or requested_transport not in {"ble", "wifi", "lte", "lora"}:
                        raise ProfileApiError("400 Bad Request", "manual mode requires a supported requested_transport")
                elif requested_transport is not None:
                    raise ProfileApiError("400 Bad Request", "auto mode must set requested_transport to null")
                record = registry.get(profile_id, tenant_id=tenant_id)
                status, result = _run_native_transport_selector(
                    profile_native_resolver,
                    profile=record.profile,
                    profile_sha256=record.sha256,
                    profile_revision=record.profile.get("revision", 1),
                    mode=mode,
                    requested_transport=requested_transport,
                )
                return _json_response(start_response, status, result)
            except ProfileApiError as exc:
                return _json_response(start_response, exc.status, {"error": exc.message})
            except ProfileNotFoundError:
                return _json_response(start_response, "404 Not Found", {"error": "profile not found"})
            except ProfileRegistryError:
                return _json_response(
                    start_response, "500 Internal Server Error",
                    {"error": "profile registry operation failed"},
                )
        if len(parts) == 2 and parts[1] == "simulation-preview" and method == "GET":
            try:
                record = registry.get(profile_id, tenant_id=tenant_id)
                result = run_profile_simulation(record.profile, record.sha256)
                return _json_response(start_response, "200 OK", result)
            except ValueError as exc:
                return _json_response(
                    start_response, "422 Unprocessable Entity",
                    {"error": str(exc), "simulation_available": False},
                )
            except ProfileNotFoundError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "profile not found"},
                )
            except ProfileRegistryError:
                return _json_response(
                    start_response, "500 Internal Server Error",
                    {"error": "profile simulation could not load the saved revision"},
                )
        if len(parts) == 2 and parts[1] == "driver-catalog" and method in {"GET", "POST"}:
            driver_query = None
            if method == "POST":
                request_body = _read_json_object(environ)
                if set(request_body) != {"query"} or not isinstance(request_body["query"], dict):
                    raise ProfileApiError("400 Bad Request", "driver catalog resolution requires one query object")
                driver_query = request_body["query"]
                allowed_query_fields = {
                    "driver_id", "version", "device_id", "interface_id", "firmware_version",
                    "toolchain_version", "minimum_conformance", "require_redistributable",
                }
                if set(driver_query) != allowed_query_fields:
                    raise ProfileApiError("400 Bad Request", "driver catalog query fields are incomplete or unknown")
                if any(
                    not isinstance(driver_query[field], str) or not driver_query[field] or len(driver_query[field]) > 128
                    for field in ("driver_id", "version", "device_id", "interface_id", "firmware_version", "toolchain_version", "minimum_conformance")
                ):
                    raise ProfileApiError("400 Bad Request", "driver catalog query text fields are invalid")
                if re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", driver_query["driver_id"]) is None:
                    raise ProfileApiError("400 Bad Request", "driver_id must be an exact catalog identifier")
                for field in ("device_id", "interface_id"):
                    if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", driver_query[field]) is None:
                        raise ProfileApiError("400 Bad Request", f"{field} is invalid")
                for field in ("version", "firmware_version", "toolchain_version"):
                    if re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", driver_query[field]) is None:
                        raise ProfileApiError("400 Bad Request", f"{field} must be an exact three-part numeric version")
                if driver_query["minimum_conformance"] not in {"UNVERIFIED", "INTERFACE_CONTRACT", "HOST_TESTED", "TARGET_TESTED"}:
                    raise ProfileApiError("400 Bad Request", "minimum_conformance is invalid")
                if type(driver_query["require_redistributable"]) is not bool:
                    raise ProfileApiError("400 Bad Request", "require_redistributable must be boolean")
            record = registry.get(profile_id, tenant_id=tenant_id)
            requirements: dict[str, Any] = {}
            target_device: dict[str, Any] | None = None
            target_interface: dict[str, Any] | None = None
            if driver_query is not None:
                target_device = next(
                    (item for item in record.profile.get("devices", [])
                     if item.get("device_id") == driver_query["device_id"]),
                    None,
                )
                if target_device is None:
                    raise ProfileApiError("400 Bad Request", "device_id is not present in the saved profile")
                target_interface = next(
                    (item for item in target_device.get("interfaces", [])
                     if item.get("interface_id") == driver_query["interface_id"]),
                    None,
                )
                if target_interface is None:
                    raise ProfileApiError("400 Bad Request", "interface_id is not present on the selected saved device")
                native_query = {
                    "driver_id": driver_query["driver_id"],
                    "version": driver_query["version"],
                    "device_role": target_device.get("role"),
                    "interface": target_interface.get("kind"),
                    "firmware_version": driver_query["firmware_version"],
                    "toolchain_version": driver_query["toolchain_version"],
                    "minimum_conformance": driver_query["minimum_conformance"],
                    "require_redistributable": driver_query["require_redistributable"],
                }
                requirements["driver_query"] = native_query
            status, result = _run_native_resolver(
                profile_native_resolver,
                profile=record.profile,
                profile_sha256=record.sha256,
                requirements=requirements,
                profile_revision=record.revision,
            )
            if status == "200 OK":
                result["profile_revision"] = record.revision
                result["profile_sha256"] = record.sha256
                if target_device is not None and target_interface is not None:
                    resolution = result["driver_catalog"].get("resolution")
                    if isinstance(resolution, dict):
                        resolution["target_device_id"] = target_device["device_id"]
                        resolution["interface_id"] = target_interface["interface_id"]
                        resolution["device_role"] = target_device["role"]
            return _json_response(start_response, status, result)
        if len(parts) == 2 and parts[1] == "native-compatibility" and method == "POST":
            request_body = _read_json_object(environ)
            if set(request_body) - {"requirements"}:
                raise ProfileApiError("400 Bad Request", "only requirements may be supplied")
            requirements = request_body.get("requirements", {})
            if not isinstance(requirements, dict) or set(requirements) - {
                "required_device_roles", "required_capabilities", "optional_capabilities",
                "devices", "resources",
            }:
                raise ProfileApiError("400 Bad Request", "native resolver requirements are invalid")
            for field in ("required_device_roles", "required_capabilities", "optional_capabilities"):
                values = requirements.get(field, [])
                if (
                    not isinstance(values, list)
                    or len(values) > 128
                    or any(not isinstance(value, str) or not value or len(value) > 64 for value in values)
                ):
                    raise ProfileApiError("400 Bad Request", f"{field} must contain at most 128 short strings")
            resources = requirements.get("resources")
            if resources is not None:
                if not isinstance(resources, dict) or set(resources) - {
                    "required_ram_bytes", "required_flash_bytes",
                }:
                    raise ProfileApiError("400 Bad Request", "native resolver resource requirements are invalid")
                if any(
                    type(value) is not int or value < 0 or value > 4_294_967_295
                    for value in resources.values()
                ):
                    raise ProfileApiError("400 Bad Request", "resource requirements must be non-negative 32-bit integers")
            devices = requirements.get("devices", [])
            if not isinstance(devices, list) or len(devices) > 128:
                raise ProfileApiError("400 Bad Request", "native resolver device requirements exceed the item limit")
            device_string_fields = {"role", "bus_id", "interface", "clock_id", "rail_id"}
            device_boolean_fields = {
                "optional", "requires_timer_capture", "requires_dma", "requires_isolation",
            }
            device_integer_fields = {
                "min_bus_frequency_hz", "min_clock_frequency_hz", "min_rail_voltage_mv",
                "max_rail_voltage_mv", "min_logic_voltage_mv", "max_logic_voltage_mv",
                "minimum_power_sequence",
            }
            device_allowed_fields = device_string_fields | device_boolean_fields | device_integer_fields
            for device in devices:
                if not isinstance(device, dict) or set(device) - device_allowed_fields:
                    raise ProfileApiError("400 Bad Request", "native resolver device requirement is invalid")
                if not isinstance(device.get("role"), str) or not device["role"] or len(device["role"]) > 64:
                    raise ProfileApiError("400 Bad Request", "native resolver device role is required")
                if any(
                    not isinstance(device[field], str) or not device[field] or len(device[field]) > 128
                    for field in device_string_fields - {"role"} if field in device
                ):
                    raise ProfileApiError("400 Bad Request", "native resolver device string field is invalid")
                if any(type(device[field]) is not bool for field in device_boolean_fields if field in device):
                    raise ProfileApiError("400 Bad Request", "native resolver device boolean field is invalid")
                if any(
                    type(device[field]) is not int or device[field] < 0 or device[field] > 4_294_967_295
                    for field in device_integer_fields if field in device
                ):
                    raise ProfileApiError("400 Bad Request", "native resolver device integer field is invalid")
                if "minimum_power_sequence" in device and device["minimum_power_sequence"] > 255:
                    raise ProfileApiError("400 Bad Request", "minimum_power_sequence exceeds the supported range")
            record = registry.get(profile_id, tenant_id=tenant_id)
            status, result = _run_native_resolver(
                profile_native_resolver,
                profile=record.profile,
                profile_sha256=record.sha256,
                requirements=requirements,
                profile_revision=record.revision,
            )
            return _json_response(start_response, status, result)
        if len(parts) == 2 and parts[1] == "selection-check" and method == "POST":
            request_body = _read_json_object(environ)
            if request_body:
                raise ProfileApiError("400 Bad Request", "selection-check does not accept request fields")
            record = registry.get(profile_id, tenant_id=tenant_id)
            if record.status != "TARGET_BUILD_VERIFIED":
                return _json_response(
                    start_response, "409 Conflict",
                    {
                        "eligible": False,
                        "status": record.status,
                        "required_status": "TARGET_BUILD_VERIFIED",
                        "reason": (
                            "Only an exact TARGET_BUILD_VERIFIED profile can pass target-selection "
                            "eligibility. Simulator verification alone is not target-build evidence."
                        ),
                        "physical_support": "NOT_ESTABLISHED",
                    },
                )
            selected = registry.select_profile(
                profile_id, minimum_status="TARGET_BUILD_VERIFIED", tenant_id=tenant_id,
            )
            return _json_response(
                start_response, "200 OK",
                {
                    "eligible": True,
                    "profile_id": selected.profile["profile_id"],
                    "status": selected.status,
                    "selection_scope": "target-build configuration only",
                    "physical_support": "NOT_ESTABLISHED",
                },
            )
        if len(parts) == 2 and parts[1] == "activate" and method == "POST":
            request_body = _read_json_object(environ)
            if request_body:
                raise ProfileApiError("400 Bad Request", "activation request does not accept request fields")
            record = registry.get(profile_id, tenant_id=tenant_id)
            if record.status != "TARGET_BUILD_VERIFIED":
                return _json_response(
                    start_response, "409 Conflict",
                    {
                        "activated": False,
                        "status": record.status,
                        "reason": "profile is not target-build verified; activation is blocked",
                    },
                )
            return _json_response(
                start_response, "501 Not Implemented",
                {
                    "activated": False,
                    "status": record.status,
                    "reason": (
                        "The Dashboard does not activate hardware. It can only check target-selection "
                        "eligibility; physical deployment remains behind the separate HIL gate."
                    ),
                },
            )
        if len(parts) == 2 and parts[1] not in {"export", "compatibility-preview", "native-compatibility", "driver-catalog", "selection-check", "activate"}:
            return _json_response(
                start_response, "404 Not Found", {"error": "profile route not found"},
            )
        allowed = "GET" if len(parts) == 1 or parts[1] in {"export", "compatibility-preview", "driver-catalog"} else "POST"
        return _json_response(
            start_response, "405 Method Not Allowed", {"error": "method not allowed"},
            [("Allow", allowed)],
        )
    except ProfileApiError as exc:
        return _json_response(start_response, exc.status, {"error": exc.message})
    except ProfileNotFoundError as exc:
        return _json_response(start_response, "404 Not Found", {"error": str(exc)})
    except ProfileConflictError as exc:
        return _json_response(start_response, "409 Conflict", {"error": str(exc)})
    except ProfileStateError as exc:
        return _json_response(start_response, "409 Conflict", {"error": str(exc)})
    except ProfileValidationError as exc:
        return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
    except ProfileRegistryError:
        return _json_response(
            start_response, "500 Internal Server Error",
            {"error": "profile registry operation failed"},
        )




def _device_api(
    environ: dict[str, Any],
    start_response: Callable,
    *,
    registry: DeviceRegistry | None,
    profile_registry: ProfileRegistry | None,
    service: GatewayService,
    rate_limit_per_minute: int,
    request_times: dict[str, deque[float]],
    request_lock: threading.Lock,
) -> list[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")
    if registry is None:
        return _json_response(
            start_response, "503 Service Unavailable",
            {"error": "device inventory API is not configured"},
        )
    remote = environ.get("REMOTE_ADDR", "127.0.0.1")
    try:
        if not ipaddress.ip_address(remote).is_loopback:
            return _json_response(
                start_response, "403 Forbidden", {"error": "device inventory API is loopback-only"},
            )
    except ValueError:
        return _json_response(
            start_response, "403 Forbidden", {"error": "device inventory API is loopback-only"},
        )

    authorization = environ.get("HTTP_AUTHORIZATION", "")
    scheme, separator, supplied = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        supplied = ""
    if not supplied:
        return _json_response(
            start_response, "401 Unauthorized", {"error": "operator authorization required"},
            [("WWW-Authenticate", "Bearer")],
        )
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        try:
            origin_present = _check_origin(environ)
            _require_session_csrf(service, supplied, environ, origin_present)
        except PermissionError:
            return _json_response(
                start_response, "403 Forbidden", {"error": "origin or CSRF validation failed"},
            )

    def authorize_device(
        purpose: str,
        action: str,
        *,
        device_id: str | None = None,
        profile_id: str | None = None,
    ) -> tuple[Any, str]:
        try:
            principal = service.authenticate(
                supplied,
                role="operator",
                purpose=purpose,
                device_id=device_id,
                profile_id=profile_id,
            )
        except PermissionError as exc:
            raise ProfileApiError("403 Forbidden", "device inventory authorization denied") from exc
        service.audit_writer.record(
            principal,
            action=action,
            resource_type="device",
            resource_id=device_id,
            purpose=purpose,
            outcome="accepted",
        )
        return principal, principal.user_id or PROFILE_ACTOR

    subject = service.rate_limit_subject(supplied)
    rate_keys = [remote]
    if subject.startswith("user:"):
        rate_keys.append(subject)
    now = time.monotonic()
    with request_lock:
        for rate_key in rate_keys:
            history = request_times.setdefault(rate_key, deque())
            while history and history[0] <= now - 60:
                history.popleft()
            history.append(now)
        if any(len(request_times[rate_key]) > rate_limit_per_minute for rate_key in rate_keys):
            return _json_response(
                start_response, "429 Too Many Requests",
                {"error": "device inventory API rate limit exceeded"},
            )

    prefix = "/v1/devices"
    if path == prefix and method == "GET":
        try:
            principal, _actor = authorize_device(
                "view_device_inventory", "device_inventory_read",
            )
            devices = registry.list_devices(
                principal.tenant_id,
                device_ids=principal.device_ids,
            )
            return _json_response(start_response, "200 OK", {"devices": devices})
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device inventory operation failed"},
            )

    if path == prefix and method == "POST":
        try:
            payload = _read_json_object(environ)
            allowed = {
                "device_instance_id", "board", "components", "firmware_version",
                "driver_versions", "groups",
            }
            if set(payload) - allowed:
                raise ProfileApiError("400 Bad Request", "unsupported device enrollment fields")
            device_id = payload.get("device_instance_id")
            if not isinstance(device_id, str):
                raise ProfileApiError("400 Bad Request", "device_instance_id is required")
            _principal, actor_id = authorize_device(
                "manage_device_inventory", "device_enroll", device_id=device_id,
            )
            record = registry.enroll_device(
                _principal.tenant_id,
                device_id,
                actor_id=actor_id,
                board=payload.get("board"),
                components=payload.get("components"),
                firmware_version=payload.get("firmware_version"),
                driver_versions=payload.get("driver_versions"),
                groups=payload.get("groups"),
            )
            return _json_response(
                start_response, "201 Created", {"device": record},
                [("Location", f"/v1/devices/{device_id}")],
            )
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except DeviceRegistryValidationError as exc:
            return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
        except DeviceRegistryConflictError as exc:
            return _json_response(start_response, "409 Conflict", {"error": str(exc)})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device enrollment failed"},
            )

    match = re.fullmatch(
        r"/v1/devices/([A-Za-z0-9][A-Za-z0-9._-]{0,63})(?:/(profile-binding|decommission|diagnostics))?",
        path,
    )
    if match is None:
        return _json_response(start_response, "404 Not Found", {"error": "device endpoint not found"})
    device_id, action = match.groups()

    if method == "GET" and action == "diagnostics":
        try:
            principal = service.authenticate(
                supplied,
                role="operator",
                purpose="view_device_diagnostics",
                device_id=device_id,
            )
            record = registry.get_device(principal.tenant_id, device_id)
            service.audit_writer.record(
                principal,
                action="device_diagnostics_read",
                resource_type="device",
                resource_id=device_id,
                purpose="view_device_diagnostics",
                outcome="accepted",
            )
            from gateway.diagnostics import build_device_diagnostics
            events = service.store.recent_events(principal.tenant_id, device_id, limit=100)
            report = build_device_diagnostics(record, events=events)
            return _json_response(start_response, "200 OK", {"diagnostics": report})
        except PermissionError:
            return _json_response(start_response, "403 Forbidden", {"error": "device diagnostics authorization denied"})
        except DeviceRegistryNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "device instance not found"})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device diagnostics operation failed"},
            )
        except (GatewayError, sqlite3.Error, ValueError):
            return _json_response(
                start_response, "503 Service Unavailable",
                {"error": "device diagnostics data unavailable"},
            )

    if method == "GET" and action is None:
        try:
            principal, _actor = authorize_device(
                "view_device_inventory", "device_inventory_read", device_id=device_id,
            )
            record = registry.get_device(principal.tenant_id, device_id)
            return _json_response(start_response, "200 OK", {"device": record})
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except DeviceRegistryNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "device instance not found"})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device inventory operation failed"},
            )

    if method == "PATCH" and action is None:
        try:
            payload = _read_json_object(environ)
            allowed = {
                "expected_revision", "groups", "firmware_version",
                "driver_versions", "board", "components",
            }
            if set(payload) - allowed or "expected_revision" not in payload:
                raise ProfileApiError("400 Bad Request", "expected_revision and supported update fields are required")
            principal, actor_id = authorize_device(
                "manage_device_inventory", "device_update", device_id=device_id,
            )
            record = registry.update_device(
                principal.tenant_id,
                device_id,
                expected_revision=payload["expected_revision"],
                actor_id=actor_id,
                groups=payload.get("groups"),
                firmware_version=payload.get("firmware_version"),
                driver_versions=payload.get("driver_versions"),
                board=payload.get("board"),
                components=payload.get("components"),
            )
            return _json_response(start_response, "200 OK", {"device": record})
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except DeviceRegistryNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "device instance not found"})
        except DeviceRegistryValidationError as exc:
            return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
        except (DeviceRegistryConflictError, DeviceRegistryStateError) as exc:
            return _json_response(start_response, "409 Conflict", {"error": str(exc)})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device update failed"},
            )

    if method == "POST" and action == "profile-binding":
        if profile_registry is None:
            return _json_response(
                start_response, "503 Service Unavailable",
                {"error": "profile registry is required for profile assignment"},
            )
        try:
            payload = _read_json_object(environ)
            allowed = {"expected_revision", "profile_id", "profile_revision", "profile_sha256"}
            if set(payload) != allowed:
                raise ProfileApiError("400 Bad Request", "profile assignment requires exact profile revision and hash")
            profile_id = payload.get("profile_id")
            if not isinstance(profile_id, str):
                raise ProfileApiError("400 Bad Request", "profile_id is required")
            principal, actor_id = authorize_device(
                "manage_device_profile_binding",
                "device_profile_assign",
                device_id=device_id,
                profile_id=profile_id,
            )
            record = registry.bind_profile(
                principal.tenant_id,
                device_id,
                profile_registry,
                profile_id=profile_id,
                profile_revision=payload["profile_revision"],
                profile_sha256=payload["profile_sha256"],
                expected_revision=payload["expected_revision"],
                actor_id=actor_id,
            )
            return _json_response(start_response, "200 OK", {"device": record})
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except ProfileNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "profile revision not found"})
        except (ProfileRegistryError, DeviceRegistryConflictError, DeviceRegistryStateError) as exc:
            return _json_response(start_response, "409 Conflict", {"error": str(exc)})
        except DeviceRegistryNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "device instance not found"})
        except DeviceRegistryValidationError as exc:
            return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device profile assignment failed"},
            )

    if method == "POST" and action == "decommission":
        try:
            payload = _read_json_object(environ)
            if set(payload) != {"expected_revision"}:
                raise ProfileApiError("400 Bad Request", "decommission requires expected_revision")
            principal, actor_id = authorize_device(
                "decommission_device", "device_decommission", device_id=device_id,
            )
            record = registry.decommission_device(
                principal.tenant_id,
                device_id,
                expected_revision=payload["expected_revision"],
                actor_id=actor_id,
            )
            return _json_response(start_response, "200 OK", {"device": record})
        except ProfileApiError as exc:
            return _json_response(start_response, exc.status, {"error": exc.message})
        except DeviceRegistryNotFoundError:
            return _json_response(start_response, "404 Not Found", {"error": "device instance not found"})
        except DeviceRegistryValidationError as exc:
            return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
        except (DeviceRegistryConflictError, DeviceRegistryStateError) as exc:
            return _json_response(start_response, "409 Conflict", {"error": str(exc)})
        except DeviceRegistryError:
            return _json_response(
                start_response, "500 Internal Server Error",
                {"error": "device decommission failed"},
            )

    return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})



def _read_trace_import_json(environ: dict[str, Any]) -> dict[str, Any]:
    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise ProfileApiError("415 Unsupported Media Type", "Content-Type must be application/json")
    try:
        length = int(environ.get("CONTENT_LENGTH", "") or "0")
    except (TypeError, ValueError) as exc:
        raise ProfileApiError("400 Bad Request", "Content-Length is invalid") from exc
    if length <= 0:
        raise ProfileApiError("400 Bad Request", "a JSON request body is required")
    if length > MAX_TRACE_IMPORT_BODY_BYTES:
        raise ProfileApiError("413 Payload Too Large", "trace import request exceeds the 12 MiB limit")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ProfileApiError("400 Bad Request", "request body ended before Content-Length")
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProfileApiError("400 Bad Request", "request body must be valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ProfileApiError("400 Bad Request", "request body must be a JSON object")
    return payload


def _trace_import_api(
    environ: dict[str, Any],
    start_response: Callable,
    *,
    manager: TraceImportManager | None,
    service: GatewayService,
    operator_token: str | None,
    rate_limit_per_minute: int,
    request_times: dict[str, deque[float]],
    request_lock: threading.Lock,
) -> list[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")
    if manager is None:
        return _json_response(
            start_response, "503 Service Unavailable",
            {"error": "private trace import storage is not configured"},
        )
    remote = environ.get("REMOTE_ADDR", "127.0.0.1")
    try:
        if not ipaddress.ip_address(remote).is_loopback:
            return _json_response(start_response, "403 Forbidden", {"error": "trace import API is loopback-only"})
    except ValueError:
        return _json_response(start_response, "403 Forbidden", {"error": "trace import API is loopback-only"})

    authorization = environ.get("HTTP_AUTHORIZATION", "")
    scheme, separator, supplied = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        supplied = ""
    if not supplied:
        return _json_response(
            start_response, "401 Unauthorized", {"error": "operator authorization required"},
            [("WWW-Authenticate", "Bearer")],
        )
    static_operator = bool(operator_token and hmac.compare_digest(supplied, operator_token))
    write_method = method in {"POST", "PUT", "PATCH", "DELETE"}
    if write_method:
        try:
            origin_present = _check_origin(environ)
            _require_session_csrf(service, supplied, environ, origin_present)
        except PermissionError:
            return _json_response(start_response, "403 Forbidden", {"error": "origin or CSRF validation failed"})

    purpose = "manage_profile" if write_method else "view_profile"
    try:
        principal = service.authenticate(
            supplied,
            role="operator",
            purpose="view_operational_state" if static_operator else purpose,
        )
    except PermissionError:
        return _json_response(start_response, "403 Forbidden", {"error": "trace import authorization denied"})
    subject = service.rate_limit_subject(supplied)
    rate_keys = [remote]
    if subject.startswith("user:"):
        rate_keys.append(subject)
    now = time.monotonic()
    with request_lock:
        for rate_key in rate_keys:
            history = request_times.setdefault(rate_key, deque())
            while history and history[0] <= now - 60:
                history.popleft()
            history.append(now)
        if any(len(request_times[rate_key]) > rate_limit_per_minute for rate_key in rate_keys):
            return _json_response(start_response, "429 Too Many Requests", {"error": "trace import rate limit exceeded"})

    parts = [part for part in path.split("/") if part]
    try:
        if parts == ["v1", "trace-import", "preview"] and method == "POST":
            payload = _read_trace_import_json(environ)
            result = manager.preview(payload)
            service.audit_writer.record(
                principal, action="trace_import_preview", resource_type="trace_import_session",
                resource_id=result["session_id"], purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "201 Created", result)

        if len(parts) == 4 and parts[:2] == ["v1", "trace-import"] and parts[3] == "commit" and method == "POST":
            payload = _read_json_object(environ)
            if payload != {"confirm": True}:
                return _json_response(start_response, "400 Bad Request", {"error": "commit requires explicit confirm=true"})
            result = manager.commit(parts[2])
            service.audit_writer.record(
                principal, action="trace_import_commit", resource_type="trace_package",
                resource_id=result["package_id"], purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "201 Created", result)

        if len(parts) == 3 and parts[:2] == ["v1", "trace-import"] and method == "DELETE":
            result = manager.cancel(parts[2])
            service.audit_writer.record(
                principal, action="trace_import_cancel", resource_type="trace_import_session",
                resource_id=parts[2], purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if parts == ["v1", "trace-packages"] and method == "GET":
            result = manager.list_packages()
            service.audit_writer.record(
                principal, action="trace_package_list", resource_type="trace_package",
                resource_id="collection", purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if len(parts) == 3 and parts[:2] == ["v1", "trace-packages"] and method == "GET":
            result = manager.inspect(parts[2])
            service.audit_writer.record(
                principal, action="trace_package_inspect", resource_type="trace_package",
                resource_id=parts[2], purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if len(parts) == 3 and parts[:2] == ["v1", "trace-packages"] and method == "DELETE":
            result = manager.delete(parts[2])
            service.audit_writer.record(
                principal, action="trace_package_delete", resource_type="trace_package",
                resource_id=parts[2], purpose=purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)
    except ProfileApiError as exc:
        return _json_response(start_response, exc.status, {"error": str(exc)})
    except TraceImportError as exc:
        return _json_response(start_response, "400 Bad Request", {"error": str(exc)})
    except Exception:
        return _json_response(start_response, "500 Internal Server Error", {"error": "trace import operation failed"})

    if parts[:2] in (["v1", "trace-import"], ["v1", "trace-packages"]):
        return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
    return _json_response(start_response, "404 Not Found", {"error": "trace import route not found"})



def _read_data_import_json(environ: dict[str, Any]) -> dict[str, Any]:
    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise ProfileApiError("415 Unsupported Media Type", "Content-Type must be application/json")
    try:
        length = int(environ.get("CONTENT_LENGTH", "") or "0")
    except (TypeError, ValueError) as exc:
        raise ProfileApiError("400 Bad Request", "Content-Length is invalid") from exc
    if length <= 0:
        raise ProfileApiError("400 Bad Request", "a JSON request body is required")
    if length > MAX_DATA_IMPORT_BODY_BYTES:
        raise ProfileApiError("413 Payload Too Large", "data import request exceeds the 12 MiB limit")
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ProfileApiError("400 Bad Request", "request body ended before Content-Length")
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProfileApiError("400 Bad Request", "request body must be valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ProfileApiError("400 Bad Request", "request body must be a JSON object")
    return payload


def _data_import_api(
    environ: dict[str, Any],
    start_response: Callable,
    *,
    manager: DataImportManager | None,
    service: GatewayService,
    operator_token: str | None,
    rate_limit_per_minute: int,
    request_times: dict[str, deque[float]],
    request_lock: threading.Lock,
) -> list[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")
    if manager is None:
        return _json_response(
            start_response, "503 Service Unavailable",
            {"error": "private research import storage is not configured"},
        )
    remote = environ.get("REMOTE_ADDR", "127.0.0.1")
    try:
        if not ipaddress.ip_address(remote).is_loopback:
            return _json_response(start_response, "403 Forbidden", {"error": "research import API is loopback-only"})
    except ValueError:
        return _json_response(start_response, "403 Forbidden", {"error": "research import API is loopback-only"})

    authorization = environ.get("HTTP_AUTHORIZATION", "")
    scheme, separator, supplied = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        supplied = ""
    if not supplied:
        return _json_response(
            start_response, "401 Unauthorized", {"error": "operator authorization required"},
            [("WWW-Authenticate", "Bearer")],
        )
    static_operator = bool(operator_token and hmac.compare_digest(supplied, operator_token))
    write_method = method in {"POST", "PUT", "PATCH", "DELETE"}
    if write_method and not service.is_session_token(supplied):
        return _json_response(
            start_response, "403 Forbidden",
            {"error": "session-bound operator token required for research import writes"},
        )
    if write_method:
        try:
            origin_present = _check_origin(environ)
            _require_session_csrf(service, supplied, environ, origin_present)
        except PermissionError:
            return _json_response(start_response, "403 Forbidden", {"error": "origin or CSRF validation failed"})

    purpose = "manage_profile" if write_method else "view_profile"
    auth_purpose = "view_operational_state" if static_operator else purpose
    try:
        principal = service.authenticate(
            supplied,
            role="operator",
            purpose=auth_purpose,
        )
    except PermissionError:
        return _json_response(start_response, "403 Forbidden", {"error": "research import authorization denied"})
    subject = service.rate_limit_subject(supplied)
    rate_keys = [remote]
    if subject.startswith("user:"):
        rate_keys.append(subject)
    now = time.monotonic()
    with request_lock:
        for rate_key in rate_keys:
            history = request_times.setdefault(rate_key, deque())
            while history and history[0] <= now - 60:
                history.popleft()
            history.append(now)
        if any(len(request_times[rate_key]) > rate_limit_per_minute for rate_key in rate_keys):
            return _json_response(start_response, "429 Too Many Requests", {"error": "research import rate limit exceeded"})

    parts = [part for part in path.split("/") if part]
    try:
        if parts == ["v1", "data-import", "detect"] and method == "POST":
            result = manager.detect(_read_data_import_json(environ))
            service.audit_writer.record(
                principal, action="research_import_detect", resource_type="research_import_source",
                resource_id=result["source_hash"], purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if parts == ["v1", "data-import", "preview"] and method == "POST":
            result = manager.preview(_read_data_import_json(environ))
            service.audit_writer.record(
                principal, action="research_import_preview", resource_type="research_import_session",
                resource_id=result["session_id"], purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "201 Created", result)

        if len(parts) == 4 and parts[:2] == ["v1", "data-import"] and parts[3] == "commit" and method == "POST":
            payload = _read_json_object(environ)
            if payload != {"confirm": True}:
                return _json_response(start_response, "400 Bad Request", {"error": "commit requires explicit confirm=true"})
            result = manager.commit(parts[2], confirm=True)
            service.audit_writer.record(
                principal, action="research_import_commit", resource_type="research_dataset",
                resource_id=result["dataset_id"], purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "201 Created", result)

        if parts == ["v1", "research-datasets"] and method == "GET":
            result = manager.list_datasets()
            result["can_write"] = "manage_profile" in principal.purposes
            service.audit_writer.record(
                principal, action="research_dataset_list", resource_type="research_dataset",
                resource_id="collection", purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if len(parts) == 3 and parts[:2] == ["v1", "research-datasets"] and method == "GET":
            result = manager.inspect(parts[2])
            result["can_write"] = "manage_profile" in principal.purposes
            service.audit_writer.record(
                principal, action="research_dataset_inspect", resource_type="research_dataset",
                resource_id=parts[2], purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)

        if len(parts) == 3 and parts[:2] == ["v1", "research-datasets"] and method == "DELETE":
            result = manager.delete(parts[2])
            service.audit_writer.record(
                principal, action="research_dataset_delete", resource_type="research_dataset",
                resource_id=parts[2], purpose=auth_purpose, outcome="accepted",
            )
            return _json_response(start_response, "200 OK", result)
    except ProfileApiError as exc:
        return _json_response(start_response, exc.status, {"error": str(exc)})
    except DataImportError as exc:
        response = {"error": str(exc)}
        response.update(exc.details)
        return _json_response(start_response, "400 Bad Request", response)
    except Exception:
        return _json_response(start_response, "500 Internal Server Error", {"error": "research import operation failed"})

    if parts[:2] in (["v1", "data-import"], ["v1", "research-datasets"]):
        return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
    return _json_response(start_response, "404 Not Found", {"error": "research import route not found"})


def create_app(
    service: GatewayService,
    *,
    rate_limit_per_minute: int = 60,
    profile_registry: ProfileRegistry | None = None,
    profile_operator_token: str | None = None,
    profile_native_resolver: str | None = None,
    device_registry: DeviceRegistry | None = None,
    trace_import_manager: TraceImportManager | None = None,
    data_import_manager: DataImportManager | None = None,
) -> Callable:
    if rate_limit_per_minute < 1:
        raise ValueError("rate_limit_per_minute must be positive")
    if profile_operator_token is not None and len(profile_operator_token) < 32:
        raise ValueError("profile operator token must contain at least 32 characters")
    gateway_app = create_gateway_app(service, rate_limit_per_minute=rate_limit_per_minute)
    request_times: dict[str, deque[float]] = {}
    request_lock = threading.Lock()

    def app(environ: dict[str, Any], start_response: Callable):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/")
        if path in {"/v1/demo/state", "/v1/demo/replay"}:
            remote = environ.get("REMOTE_ADDR", "127.0.0.1")
            try:
                loopback_request = ipaddress.ip_address(remote).is_loopback
            except ValueError:
                loopback_request = False
            if (
                method != "GET"
                or not loopback_request
                or os.environ.get("HELMET_DEMO_MODE") != "true"
                or not os.environ.get("GATEWAY_OPERATOR_TOKEN")
            ):
                return _json_response(
                    start_response, "404 Not Found", {"error": "demo route unavailable"},
                )
            demo_environ = dict(environ)
            demo_environ["PATH_INFO"] = (
                "/v1/devices/demo-helmet-01/state"
                if path == "/v1/demo/state"
                else "/v1/devices/demo-helmet-01/replay"
            )
            demo_environ["HTTP_AUTHORIZATION"] = (
                "Bearer " + os.environ["GATEWAY_OPERATOR_TOKEN"]
            )
            return gateway_app(demo_environ, start_response)
        if path == "/v1/hardware/catalog":
            if method != "GET":
                return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
            try:
                catalog = json.loads(HARDWARE_CATALOG.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                return _json_response(
                    start_response, "503 Service Unavailable",
                    {"error": "versioned hardware catalog is unavailable"},
                )
            if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
                return _json_response(
                    start_response, "503 Service Unavailable",
                    {"error": "versioned hardware catalog is invalid"},
                )
            return _json_response(start_response, "200 OK", catalog)
        if method == "GET" and path == "/location-view":
            try:
                content = LOCATION_VIEW_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "location view page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if path == "/v1/location-view/snapshot":
            if method != "GET":
                return _json_response(start_response, "405 Method Not Allowed", {"error": "method not allowed"})
            remote = environ.get("REMOTE_ADDR", "127.0.0.1")
            try:
                loopback_request = ipaddress.ip_address(remote).is_loopback
            except ValueError:
                loopback_request = False
            if not loopback_request:
                return _json_response(start_response, "403 Forbidden", {"error": "location view is loopback-only"})
            try:
                snapshot = load_demo_snapshot(LOCATION_VIEW_SNAPSHOT)
            except (OSError, ValueError, UnicodeError):
                return _json_response(start_response, "503 Service Unavailable", {"error": "location snapshot is unavailable or invalid"})
            return _json_response(start_response, "200 OK", snapshot)
        if method == "GET" and path == "/device-inventory":
            try:
                content = DEVICE_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "device inventory page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/device-diagnostics":
            try:
                content = DIAGNOSTICS_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "device diagnostics page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/telemetry-view":
            try:
                content = TELEMETRY_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "telemetry view page not found"},
                )
            try:
                central_origin = _central_api_origin()
            except ValueError as exc:
                return _json_response(
                    start_response, "503 Service Unavailable",
                    {"error": str(exc)},
                )
            content = content.replace(b"__CENTRAL_API_ORIGIN__", central_origin.encode("ascii"))
            page_headers = list(SECURITY_HEADERS)
            if central_origin:
                page_headers = [
                    (name, value.replace("connect-src 'self'", "connect-src 'self' " + central_origin)
                     if name == "Content-Security-Policy" else value)
                    for name, value in page_headers
                ]
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *page_headers,
            ])
            return [content]
        if method == "GET" and path == "/trace-import":
            try:
                content = TRACE_IMPORT_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "trace import page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/data-import":
            try:
                content = DATA_IMPORT_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "data import page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/profile-builder":
            try:
                content = PROFILE_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "profile builder page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/setup-wizard":
            try:
                content = SETUP_WIZARD_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "setup wizard page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path == "/profile-simulation":
            try:
                content = PROFILE_SIMULATION_TEMPLATE.read_bytes()
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "profile simulation page not found"},
                )
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(content))),
                *SECURITY_HEADERS,
            ])
            return [content]
        if method == "GET" and path in ASSETS:
            asset_path = ASSETS[path]
            try:
                content = asset_path.read_bytes()
                if path in {"/", "/index.html"} and os.environ.get("HELMET_DEMO_MODE") == "true":
                    content = content.replace(
                        b'<body data-default-locale="fa">',
                        b'<body data-default-locale="fa" data-demo-mode="true">',
                        1,
                    )
            except OSError:
                return _json_response(
                    start_response, "404 Not Found", {"error": "dashboard asset not found"},
                )
            content_type = mimetypes.guess_type(str(asset_path))[0] or "application/octet-stream"
            page_headers = list(SECURITY_HEADERS)
            if path in {"/responder/", "/responder/index.html"}:
                try:
                    central_origin = _central_api_origin()
                except ValueError as exc:
                    return _json_response(
                        start_response, "503 Service Unavailable",
                        {"error": str(exc)},
                    )
                page_headers = [
                    (name, value.replace("connect-src 'self'", "connect-src 'self' " + central_origin)
                     if name == "Content-Security-Policy" else value)
                    for name, value in page_headers
                ]
            start_response("200 OK", [
                ("Content-Type", content_type),
                ("Content-Length", str(len(content))),
                *page_headers,
            ])
            return [content]
        if path.startswith("/v1/data-import") or path.startswith("/v1/research-datasets"):
            return _data_import_api(
                environ, start_response,
                manager=data_import_manager,
                service=service,
                operator_token=profile_operator_token,
                rate_limit_per_minute=rate_limit_per_minute,
                request_times=request_times,
                request_lock=request_lock,
            )
        if path.startswith("/v1/trace-import") or path.startswith("/v1/trace-packages"):
            return _trace_import_api(
                environ, start_response,
                manager=trace_import_manager,
                service=service,
                operator_token=profile_operator_token,
                rate_limit_per_minute=rate_limit_per_minute,
                request_times=request_times,
                request_lock=request_lock,
            )
        device_inventory_path = path == "/v1/devices" or re.fullmatch(
            r"/v1/devices/[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:/(?:profile-binding|decommission|diagnostics))?",
            path,
        ) is not None
        if device_inventory_path:
            return _device_api(
                environ, start_response,
                registry=device_registry,
                profile_registry=profile_registry,
                service=service,
                rate_limit_per_minute=rate_limit_per_minute,
                request_times=request_times,
                request_lock=request_lock,
            )
        if (
            path == "/v1/profiles"
            or path.startswith("/v1/profiles/")
            or path == "/v1/profile-simulation/catalog"
            or path.startswith("/v1/profile-simulation/")
        ):
            return _profile_api(
                environ, start_response,
                registry=profile_registry,
                service=service,
                operator_token=profile_operator_token,
                rate_limit_per_minute=rate_limit_per_minute,
                request_times=request_times,
                request_lock=request_lock,
                profile_native_resolver=profile_native_resolver,
            )
        return gateway_app(environ, start_response)

    def structured_app(environ: dict[str, Any], start_response: Callable):
        trace = extract_trace_context({"traceparent": environ.get("HTTP_TRACEPARENT")})
        trace_id = trace.context.trace_id if trace.context is not None else None
        with bind_log_context(
            correlation_id=trace_id,
            trace_id=trace_id,
            origin="dashboard",
        ):
            response_status: dict[str, int] = {}

            def capture_start_response(status: str, headers: list[tuple[str, str]], exc_info=None):
                try:
                    response_status["status_code"] = int(status.split(" ", 1)[0])
                except (TypeError, ValueError):
                    response_status["status_code"] = 500
                if exc_info is None:
                    return start_response(status, headers)
                return start_response(status, headers, exc_info)

            result = app(environ, capture_start_response)
            status_code = response_status.get("status_code", 500)
            request_path = str(environ.get("PATH_INFO", ""))
            if request_path.startswith("/v1/") or request_path in {
                "/", "/device-inventory", "/device-diagnostics", "/location-view", "/responder/",
            }:
                log_event(
                    logging.getLogger(__name__), logging.INFO if status_code < 500 else logging.WARNING,
                    service="dashboard", component="dashboard.server",
                    event="api.request.completed" if request_path.startswith("/v1/") else "web.request.completed",
                    message="Dashboard request completed",
                    attributes={
                        "operation": "http_request",
                        "outcome": "completed" if status_code < 500 else "error",
                        "status_code": status_code,
                    },
                    origin="dashboard",
                )
            return result

    return structured_app


def service_from_environment() -> GatewayService:
    tenant = os.environ.get("GATEWAY_TENANT_ID", "").strip()
    device = os.environ.get("GATEWAY_DEVICE_TOKEN", "")
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    privacy = os.environ.get("GATEWAY_PRIVACY_TOKEN", "")
    identity_admin = os.environ.get("GATEWAY_IDENTITY_ADMIN_TOKEN", "")
    device_ids = frozenset(
        item.strip() for item in os.environ.get("GATEWAY_DEVICE_IDS", "").split(",") if item.strip()
    )
    profile_ids = frozenset(
        item.strip() for item in os.environ.get("GATEWAY_PROFILE_IDS", "").split(",") if item.strip()
    )
    ttl = os.environ.get("GATEWAY_METADATA_TTL_SECONDS", "")
    tombstone_ttl = os.environ.get("GATEWAY_TOMBSTONE_TTL_SECONDS", "")
    if not all((tenant, ttl, tombstone_ttl)):
        raise SystemExit("configure tenant and finite event and tombstone TTLs")
    try:
        retention = int(ttl)
        tombstone_retention = int(tombstone_ttl)
        audit_retention = int(os.environ.get("GATEWAY_AUDIT_TTL_SECONDS", ttl))
        session_ttl = int(os.environ.get("GATEWAY_SESSION_TTL_SECONDS", "900"))
    except ValueError as exc:
        raise SystemExit("gateway TTLs must be positive integers") from exc
    if retention <= 0 or tombstone_retention < retention or audit_retention <= 0:
        raise SystemExit("tombstone TTL must be at least event TTL; audit TTL must be positive")
    if not 60 <= session_ttl <= 86_400:
        raise SystemExit("GATEWAY_SESSION_TTL_SECONDS must be between 60 and 86400")
    static_tokens_present = any((device, operator, privacy))
    if static_tokens_present and not device_ids:
        raise SystemExit("GATEWAY_DEVICE_IDS is required when static role tokens are configured")
    if static_tokens_present and not identity_admin and not all((device, operator, privacy)):
        raise SystemExit("without an identity-admin token, configure all three local role tokens")
    if not static_tokens_present and not identity_admin:
        raise SystemExit("configure local role tokens or GATEWAY_IDENTITY_ADMIN_TOKEN")
    static_tokens = [value for value in (device, operator, privacy) if value]
    if len(set(static_tokens)) != len(static_tokens):
        raise SystemExit("device, operator, and privacy tokens must be distinct")
    if any(len(token) < 32 for token in static_tokens):
        raise SystemExit("each configured role token must contain at least 32 characters")
    if identity_admin and (
        len(identity_admin) < 32 or identity_admin in static_tokens
    ):
        raise SystemExit("identity-admin token must be at least 32 characters and distinct")
    store = SQLiteStore(
        os.environ.get("GATEWAY_DB_PATH", "gateway-data.sqlite3"),
        retention_seconds=retention,
        tombstone_retention_seconds=tombstone_retention,
        audit_retention_seconds=audit_retention,
    )
    stale_raw = os.environ.get("GATEWAY_STALE_AFTER_SECONDS", "")
    if stale_raw and (not stale_raw.isdigit() or int(stale_raw) <= 0):
        raise SystemExit("GATEWAY_STALE_AFTER_SECONDS must be positive when supplied")
    tokens: dict[str, Principal] = {}
    if device:
        tokens[device] = Principal(
            tenant, "device", frozenset({"operational_telemetry"}), device_ids, profile_ids
        )
    if operator:
        tokens[operator] = Principal(
            tenant, "operator",
            frozenset({"view_operational_state", "replay_operational_state", "view_device_inventory", "view_device_diagnostics"}), device_ids,
        )
    if privacy:
        tokens[privacy] = Principal(
            tenant, "privacy_operator", frozenset({"delete_operational_metadata"}), device_ids,
        )
    if identity_admin:
        tokens[identity_admin] = Principal(
            tenant, "identity_admin", frozenset({"manage_identities"}), frozenset()
        )
    identity_manager = IdentityManager(store, session_ttl_seconds=session_ttl)
    return GatewayService(
        store,
        tokens,
        stale_after_seconds=int(stale_raw) if stale_raw else None,
        identity_manager=identity_manager,
    )


def serve(
    service: GatewayService,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    rate_limit_per_minute: int = 60,
    profile_registry: ProfileRegistry | None = None,
    profile_operator_token: str | None = None,
    profile_native_resolver: str | None = None,
    device_registry: DeviceRegistry | None = None,
    trace_import_manager: TraceImportManager | None = None,
    data_import_manager: DataImportManager | None = None,
) -> None:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("dashboard server must bind to a loopback IP") from exc
    container_listener = os.environ.get("HELMET_CONTAINER_MODE") == "true" and host == "0.0.0.0"
    if not loopback and not container_listener:
        raise ValueError("dashboard server is loopback-only; remote TLS is not configured")
    with make_server(
        host, port,
        create_app(
            service,
            rate_limit_per_minute=rate_limit_per_minute,
            profile_registry=profile_registry,
            profile_operator_token=profile_operator_token,
            profile_native_resolver=profile_native_resolver,
            device_registry=device_registry,
            trace_import_manager=trace_import_manager,
            data_import_manager=data_import_manager,
        ),
    ) as server:
        previous_sigterm = None
        if container_listener:
            def terminate(_signum: int, _frame: Any) -> None:
                raise SystemExit(0)
            previous_sigterm = signal.signal(signal.SIGTERM, terminate)
        try:
            server.serve_forever()
        finally:
            if previous_sigterm is not None:
                signal.signal(signal.SIGTERM, previous_sigterm)


def main() -> None:
    service = service_from_environment()
    operator = os.environ.get("GATEWAY_OPERATOR_TOKEN", "")
    if operator and len(operator) < 32:
        raise SystemExit("GATEWAY_OPERATOR_TOKEN must contain at least 32 characters")
    default_profile_db = Path.home() / ".health-monitoring-helmet" / "profile-registry.sqlite3"
    profile_db = Path(os.environ.get("GATEWAY_PROFILE_DB_PATH", str(default_profile_db))).expanduser()
    profile_db.parent.mkdir(parents=True, exist_ok=True)
    registry = ProfileRegistry(profile_db)
    default_device_db = Path.home() / ".health-monitoring-helmet" / "device-registry.sqlite3"
    device_db = Path(os.environ.get("GATEWAY_DEVICE_DB_PATH", str(default_device_db))).expanduser()
    device_db.parent.mkdir(parents=True, exist_ok=True)
    location_enabled = os.environ.get("GATEWAY_DEVICE_LOCATION_ENABLED", "").lower() == "true"
    device_registry = DeviceRegistry(device_db, allow_location=location_enabled)
    default_trace_root = Path.home() / ".health-monitoring-helmet" / "trace-import"
    trace_root = Path(os.environ.get("HELMET_TRACE_IMPORT_ROOT", str(default_trace_root))).expanduser()
    trace_import_manager = TraceImportManager(trace_root)
    default_data_import_root = Path.home() / ".health-monitoring-helmet" / "research-imports"
    data_import_root = Path(os.environ.get("HELMET_DATA_IMPORT_ROOT", str(default_data_import_root))).expanduser()
    data_import_manager = DataImportManager(data_import_root)
    rate_limit = int(os.environ.get("GATEWAY_RATE_LIMIT_PER_MINUTE", "60"))
    serve(
        service,
        host=os.environ.get("GATEWAY_HOST", "127.0.0.1"),
        port=int(os.environ.get("GATEWAY_PORT", "8765")),
        rate_limit_per_minute=rate_limit,
        profile_registry=registry,
        profile_operator_token=operator or None,
        profile_native_resolver=os.environ.get("HELMET_NATIVE_RESOLVER_BIN") or None,
        device_registry=device_registry,
        trace_import_manager=trace_import_manager,
        data_import_manager=data_import_manager,
    )


if __name__ == "__main__":
    main()
