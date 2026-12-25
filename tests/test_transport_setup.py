from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_dashboard_profile_builder import (
    DashboardProfileBuilderTests,
    make_profile,
)

ROOT = Path(__file__).resolve().parents[1]
TRANSPORT_EXTENSION = "org.health-monitoring-helmet.transport.v1"


def policy() -> dict[str, object]:
    return {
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
    }


class TransportSetupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.harness = DashboardProfileBuilderTests()
        self.harness.setUp()
        self.addCleanup(self.harness.tearDown)

    def request(self, *args, **kwargs):
        return self.harness.request(*args, **kwargs)

    def json_body(self, body: bytes):
        return self.harness.json_body(body)

    def create_profile(self, profile_id: str, supported: list[str] | None = None):
        profile = make_profile(profile_id)
        if supported is not None:
            profile["extensions"] = {
                TRANSPORT_EXTENSION: {
                    "schema_version": 1,
                    "supported_transports": supported,
                    "policy": policy(),
                }
            }
        status, _headers, body = self.request(
            "/v1/profiles",
            method="POST",
            payload=profile,
        )
        self.assertEqual(status, 201, body.decode("utf-8"))
        return self.json_body(body)

    def test_setup_wizard_defaults_to_auto_detect(self) -> None:
        html = (ROOT / "dashboard" / "templates" / "profile_builder.html").read_text(encoding="utf-8")
        mode = html.split('data-transport-mode', 1)[1].split("</select>", 1)[0]
        self.assertLess(mode.index('value="auto"'), mode.index('value="manual"'))
        self.assertIn('data-i18n="transport.preview.auto"', html)
        self.assertIn('data-i18n="transport.preview.manual"', html)

    def test_manual_selection_rejects_profile_incompatible_provider(self) -> None:
        source = (ROOT / "crates" / "helmet-py" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn("manual_selection_never_falls_back_to_another_compatible_provider", source)
        self.assertIn('profile_compatible[transport_index(kind)] &= kind == selected;', source)
        self.assertIn('RejectionReason::ProfileIncompatible', source)

    def test_selected_transport_and_reason_are_visible(self) -> None:
        html = (ROOT / "dashboard" / "templates" / "profile_builder.html").read_text(encoding="utf-8")
        component = (ROOT / "dashboard" / "transport_setup" / "transport_setup.js").read_text(encoding="utf-8")
        self.assertIn('data-transport-result', html)
        self.assertIn('data-transport-status', html)
        self.assertIn('result.selected.transport', component)
        self.assertIn('result.reason_code', component)
        self.assertIn('rejected_alternatives', component)

    def test_auto_switch_notice_is_accessible_and_localized(self) -> None:
        for path in (
            ROOT / "dashboard" / "templates" / "profile_builder.html",
            ROOT / "dashboard" / "templates" / "device_diagnostics.html",
        ):
            html = path.read_text(encoding="utf-8")
            self.assertIn('role="status"', html)
            self.assertIn('aria-live="polite"', html)
        component = (ROOT / "dashboard" / "transport_setup" / "transport_setup.js").read_text(encoding="utf-8")
        self.assertIn("transport.preview.auto_switch", component)
        self.assertIn("helmet:locale-changed", component)
        english = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
        persian = json.loads((ROOT / "dashboard" / "i18n" / "fa.json").read_text(encoding="utf-8"))
        key = "transport.preview.auto_switch"
        self.assertIn(key, english["strings"])
        self.assertIn(key, persian["strings"])
        self.assertNotEqual(english["strings"][key], persian["strings"][key])

    def test_simulated_link_never_displays_as_real_hardware(self) -> None:
        source = (ROOT / "crates" / "helmet-py" / "src" / "main.rs").read_text(encoding="utf-8")
        component = (ROOT / "dashboard" / "transport_setup" / "transport_setup.js").read_text(encoding="utf-8")
        docs = (ROOT / "docs" / "architecture" / "transport-selection-preview.md").read_text(encoding="utf-8")
        self.assertIn("SOFTWARE_SIMULATION_ONLY", source)
        self.assertIn("NOT_ESTABLISHED", source)
        self.assertIn("NOT_PERFORMED", source)
        self.assertIn("no hardware was switched", component)
        self.assertIn("not measured performance", docs)

    def test_profile_extension_is_authoritative_and_versioned(self) -> None:
        builder = (ROOT / "dashboard" / "profile_builder.js").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn(TRANSPORT_EXTENSION, builder)
        self.assertIn(TRANSPORT_EXTENSION, server)
        self.assertIn("TRANSPORT_PROFILE_EXTENSION_MISSING", server)
        self.assertIn("supported_transports", server)

    def test_authenticated_preview_uses_saved_profile_extension(self) -> None:
        self.create_profile("transport-preview-01", ["ble", "wifi"])
        fake_result = {
            "schema_version": 1,
            "selector_version": "1.0.0",
            "status": "selected",
            "scope": "SOFTWARE_SIMULATION_ONLY",
            "mode": "auto",
            "requested_transport": None,
            "profile_compatibility": ["ble", "wifi"],
            "policy_version": 1,
            "reason_code": "configured_priority",
            "selected": {
                "transport": "ble",
                "quality_percent": 87,
                "confidence_percent": 82,
                "latency_ms": 18,
                "bandwidth_kbps": 256,
                "evidence_scope": "SOFTWARE_SIMULATION_ONLY",
            },
            "rejected_alternatives": [],
            "provider_statuses": [{}, {}, {}, {}],
            "physical_support": "NOT_ESTABLISHED",
            "hardware_activation": "NOT_PERFORMED",
            "native_selector_invoked": True,
        }
        with patch(
            "dashboard.server._run_native_transport_selector",
            return_value=("200 OK", fake_result),
        ) as native_selector:
            status, _headers, body = self.request(
                "/v1/profiles/transport-preview-01/transport-selection-preview",
                method="POST",
                payload={"mode": "auto", "requested_transport": None},
            )
        self.assertEqual(status, 200, body.decode("utf-8"))
        result = self.json_body(body)
        self.assertEqual(result["selected"]["transport"], "ble")
        kwargs = native_selector.call_args.kwargs
        self.assertEqual(kwargs["mode"], "auto")
        self.assertEqual(
            kwargs["profile"]["extensions"][TRANSPORT_EXTENSION]["supported_transports"],
            ["ble", "wifi"],
        )

    def test_missing_profile_extension_fails_closed_before_native_invocation(self) -> None:
        self.create_profile("transport-no-extension")
        with patch("dashboard.server._run_native_transport_selector") as native_selector:
            status, _headers, body = self.request(
                "/v1/profiles/transport-no-extension/transport-selection-preview",
                method="POST",
                payload={"mode": "auto", "requested_transport": None},
            )
        self.assertEqual(status, 422)
        self.assertEqual(self.json_body(body)["code"], "TRANSPORT_PROFILE_EXTENSION_MISSING")
        native_selector.assert_not_called()

    def test_manual_preview_requires_an_explicit_supported_identifier(self) -> None:
        self.create_profile("transport-manual-01", ["ble"])
        status, _headers, body = self.request(
            "/v1/profiles/transport-manual-01/transport-selection-preview",
            method="POST",
            payload={"mode": "manual", "requested_transport": None},
        )
        self.assertEqual(status, 400)
        self.assertIn("manual mode requires", self.json_body(body)["error"])

    def test_profile_preview_requires_profile_view_authorization(self) -> None:
        self.create_profile("transport-auth-01", ["ble"])
        status, _headers, _body = self.request(
            "/v1/profiles/transport-auth-01/transport-selection-preview",
            method="POST",
            token=None,
            payload={"mode": "auto", "requested_transport": None},
        )
        self.assertEqual(status, 401)

    def test_advanced_diagnostics_uses_separate_profile_view_token(self) -> None:
        html = (ROOT / "dashboard" / "templates" / "device_diagnostics.html").read_text(encoding="utf-8")
        script = (ROOT / "dashboard" / "diagnostics.js").read_text(encoding="utf-8")
        self.assertIn('id="transport-profile-token"', html)
        self.assertIn("view_profile scope", html)
        self.assertIn('Authorization: "Bearer " + token', script)
        self.assertIn("/transport-selection-preview", script)

    def test_transport_component_assets_are_served(self) -> None:
        for path in (
            "/transport_setup.js",
            "/transport_setup.css",
        ):
            status, _headers, body = self.request(path, token=None)
            self.assertEqual(status, 200, path)
            self.assertTrue(body)


if __name__ == "__main__":
    unittest.main()
