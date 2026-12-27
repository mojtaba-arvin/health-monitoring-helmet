from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from dashboard.server import create_app
from gateway.identity import IdentityManager
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

OPERATOR_TOKEN = "first-run-setup-operator-token-0123456789abcdef"
TENANT = "first-run-setup-test"


class FirstRunSetupRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="helmet-first-run-setup-")
        root = Path(self.temporary.name)
        store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
        )
        identity = IdentityManager(store, session_ttl_seconds=900, password_iterations=100_000)
        service = GatewayService(
            store,
            {
                OPERATOR_TOKEN: Principal(
                    TENANT,
                    "operator",
                    frozenset({"view_operational_state", "replay_operational_state"}),
                    frozenset({"helmet-01"}),
                )
            },
            identity_manager=identity,
        )
        self.app = create_app(
            service,
            profile_registry=ProfileRegistry(root / "profiles.sqlite3"),
            profile_operator_token=OPERATOR_TOKEN,
            profile_native_resolver="fake-native-resolver",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def request(self, path: str, *, token: str | None = None) -> tuple[int, bytes, dict[str, str]]:
        environ: dict[str, Any] = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "8765",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(b""),
            "wsgi.errors": io.StringIO(),
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "CONTENT_LENGTH": "0",
            "CONTENT_TYPE": "",
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_HOST": "localhost:8765",
        }
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        captured: dict[str, Any] = {}

        def start_response(status: str, headers: list[tuple[str, str]]) -> None:
            captured["status"] = int(status.split(" ", 1)[0])
            captured["headers"] = dict(headers)

        body = b"".join(self.app(environ, start_response))
        return captured["status"], body, captured["headers"]

    def test_setup_wizard_page_and_assets_use_dashboard_security_headers(self) -> None:
        status, body, headers = self.request("/setup-wizard")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('id="locale-selector"', html)
        self.assertIn('id="main-content"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("/accessibility.js", html)
        self.assertIn("/accessibility.css", html)
        self.assertIn("setup.page.title", html)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")

        for path, content_type in (
            ("/setup_wizard.js", "javascript"),
            ("/setup_wizard.css", "text/css"),
            ("/accessibility.js", "javascript"),
            ("/accessibility.css", "text/css"),
            ("/i18n/en.json", "application/json"),
            ("/i18n/fa.json", "application/json"),
        ):
            with self.subTest(path=path):
                asset_status, asset, asset_headers = self.request(path)
                self.assertEqual(asset_status, 200)
                self.assertTrue(asset)
                self.assertIn(content_type, asset_headers["Content-Type"])
                self.assertEqual(asset_headers["Cache-Control"], "no-store")
                self.assertIn("default-src 'self'", asset_headers["Content-Security-Policy"])

    def test_catalog_and_setup_api_require_operator_authorization(self) -> None:
        status, _body, _headers = self.request("/v1/profile-simulation/catalog")
        self.assertEqual(status, 401)

    def test_locale_catalogs_cover_first_run_flow_in_english_and_persian(self) -> None:
        root = Path(__file__).resolve().parents[1]
        english = json.loads((root / "dashboard/i18n/en.json").read_text(encoding="utf-8"))
        persian = json.loads((root / "dashboard/i18n/fa.json").read_text(encoding="utf-8"))
        for key in (
            "setup.page.title",
            "setup.site.title",
            "setup.profile.title",
            "setup.connection.title",
            "setup.start.title",
            "setup.real_device.unverified",
        ):
            self.assertIn(key, english["strings"])
            self.assertIn(key, persian["strings"])
        self.assertEqual(english["direction"], "ltr")
        self.assertEqual(persian["direction"], "rtl")

    def test_site_reference_is_client_memory_only_and_credentials_are_not_persisted(self) -> None:
        root = Path(__file__).resolve().parents[1]
        script = (root / "dashboard/setup_wizard/setup_wizard.js").read_text(encoding="utf-8")
        self.assertIn("CLIENT_MEMORY_ONLY_METADATA", (root / "dashboard/server.py").read_text(encoding="utf-8"))
        self.assertIn('window.addEventListener("pagehide"', script)
        self.assertIn('tokenInput.value = ""', script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("site_reference", script)


if __name__ == "__main__":
    unittest.main()
