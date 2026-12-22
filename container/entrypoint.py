#!/usr/bin/env python3
"""Distroless local-demo bootstrap and process supervisor."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import secrets
import signal
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

APP = Path("/app")
DATA = Path(os.environ.get("HELMET_DATA_DIR", "/data"))
SECRETS = DATA / "secrets"
STOP = Event()
CHILDREN = []


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name, dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
        os.chmod(path, mode)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def secret(name: str) -> str:
    path = SECRETS / name
    if not path.is_file() or path.stat().st_size == 0:
        atomic_write(path, (secrets.token_urlsafe(32) + "\n").encode("ascii"))
    return path.read_text(encoding="ascii").strip()


def key_pem(key) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def cert_pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def ensure_tls() -> dict[str, Path]:
    SECRETS.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SECRETS, 0o700)
    names = ("ca.crt", "ca.key", "central-server.crt", "central-server.key", "gateway-client.crt", "gateway-client.key")
    paths = {name: SECRETS / name for name in names}
    if all(path.is_file() and path.stat().st_size for path in paths.values()):
        for path in paths.values():
            os.chmod(path, 0o600)
        return paths

    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Health Monitoring Helmet Local Demo CA")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=None, decipher_only=None,
        ), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    def leaf(common_name: str, purpose, server: bool):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        builder = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)]))
            .issuer_name(ca_name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=825))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([purpose]), critical=False)
        )
        if server:
            builder = builder.add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.DNSName("localhost")
            ]), critical=False)
        return key, builder.sign(ca_key, hashes.SHA256())

    server_key, server_cert = leaf("127.0.0.1", ExtendedKeyUsageOID.SERVER_AUTH, True)
    client_key, client_cert = leaf("local-demo-gateway", ExtendedKeyUsageOID.CLIENT_AUTH, False)
    values = {
        "ca.crt": cert_pem(ca_cert), "ca.key": key_pem(ca_key),
        "central-server.crt": cert_pem(server_cert), "central-server.key": key_pem(server_key),
        "gateway-client.crt": cert_pem(client_cert), "gateway-client.key": key_pem(client_key),
    }
    for name, value in values.items():
        atomic_write(paths[name], value)
    return paths


def environment() -> dict[str, str]:
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(DATA, 0o700)
    (DATA / "trace-import").mkdir(mode=0o700, exist_ok=True)
    certs = ensure_tls()
    values = {
        "HELMET_DATA_DIR": str(DATA),
        "GATEWAY_DEVICE_TOKEN": secret("device-token"),
        "GATEWAY_OPERATOR_TOKEN": secret("operator-token"),
        "GATEWAY_PRIVACY_TOKEN": secret("privacy-token"),
        "CENTRAL_OPERATOR_TOKEN": secret("central-operator-token"),
        "CENTRAL_RESPONDER_TOKEN": secret("central-responder-token"),
        "GATEWAY_TENANT_ID": "local-demo", "GATEWAY_DEVICE_IDS": "demo-helmet-01",
        "GATEWAY_METADATA_TTL_SECONDS": "2592000", "GATEWAY_TOMBSTONE_TTL_SECONDS": "7776000",
        "GATEWAY_AUDIT_TTL_SECONDS": "2592000", "GATEWAY_RATE_LIMIT_PER_MINUTE": "120",
        "GATEWAY_DB_PATH": str(DATA / "gateway.sqlite3"),
        "GATEWAY_PROFILE_DB_PATH": str(DATA / "profiles.sqlite3"),
        "GATEWAY_DEVICE_DB_PATH": str(DATA / "devices.sqlite3"),
        "HELMET_TRACE_IMPORT_ROOT": str(DATA / "trace-import"),
        "HELMET_DATA_IMPORT_ROOT": str(DATA / "research-imports"),
        "HELMET_NATIVE_RESOLVER_BIN": "/usr/local/bin/helmet-py",
        "GATEWAY_HOST": "0.0.0.0", "GATEWAY_PORT": "8765",
        "CENTRAL_DB_PATH": str(DATA / "central.sqlite3"),
        "CENTRAL_RETENTION_SECONDS": "2592000", "CENTRAL_TOMBSTONE_TTL_SECONDS": "7776000",
        "CENTRAL_HOST": "0.0.0.0", "CENTRAL_PORT": "9443",
        "CENTRAL_API_ORIGIN": "https://127.0.0.1:9443",
        "CENTRAL_BROWSER_ORIGINS": "http://127.0.0.1:8765",
        "CENTRAL_INCIDENT_ACK_DEADLINE_SECONDS": "60",
        "CENTRAL_NOTIFICATION_MAX_ATTEMPTS": "3",
        "CENTRAL_INCIDENT_ESCALATION_INTERVAL_SECONDS": "5",
        "CENTRAL_SERVER_CERT_FILE": str(certs["central-server.crt"]),
        "CENTRAL_SERVER_KEY_FILE": str(certs["central-server.key"]),
        "CENTRAL_CLIENT_CA_FILE": str(certs["ca.crt"]),
        "HELMET_CONTAINER_MODE": "true", "HELMET_DEMO_MODE": "true",
        "PYTHONUNBUFFERED": "1", "PYTHONPATH": "/opt/python:/app", "LANG": "C", "LC_ALL": "C",
    }
    cert = x509.load_pem_x509_certificate(certs["gateway-client.crt"].read_bytes())
    values["CENTRAL_GATEWAY_CERT_SHA256"] = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    values["CENTRAL_INCIDENT_TOKENS"] = json.dumps({
        values["CENTRAL_OPERATOR_TOKEN"]: {
            "tenant_id": "local-demo", "site_ids": ["local-demo-site"],
            "roles": ["operator"], "purposes": ["safety_response"],
        },
        values["CENTRAL_RESPONDER_TOKEN"]: {
            "tenant_id": "local-demo", "site_ids": ["local-demo-site"],
            "roles": ["responder"], "purposes": ["safety_response"],
            "subject_id": "demo-responder-01",
        },
    })
    return {**os.environ, **values}


def setup(env: dict[str, str]) -> None:
    marker = DATA / "demo-seeded-v1"
    if not marker.is_file():
        subprocess.run([sys.executable, str(APP / "container" / "seed_demo.py")], cwd=APP, env=env, check=True)
        atomic_write(marker, b"1\n")
    subprocess.run([
        sys.executable, "-m", "central.server", "provision",
        "--tenant", "local-demo", "--site", "local-demo-site",
        "--gateway", "local-demo-gateway",
        "--certificate-sha256", env["CENTRAL_GATEWAY_CERT_SHA256"],
    ], cwd=APP, env=env, check=True, stdout=subprocess.DEVNULL)
    credentials = DATA / "first-run-credentials.txt"
    current = credentials.read_text(encoding="utf-8") if credentials.exists() else (
        "Local operator credentials for this data volume\n"
        "Dashboard: http://127.0.0.1:8765\nDevice ID: demo-helmet-01\n"
    )
    entries = [
        ("Dashboard operator token:", env["GATEWAY_OPERATOR_TOKEN"]),
        ("Responder application:", "http://127.0.0.1:8765/responder/"),
        ("Central service:", env["CENTRAL_API_ORIGIN"]),
        ("Central site ID:", "local-demo-site"),
        ("Central operator token:", env["CENTRAL_OPERATOR_TOKEN"]),
        ("Responder token:", env["CENTRAL_RESPONDER_TOKEN"]),
        ("Local CA certificate inside container:", str(SECRETS / "ca.crt")),
    ]
    for label, value in entries:
        if not any(line.startswith(label) for line in current.splitlines()):
            current += f"{label} {value}\n"
    if "Keep this file private." not in current:
        current += "\nKeep this file private. Import the local CA certificate before using central HTTPS endpoints.\n"
    atomic_write(credentials, current.encode("utf-8"))


def wait_ready(process, env: dict[str, str]) -> None:
    context = ssl.create_default_context(cafile=env["CENTRAL_CLIENT_CA_FILE"])
    context.load_cert_chain(str(SECRETS / "gateway-client.crt"), str(SECRETS / "gateway-client.key"))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and not STOP.is_set():
        if process.poll() is not None:
            raise RuntimeError(f"central service exited before readiness: {process.returncode}")
        try:
            with urllib.request.urlopen("https://127.0.0.1:9443/healthz", context=context, timeout=1):
                return
        except (OSError, ssl.SSLError):
            time.sleep(1)
    raise RuntimeError("central service did not become ready within 30 seconds")


def shutdown() -> None:
    for process in reversed(CHILDREN):
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + 10
    for process in reversed(CHILDREN):
        if process.poll() is None:
            try:
                process.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


def request_stop(_signum, _frame) -> None:
    STOP.set()


def run(env: dict[str, str]) -> int:
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    central = subprocess.Popen([sys.executable, "-m", "central.server"], cwd=APP, env=env)
    CHILDREN.append(central)
    wait_ready(central, env)
    uplink = subprocess.Popen([sys.executable, str(APP / "container" / "demo_uplink.py")], cwd=APP, env=env)
    CHILDREN.append(uplink)
    dashboard = subprocess.Popen([sys.executable, "-m", "dashboard.server"], cwd=APP, env=env)
    CHILDREN.append(dashboard)
    print("Starting the local central service and synthetic uplink.", flush=True)
    while not STOP.wait(0.25):
        if dashboard.poll() is not None:
            return dashboard.returncode
        if central.poll() is not None or uplink.poll() is not None:
            raise RuntimeError("a required local service exited unexpectedly")
    return 0


def main() -> int:
    os.umask(0o077)
    try:
        env = environment()
        setup(env)
        return run(env)
    except Exception as exc:
        print(f"Container entrypoint failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
