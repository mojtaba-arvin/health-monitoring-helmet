# Remote Gateway deployment

## Default mode

The Gateway remains loopback-only by default. Remote mode is opt-in and requires a TLS listener, explicit network-exposure acknowledgement, an exact host allow-list and an exact HTTPS Origin allow-list. The software does not choose a public address, certificate, client identity, firewall rule, DNS record or production retention value.

## Direct TLS mode

Set `GATEWAY_DEPLOYMENT_MODE=remote_tls`, choose an explicit non-loopback `GATEWAY_HOST`, and configure `GATEWAY_PORT`. Supply `GATEWAY_TLS_CERT_FILE` and `GATEWAY_TLS_KEY_FILE`; the listener enforces TLS 1.2 or newer and disables compression. Add the exact authority to `GATEWAY_ALLOWED_HOSTS` (including a non-default port) and the corresponding exact `https://` origin to `GATEWAY_ALLOWED_ORIGINS`. Set `GATEWAY_REMOTE_EXPOSURE_ACK=I_UNDERSTAND` to acknowledge that the service will listen beyond loopback.

For mutual TLS, supply `GATEWAY_TLS_CLIENT_CA_FILE` and set `GATEWAY_TLS_REQUIRE_CLIENT_CERT=true`. No certificate or private key is shipped with the repository.

## Reverse-proxy mode

A loopback-bound Gateway can accept a reverse proxy only when the proxy CIDR is explicitly configured in `GATEWAY_TRUSTED_PROXY_CIDRS`, the proxy-to-Gateway connection uses mutual TLS, and the proxy supplies exactly one `X-Forwarded-For`, `X-Forwarded-Proto: https` and `X-Forwarded-Host`. The forwarded host must be allow-listed. Forwarded headers from any untrusted source, incomplete proxy metadata, an untrusted host, or a request directly reaching the loopback listener are rejected. Do not share a proxy CIDR with ordinary clients.

The Gateway does not trust `Forwarded`, `X-Real-IP`, arbitrary proxy chains, wildcard origins, or client-supplied forwarding headers. Rate limits use the validated client address. Browser mutations require an exact allowed HTTPS Origin; session mutations also require the CSRF token.

## Configuration reference

- `GATEWAY_DEPLOYMENT_MODE`: `loopback` (default) or `remote_tls`.
- `GATEWAY_REMOTE_EXPOSURE_ACK`: exact value `I_UNDERSTAND` required for remote mode.
- `GATEWAY_TLS_CERT_FILE`, `GATEWAY_TLS_KEY_FILE`: server certificate and private key paths.
- `GATEWAY_TLS_CLIENT_CA_FILE`, `GATEWAY_TLS_REQUIRE_CLIENT_CERT`: optional/required client-certificate verification.
- `GATEWAY_ALLOWED_HOSTS`: comma-separated exact host authorities.
- `GATEWAY_ALLOWED_ORIGINS`: comma-separated exact HTTPS origins; no wildcard or path.
- `GATEWAY_TRUSTED_PROXY_CIDRS`: optional strict proxy networks; requires mutual TLS.

The health endpoint remains a minimal liveness/storage check. Authentication, role/purpose scopes, tenant/device authorization, rate limits and audit remain enforced by the existing Gateway service. Remote deployment does not enable raw sensor payloads or human-data export and is not production security certification.
