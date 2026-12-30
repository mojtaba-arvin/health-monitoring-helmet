from __future__ import annotations

import unittest
from pathlib import Path
from datetime import date, datetime, timezone

from api.cursors import CursorError, CursorExpiredError, decode_cursor, encode_cursor
from api.contracts import ROUTES, SCHEMAS
from api.versioning import (
    API_PREFIX,
    API_VERSION,
    DEPRECATION_EPOCH,
    LEGACY_PREFIX,
    SUNSET_DATE,
    resolve_public_route,
)
from tools.openapi.generate import build_spec, render_spec


class ApiContractTests(unittest.TestCase):
    def test_all_public_routes_have_canonical_versioned_paths(self):
        self.assertTrue(ROUTES)
        for route in ROUTES:
            with self.subTest(service=route.service, path=route.path):
                self.assertTrue(route.path.startswith(LEGACY_PREFIX + "/"))
                self.assertTrue(route.canonical_path.startswith(API_PREFIX + "/"))
                self.assertIn(route.service, {"gateway", "central"})
                self.assertEqual(route.method, route.method.upper())

    def test_openapi_is_generated_from_runtime_contracts_and_validated(self):
        for service in ("gateway", "central"):
            spec = build_spec(service)
            self.assertEqual(spec["openapi"], "3.1.0")
            self.assertEqual(spec["jsonSchemaDialect"], "https://json-schema.org/draft/2020-12/schema")
            operation_ids = []
            for path, methods in spec["paths"].items():
                self.assertTrue(path.startswith(API_PREFIX + "/"))
                for method, operation in methods.items():
                    operation_ids.append(operation["operationId"])
                    for response in operation["responses"].values():
                        for media in response.get("content", {}).values():
                            schema = media.get("schema", {})
                            ref = schema.get("$ref")
                            if ref:
                                self.assertIn(ref.removeprefix("#/components/schemas/"), spec["components"]["schemas"])
                    request_schema = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
                    ref = request_schema.get("$ref")
                    if ref:
                        self.assertIn(ref.removeprefix("#/components/schemas/"), spec["components"]["schemas"])
            self.assertEqual(len(operation_ids), len(set(operation_ids)))
            expected_schemas = set(SCHEMAS) | ({"TraceContextReference"} if service == "central" else set())
            self.assertEqual(set(spec["components"]["schemas"]), expected_schemas)

    def test_openapi_output_is_deterministic(self):
        self.assertEqual(render_spec("gateway"), render_spec("gateway"))
        self.assertEqual(render_spec("central"), render_spec("central"))

    def test_nonrepeatable_operations_require_idempotency_keys(self):
        required = {route.operation_id for route in ROUTES if route.idempotency_required}
        self.assertEqual(required, {"rotateSession", "provisionUser", "transitionIncident", "createWorkerSupportRequest", "createWorkerErasureRequest", "replayDeadLetterNotification", "replayGatewayDeadLetter"})
        create_session = next(route for route in ROUTES if route.operation_id == "createSession")
        self.assertFalse(create_session.idempotency_required)

    def test_cursor_and_idempotency_requirements_are_exposed(self):
        for route in ROUTES:
            operation = build_spec(route.service)["paths"][route.canonical_path][route.method.lower()]
            parameter_names = {item["name"] for item in operation.get("parameters", [])}
            if route.pagination:
                self.assertTrue({"cursor", "limit"} <= parameter_names)
            if route.idempotency_required:
                self.assertIn("Idempotency-Key", parameter_names)
                key = next(item for item in operation["parameters"] if item["name"] == "Idempotency-Key")
                self.assertTrue(key["required"])

    def test_idempotency_header_bounds_match_route_metadata(self):
        for route in ROUTES:
            if not route.idempotency_required:
                continue
            operation = build_spec(route.service)["paths"][route.canonical_path][route.method.lower()]
            header = next(
                item for item in operation["parameters"]
                if item["in"] == "header" and item["name"] == "Idempotency-Key"
            )
            self.assertTrue(header["required"])
            self.assertEqual(header["schema"]["minLength"], route.idempotency_key_min_length)
            self.assertEqual(header["schema"]["maxLength"], 128)

    def test_every_paginated_route_returns_a_next_cursor_field(self):
        for route in ROUTES:
            if not route.pagination:
                continue
            with self.subTest(operation=route.operation_id):
                response_schema = SCHEMAS[route.response_schema]
                self.assertIn("next_cursor", response_schema.get("properties", {}))

    def test_cursor_tokens_are_opaque_scope_bound_and_snapshot_stable(self):
        token = encode_cursor("device:tenant-a:device-a", after=7, snapshot=20)
        self.assertNotIn("device", token)
        self.assertEqual(
            decode_cursor(token, "device:tenant-a:device-a", current_snapshot=24),
            (7, 20),
        )
        with self.assertRaises(CursorError):
            decode_cursor(token, "device:tenant-b:device-a", current_snapshot=24)
        with self.assertRaises(CursorExpiredError):
            decode_cursor(token, "device:tenant-a:device-a", current_snapshot=6)
        with self.assertRaises(CursorError):
            decode_cursor("not-a-cursor", "device:tenant-a:device-a", current_snapshot=24)
        fleet_token = encode_cursor("fleet:tenant-a:site-a", after="device-9", snapshot=31)
        self.assertEqual(
            decode_cursor(
                fleet_token, "fleet:tenant-a:site-a", current_snapshot=35, default_after=""
            ),
            ("device-9", 31),
        )

    def test_checked_in_openapi_artifacts_match_runtime_contracts(self):
        root = Path(__file__).resolve().parents[1]
        for service in ("gateway", "central"):
            artifact = root / "schemas" / "api" / f"{service}-openapi-3.1.json"
            self.assertTrue(artifact.is_file())
            self.assertEqual(artifact.read_text(encoding="utf-8"), render_spec(service))

    def test_legacy_route_emits_sunset_and_migration_metadata(self):
        legacy = resolve_public_route("central", "POST", "/v1/worker/privacy-preferences")
        self.assertIsNotNone(legacy)
        headers = dict(legacy.response_headers)
        self.assertEqual(headers["X-API-Version"], API_VERSION)
        self.assertEqual(headers["Deprecation"], f"@{DEPRECATION_EPOCH}")
        self.assertEqual(headers["Sunset"], "Tue, 22 Jun 2027 00:00:00 GMT")
        self.assertIn("/api/v1/worker/privacy-preferences", headers["Link"])
        self.assertEqual(headers["X-API-Migration"], "PUT /api/v1/worker/privacy-preferences")

    def test_canonical_route_is_not_marked_deprecated(self):
        canonical = resolve_public_route("central", "PUT", "/api/v1/worker/privacy-preferences")
        self.assertIsNotNone(canonical)
        self.assertFalse(canonical.legacy_path)
        self.assertNotIn("Deprecation", dict(canonical.response_headers))
        self.assertNotIn("Sunset", dict(canonical.response_headers))

    def test_path_parameters_are_matched_without_accepting_extra_segments(self):
        route = resolve_public_route("gateway", "GET", "/api/v1/devices/device-42/state")
        self.assertIsNotNone(route)
        self.assertEqual(route.contract.operation_id, "readDeviceState")
        self.assertIsNone(resolve_public_route("gateway", "GET", "/api/v1/devices/device-42/state/extra"))

    def test_unknown_paths_and_wrong_methods_are_not_public_contracts(self):
        self.assertIsNone(resolve_public_route("gateway", "GET", "/api/v2/devices"))
        self.assertIsNone(resolve_public_route("gateway", "PATCH", "/api/v1/devices/device-42/state"))

    def test_deprecation_window_is_at_least_six_calendar_months(self):
        start = datetime.fromtimestamp(DEPRECATION_EPOCH, tz=timezone.utc).date()
        sunset = date.fromisoformat(SUNSET_DATE)
        month_delta = (sunset.year - start.year) * 12 + sunset.month - start.month
        self.assertGreaterEqual(month_delta, 6)


if __name__ == "__main__":
    unittest.main()
