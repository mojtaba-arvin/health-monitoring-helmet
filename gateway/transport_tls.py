"""Explicit TLS server configuration for remote Gateway deployments."""
from __future__ import annotations

import ssl
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TlsServerConfig:
    certificate_file: Path
    private_key_file: Path
    client_ca_file: Path | None = None
    require_client_certificate: bool = False

    def __post_init__(self) -> None:
        for name, value in (
            ("certificate_file", self.certificate_file),
            ("private_key_file", self.private_key_file),
        ):
            if not isinstance(value, (str, Path)) or not Path(value).is_file():
                raise ValueError(f"{name} must identify an existing file")
        if self.client_ca_file is not None and not Path(self.client_ca_file).is_file():
            raise ValueError("client_ca_file must identify an existing file")
        if type(self.require_client_certificate) is not bool:
            raise ValueError("require_client_certificate must be boolean")
        if self.require_client_certificate and self.client_ca_file is None:
            raise ValueError("mutual TLS requires an explicit client CA bundle")

    def build_context(self) -> ssl.SSLContext:
        """Create a fresh TLS 1.2+ server context with explicit trust settings."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.options |= ssl.OP_NO_COMPRESSION
        context.load_cert_chain(
            certfile=str(self.certificate_file),
            keyfile=str(self.private_key_file),
        )
        if self.client_ca_file is not None:
            context.load_verify_locations(cafile=str(self.client_ca_file))
            context.verify_mode = (
                ssl.CERT_REQUIRED if self.require_client_certificate else ssl.CERT_OPTIONAL
            )
        elif self.require_client_certificate:
            raise ValueError("mutual TLS requires an explicit client CA bundle")
        return context
