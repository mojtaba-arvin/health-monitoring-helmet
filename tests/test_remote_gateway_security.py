from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from gateway.deployment import (
    RemoteDeploymentConfig,
    create_remote_app,
    remote_config_from_environment,
)
from gateway.http import _check_origin, serve
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore
from gateway.transport_tls import TlsServerConfig


class RemoteGatewaySecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.cert = root / "server.pem"
        self.key = root / "server.key"
        self.ca = root / "proxy-ca.pem"
        for path in (self.cert, self.key, self.ca):
            path.write_text("test-only-placeholder", encoding="ascii")
        self.tls = TlsServerConfig(self.cert, self.key)
        self.config = RemoteDeploymentConfig(
            bind_host="0.0.0.0",
            port=9443,
            tls=self.tls,
            allowed_hosts=("gateway.example.test:9443",),
            allowed_origins=("https://gateway.example.test:9443",),
            exposure_acknowledged=True,
        )

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, config, environ):
        captured = {}
        app = create_remote_app(
            lambda env, start: (captured.update(env=env), start("200 OK", []), [b"ok"])[2],
            config,
        )
        result = app(environ, lambda status, headers: captured.update(status=status, headers=headers))
        return captured, b"".join(result)

    def test_remote_mode_requires_tls_and_explicit_exposure(self):
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "0.0.0.0", 9443, self.tls,
                ("gateway.example.test:9443",),
                ("https://gateway.example.test:9443",),
                exposure_acknowledged=False,
            )
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "0.0.0.0", 9443, None,
                ("gateway.example.test:9443",),
                ("https://gateway.example.test:9443",),
                exposure_acknowledged=True,
            )
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "0.0.0.0", 9443, self.tls,
                ("gateway.example.test:9443",),
                ("http://gateway.example.test:9443",),
                exposure_acknowledged=True,
            )
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "127.0.0.1", 9443, self.tls,
                ("gateway.example.test:9443",),
                ("https://gateway.example.test:9443",),
                exposure_acknowledged=True,
            )
        with self.assertRaises(ValueError):
            TlsServerConfig(self.cert, self.key, require_client_certificate=True)

    def test_remote_profile_rejects_wildcards_and_overbroad_proxy_networks(self):
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "0.0.0.0", 9443, self.tls,
                ("*",),
                ("https://*",),
                exposure_acknowledged=True,
            )
        proxy_tls = TlsServerConfig(
            self.cert, self.key, self.ca, require_client_certificate=True
        )
        with self.assertRaises(ValueError):
            RemoteDeploymentConfig(
                "127.0.0.1", 9443, proxy_tls,
                ("gateway.example.test:9443",),
                ("https://gateway.example.test:9443",),
                trusted_proxy_cidrs=("0.0.0.0/0",),
                exposure_acknowledged=True,
            )

    def test_direct_remote_requests_are_host_bound_and_forwarded_headers_rejected(self):
        env = {
            "REMOTE_ADDR": "198.51.100.24",
            "HTTP_HOST": "gateway.example.test:9443",
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/healthz",
            "wsgi.url_scheme": "https",
        }
        captured, body = self.invoke(self.config, dict(env))
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(captured["env"]["REMOTE_ADDR"], "127.0.0.1")
        self.assertEqual(captured["env"]["gateway.client_ip"], "198.51.100.24")
        self.assertEqual(captured["env"]["wsgi.url_scheme"], "https")
        self.assertEqual(body, b"ok")

        spoofed = dict(env, HTTP_X_FORWARDED_FOR="203.0.113.8")
        rejected, _ = self.invoke(self.config, spoofed)
        self.assertEqual(rejected["status"], "403 Forbidden")

        wrong_host = dict(env, HTTP_HOST="attacker.example")
        rejected, _ = self.invoke(self.config, wrong_host)
        self.assertEqual(rejected["status"], "403 Forbidden")

    def test_proxy_and_origin_trust_fail_closed(self):
        proxy_tls = TlsServerConfig(
            self.cert, self.key, self.ca, require_client_certificate=True
        )
        proxy_config = RemoteDeploymentConfig(
            bind_host="127.0.0.1",
            port=9443,
            tls=proxy_tls,
            allowed_hosts=("gateway.example.test:9443",),
            allowed_origins=("https://gateway.example.test:9443",),
            trusted_proxy_cidrs=("127.0.0.1/32",),
            exposure_acknowledged=True,
        )
        base = {
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_HOST": "127.0.0.1:9443",
            "HTTP_X_FORWARDED_FOR": "203.0.113.8",
            "HTTP_X_FORWARDED_PROTO": "https",
            "HTTP_X_FORWARDED_HOST": "gateway.example.test:9443",
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/healthz",
        }
        accepted, _ = self.invoke(proxy_config, dict(base))
        self.assertEqual(accepted["status"], "200 OK")
        self.assertEqual(accepted["env"]["gateway.client_ip"], "203.0.113.8")

        untrusted = dict(base, REMOTE_ADDR="198.51.100.4")
        rejected, _ = self.invoke(proxy_config, untrusted)
        self.assertEqual(rejected["status"], "403 Forbidden")

        incomplete = dict(base)
        incomplete.pop("HTTP_X_FORWARDED_PROTO")
        rejected, _ = self.invoke(proxy_config, incomplete)
        self.assertEqual(rejected["status"], "403 Forbidden")

        bad_proto = dict(base, HTTP_X_FORWARDED_PROTO="http")
        rejected, _ = self.invoke(proxy_config, bad_proto)
        self.assertEqual(rejected["status"], "403 Forbidden")

        bad_origin = dict(base, HTTP_ORIGIN="https://evil.example")
        accepted, _ = self.invoke(proxy_config, bad_origin)
        self.assertEqual(accepted["status"], "200 OK")
        with self.assertRaises(PermissionError):
            _check_origin(accepted["env"])

        accepted["env"]["HTTP_ORIGIN"] = "https://gateway.example.test:9443"
        self.assertTrue(_check_origin(accepted["env"]))
        accepted["env"].pop("HTTP_ORIGIN")
        with self.assertRaises(PermissionError):
            _check_origin(accepted["env"])

    def test_gateway_serve_requires_explicit_remote_profile(self):
        root = Path(self.temp.name)
        store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=60,
            tombstone_retention_seconds=120,
        )
        token = "remote-operator-" + "r" * 40
        service = GatewayService(
            store,
            {token: Principal(
                "tenant-a", "operator",
                frozenset({"view_operational_state"}),
                frozenset({"device-a"}),
            )},
        )
        with self.assertRaises(ValueError):
            serve(service, host="0.0.0.0", port=9443)
        with patch("gateway.deployment.serve_remote") as remote_server:
            serve(
                service,
                host=self.config.bind_host,
                port=self.config.port,
                remote_config=self.config,
            )
        remote_server.assert_called_once()

    def test_environment_remote_mode_requires_all_security_inputs(self):
        values = {
            "GATEWAY_DEPLOYMENT_MODE": "remote_tls",
            "GATEWAY_TLS_CERT_FILE": str(self.cert),
            "GATEWAY_TLS_KEY_FILE": str(self.key),
            "GATEWAY_ALLOWED_HOSTS": "gateway.example.test:9443",
            "GATEWAY_ALLOWED_ORIGINS": "https://gateway.example.test:9443",
            "GATEWAY_REMOTE_EXPOSURE_ACK": "I_UNDERSTAND",
        }
        config = remote_config_from_environment(host="0.0.0.0", port=9443, environ=values)
        self.assertEqual(config.bind_host, "0.0.0.0")
        self.assertIsNone(remote_config_from_environment(
            host="127.0.0.1", port=8765, environ={"GATEWAY_DEPLOYMENT_MODE": "loopback"}
        ))
        values.pop("GATEWAY_REMOTE_EXPOSURE_ACK")
        with self.assertRaises(ValueError):
            remote_config_from_environment(host="0.0.0.0", port=9443, environ=values)


if __name__ == "__main__":
    unittest.main()
