"""Fail-closed remote Gateway deployment and trusted-proxy boundary."""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit
from wsgiref.simple_server import make_server

from .transport_tls import TlsServerConfig


@dataclass(frozen=True)
class RemoteDeploymentConfig:
    bind_host: str
    port: int
    tls: TlsServerConfig
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    trusted_proxy_cidrs: tuple[str, ...] = ()
    exposure_acknowledged: bool = False

    def __post_init__(self) -> None:
        try:
            bind_ip = ipaddress.ip_address(self.bind_host)
        except ValueError as exc:
            raise ValueError("remote bind host must be an explicit IP address") from exc
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("remote bind port must be between 1 and 65535")
        if self.tls is None or not isinstance(self.tls, TlsServerConfig):
            raise ValueError("remote deployment requires an explicit TLS server configuration")
        if self.exposure_acknowledged is not True:
            raise ValueError("remote network exposure requires explicit acknowledgement")
        if not self.allowed_hosts or not self.allowed_origins:
            raise ValueError("remote deployment requires explicit allowed hosts and HTTPS origins")
        if bind_ip.is_loopback and not self.trusted_proxy_cidrs:
            raise ValueError("loopback remote mode requires an explicit trusted TLS proxy")
        if self.trusted_proxy_cidrs and not self.tls.require_client_certificate:
            raise ValueError("trusted proxies require mutual TLS on the proxy-to-Gateway connection")

        normalized_hosts = set()
        for host in self.allowed_hosts:
            if not isinstance(host, str) or not host or host != host.strip():
                raise ValueError("allowed host entries must be non-empty authorities")
            if "*" in host:
                raise ValueError("wildcard allowed hosts are forbidden")
            try:
                parsed = urlsplit("https://" + host)
                _ = parsed.port
            except ValueError as exc:
                raise ValueError("allowed host authority is invalid") from exc
            if (
                parsed.hostname is None
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.netloc.lower() != host.lower()
            ):
                raise ValueError("allowed hosts must be exact host[:port] authorities")
            normalized_hosts.add(host.lower())
        if len(normalized_hosts) != len(self.allowed_hosts):
            raise ValueError("allowed hosts must be unique")
        for origin in self.allowed_origins:
            parsed = urlsplit(origin) if isinstance(origin, str) else None
            if (
                parsed is None
                or parsed.scheme != "https"
                or parsed.netloc.lower() not in normalized_hosts
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise ValueError("allowed origins must exactly match an allowed HTTPS host")
        for cidr in self.trusted_proxy_cidrs:
            try:
                network = ipaddress.ip_network(cidr, strict=True)
                if network.num_addresses > 256:
                    raise ValueError("trusted proxy networks must be narrowly scoped")
            except ValueError as exc:
                raise ValueError("trusted proxy entries must be strict, narrow IP networks") from exc


def _proxy_networks(config: RemoteDeploymentConfig):
    return tuple(ipaddress.ip_network(item, strict=True) for item in config.trusted_proxy_cidrs)


def create_remote_app(app: Callable, config: RemoteDeploymentConfig) -> Callable:
    """Apply host, origin and proxy checks before passing a request to the WSGI app."""
    networks = _proxy_networks(config)
    allowed_hosts = {item.lower() for item in config.allowed_hosts}

    def denied(start_response):
        body = b'{"error":"remote_request_denied"}'
        start_response("403 Forbidden", [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]

    def wrapped(environ: dict[str, Any], start_response: Callable):
        try:
            remote = ipaddress.ip_address(str(environ.get("REMOTE_ADDR", "")))
        except ValueError:
            return denied(start_response)
        forwarded = {
            "for": environ.get("HTTP_X_FORWARDED_FOR"),
            "proto": environ.get("HTTP_X_FORWARDED_PROTO"),
            "host": environ.get("HTTP_X_FORWARDED_HOST"),
        }
        supplied_forwarded = any(value is not None for value in forwarded.values())
        trusted_proxy = any(remote in network for network in networks)
        if supplied_forwarded:
            if not trusted_proxy or not all(isinstance(value, str) and value for value in forwarded.values()):
                return denied(start_response)
            if forwarded["proto"].lower() != "https" or "," in forwarded["for"]:
                return denied(start_response)
            host = forwarded["host"].lower()
            if host not in allowed_hosts:
                return denied(start_response)
            try:
                client_ip = ipaddress.ip_address(forwarded["for"].strip())
            except ValueError:
                return denied(start_response)
            if str(client_ip) != forwarded["for"].strip():
                return denied(start_response)
            environ["HTTP_HOST"] = forwarded["host"]
        else:
            if trusted_proxy:
                return denied(start_response)
            host = str(environ.get("HTTP_HOST", "")).lower()
            if host not in allowed_hosts:
                return denied(start_response)
            client_ip = remote
            if ipaddress.ip_address(config.bind_host).is_loopback:
                return denied(start_response)

        environ["gateway.client_ip"] = str(client_ip)
        environ["gateway.allowed_origins"] = config.allowed_origins
        environ["REMOTE_ADDR"] = "127.0.0.1"
        environ["wsgi.url_scheme"] = "https"
        return app(environ, start_response)

    return wrapped


def serve_remote(app: Callable, config: RemoteDeploymentConfig) -> None:
    """Serve a WSGI app over TLS; never starts an unencrypted remote listener."""
    context = config.tls.build_context()
    wrapped = create_remote_app(app, config)
    with make_server(config.bind_host, config.port, wrapped) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.serve_forever()


def remote_config_from_environment(
    *, host: str, port: int, environ: dict[str, str] | None = None
) -> RemoteDeploymentConfig | None:
    values = os.environ if environ is None else environ
    mode = values.get("GATEWAY_DEPLOYMENT_MODE", "loopback").strip().lower()
    if mode == "loopback":
        return None
    if mode != "remote_tls":
        raise ValueError("GATEWAY_DEPLOYMENT_MODE must be loopback or remote_tls")

    def csv(name: str) -> tuple[str, ...]:
        return tuple(item.strip() for item in values.get(name, "").split(",") if item.strip())

    certificate = values.get("GATEWAY_TLS_CERT_FILE", "")
    private_key = values.get("GATEWAY_TLS_KEY_FILE", "")
    if not certificate or not private_key:
        raise ValueError("remote TLS mode requires GATEWAY_TLS_CERT_FILE and GATEWAY_TLS_KEY_FILE")
    client_ca = values.get("GATEWAY_TLS_CLIENT_CA_FILE", "") or None
    require_raw = values.get("GATEWAY_TLS_REQUIRE_CLIENT_CERT", "").lower()
    if require_raw not in {"", "true", "false"}:
        raise ValueError("GATEWAY_TLS_REQUIRE_CLIENT_CERT must be true or false")
    require_client = require_raw == "true"
    tls = TlsServerConfig(
        Path(certificate),
        Path(private_key),
        Path(client_ca) if client_ca else None,
        require_client,
    )
    return RemoteDeploymentConfig(
        bind_host=host,
        port=port,
        tls=tls,
        allowed_hosts=csv("GATEWAY_ALLOWED_HOSTS"),
        allowed_origins=csv("GATEWAY_ALLOWED_ORIGINS"),
        trusted_proxy_cidrs=csv("GATEWAY_TRUSTED_PROXY_CIDRS"),
        exposure_acknowledged=values.get("GATEWAY_REMOTE_EXPOSURE_ACK") == "I_UNDERSTAND",
    )
