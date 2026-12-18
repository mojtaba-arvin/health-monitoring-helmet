from __future__ import annotations

import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from gateway.transport_tls import TlsServerConfig


class TlsHandshakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("openssl") is None:
            raise unittest.SkipTest("OpenSSL CLI is required to generate ephemeral TLS fixtures")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self._generate_ca("test-ca")
        self._generate_ca("other-ca")
        self._generate_leaf("server", "test-ca", "serverAuth", "DNS:localhost,IP:127.0.0.1")
        self._generate_leaf("client", "test-ca", "clientAuth", "DNS:helmet-client")
        self._generate_leaf("untrusted-client", "other-ca", "clientAuth", "DNS:untrusted-client")
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "RSA", "-out", str(self.root / "wrong-server.key"),
             "-pkeyopt", "rsa_keygen_bits:2048"],
            check=True, capture_output=True, text=True,
        )

    def _run(self, *args):
        subprocess.run(list(args), check=True, capture_output=True, text=True)

    def _generate_ca(self, name: str):
        config = self.root / f"{name}.cnf"
        config.write_text(
            "[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = v3_ca\n"
            "[dn]\nCN = " + name + "\n"
            "[v3_ca]\nbasicConstraints = critical,CA:TRUE\n"
            "keyUsage = critical,keyCertSign,cRLSign\nsubjectKeyIdentifier = hash\n",
            encoding="ascii",
        )
        self._run(
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-keyout", str(self.root / f"{name}.key"),
            "-out", str(self.root / f"{name}.pem"),
            "-config", str(config),
        )

    def _generate_leaf(self, name: str, ca_name: str, purpose: str, san: str):
        key = self.root / f"{name}.key"
        csr = self.root / f"{name}.csr"
        cert = self.root / f"{name}.pem"
        extensions = self.root / f"{name}.ext"
        self._run(
            "openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(csr), "-subj", f"/CN={name}",
        )
        extensions.write_text(
            "basicConstraints = critical,CA:FALSE\n"
            "keyUsage = critical,digitalSignature,keyEncipherment\n"
            f"extendedKeyUsage = {purpose}\n"
            f"subjectAltName = {san}\n",
            encoding="ascii",
        )
        self._run(
            "openssl", "x509", "-req", "-in", str(csr),
            "-CA", str(self.root / f"{ca_name}.pem"),
            "-CAkey", str(self.root / f"{ca_name}.key"),
            "-CAcreateserial", "-out", str(cert), "-days", "1", "-sha256",
            "-extfile", str(extensions),
        )

    def _server_context(self, *, mutual_tls: bool = False):
        return TlsServerConfig(
            self.root / "server.pem",
            self.root / "server.key",
            self.root / "test-ca.pem" if mutual_tls else None,
            require_client_certificate=mutual_tls,
        ).build_context()

    def _client_context(self, *, certificate: str | None = None, trusted_ca: str = "test-ca.pem"):
        context = ssl.create_default_context(cafile=str(self.root / trusted_ca))
        if certificate:
            context.load_cert_chain(
                certfile=str(self.root / f"{certificate}.pem"),
                keyfile=str(self.root / f"{certificate}.key"),
            )
        return context

    def _handshake(self, server_context, client_context, *, server_hostname="localhost"):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(4)
        address = listener.getsockname()
        server_errors = []

        def accept_and_echo():
            try:
                connection, _peer = listener.accept()
                with server_context.wrap_socket(connection, server_side=True) as tls:
                    tls.settimeout(3)
                    payload = tls.recv(1)
                    tls.sendall(payload)
            except Exception as exc:
                server_errors.append(exc)
            finally:
                listener.close()

        worker = threading.Thread(target=accept_and_echo, daemon=True)
        worker.start()
        client_error = None
        try:
            with socket.create_connection(address, timeout=3) as raw:
                with client_context.wrap_socket(raw, server_hostname=server_hostname) as tls:
                    tls.settimeout(3)
                    tls.sendall(b"x")
                    if tls.recv(1) != b"x":
                        raise AssertionError("TLS peer did not echo the handshake payload")
        except Exception as exc:
            client_error = exc
        worker.join(timeout=4)
        if worker.is_alive():
            server_errors.append(TimeoutError("TLS server handshake did not finish"))
        return client_error, (server_errors[0] if server_errors else None)

    def test_tls12_minimum_and_verified_server_handshake(self):
        server = self._server_context()
        self.assertEqual(server.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertTrue(server.options & ssl.OP_NO_COMPRESSION)
        client = self._client_context()
        client_error, server_error = self._handshake(server, client)
        self.assertIsNone(client_error)
        self.assertIsNone(server_error)

    def test_hostname_mismatch_and_tls11_downgrade_are_rejected(self):
        server = self._server_context()
        trusted_client = self._client_context()
        client_error, _server_error = self._handshake(
            server, trusted_client, server_hostname="attacker.example",
        )
        self.assertIsInstance(client_error, ssl.SSLCertVerificationError)

        legacy_client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        legacy_client.check_hostname = False
        legacy_client.verify_mode = ssl.CERT_NONE
        legacy_client.minimum_version = ssl.TLSVersion.TLSv1_1
        legacy_client.maximum_version = ssl.TLSVersion.TLSv1_1
        client_error, _server_error = self._handshake(server, legacy_client)
        self.assertIsNotNone(client_error)

    def test_mutual_tls_accepts_trusted_client_and_rejects_missing_or_untrusted_client(self):
        server = self._server_context(mutual_tls=True)
        trusted_client = self._client_context(certificate="client")
        client_error, server_error = self._handshake(server, trusted_client)
        self.assertIsNone(client_error)
        self.assertIsNone(server_error)

        no_certificate = self._client_context()
        client_error, server_error = self._handshake(server, no_certificate)
        self.assertIsNotNone(client_error)
        self.assertIsNotNone(server_error)

        untrusted_client = self._client_context(
            certificate="untrusted-client", trusted_ca="test-ca.pem",
        )
        client_error, server_error = self._handshake(server, untrusted_client)
        self.assertIsNotNone(client_error)
        self.assertIsNotNone(server_error)

    def test_invalid_and_mismatched_certificate_key_pairs_fail_context_creation(self):
        with self.assertRaises(ssl.SSLError):
            TlsServerConfig(
                self.root / "server.pem", self.root / "wrong-server.key",
            ).build_context()

        invalid_cert = self.root / "invalid.pem"
        invalid_key = self.root / "invalid.key"
        invalid_cert.write_text("not a certificate", encoding="ascii")
        invalid_key.write_text("not a private key", encoding="ascii")
        with self.assertRaises(ssl.SSLError):
            TlsServerConfig(invalid_cert, invalid_key).build_context()


if __name__ == "__main__":
    unittest.main()
