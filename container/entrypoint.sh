#!/bin/sh
set -eu
umask 077
DATA_DIR="${HELMET_DATA_DIR:-/data}"
SECRET_DIR="$DATA_DIR/secrets"
mkdir -p "$SECRET_DIR" "$DATA_DIR/trace-import"
chmod 0700 "$SECRET_DIR"
create_secret() {
    name="$1"
    path="$SECRET_DIR/$name"
    if [ ! -s "$path" ]; then
        temporary="$path.tmp"
        python -c 'import secrets; print(secrets.token_urlsafe(32))' > "$temporary"
        chmod 0600 "$temporary"
        mv "$temporary" "$path"
    fi
}
create_secret device-token
create_secret operator-token
create_secret privacy-token
export GATEWAY_DEVICE_TOKEN="${GATEWAY_DEVICE_TOKEN:-$(cat "$SECRET_DIR/device-token")}"
export GATEWAY_OPERATOR_TOKEN="${GATEWAY_OPERATOR_TOKEN:-$(cat "$SECRET_DIR/operator-token")}"
export GATEWAY_PRIVACY_TOKEN="${GATEWAY_PRIVACY_TOKEN:-$(cat "$SECRET_DIR/privacy-token")}"
export GATEWAY_TENANT_ID="${GATEWAY_TENANT_ID:-local-demo}"
export GATEWAY_DEVICE_IDS="${GATEWAY_DEVICE_IDS:-demo-helmet-01}"
export GATEWAY_METADATA_TTL_SECONDS="${GATEWAY_METADATA_TTL_SECONDS:-2592000}"
export GATEWAY_TOMBSTONE_TTL_SECONDS="${GATEWAY_TOMBSTONE_TTL_SECONDS:-7776000}"
export GATEWAY_AUDIT_TTL_SECONDS="${GATEWAY_AUDIT_TTL_SECONDS:-2592000}"
export GATEWAY_RATE_LIMIT_PER_MINUTE="${GATEWAY_RATE_LIMIT_PER_MINUTE:-120}"
export GATEWAY_DB_PATH="${GATEWAY_DB_PATH:-$DATA_DIR/gateway.sqlite3}"
export GATEWAY_PROFILE_DB_PATH="${GATEWAY_PROFILE_DB_PATH:-$DATA_DIR/profiles.sqlite3}"
export GATEWAY_DEVICE_DB_PATH="${GATEWAY_DEVICE_DB_PATH:-$DATA_DIR/devices.sqlite3}"
export HELMET_TRACE_IMPORT_ROOT="${HELMET_TRACE_IMPORT_ROOT:-$DATA_DIR/trace-import}"
export HELMET_NATIVE_RESOLVER_BIN="${HELMET_NATIVE_RESOLVER_BIN:-/usr/local/bin/helmet-py}"
export GATEWAY_HOST="${GATEWAY_HOST:-0.0.0.0}"
export GATEWAY_PORT="${GATEWAY_PORT:-8765}"
export HELMET_CONTAINER_MODE=true
export HELMET_DEMO_MODE=true
if [ ! -f "$DATA_DIR/demo-seeded-v1" ]; then
    python /app/container/seed_demo.py
    : > "$DATA_DIR/demo-seeded-v1"
fi
if [ ! -s "$DATA_DIR/first-run-credentials.txt" ]; then
    {
        printf 'Local operator credential for this data volume\n'
        printf 'Dashboard: http://127.0.0.1:8765\n'
        printf 'Device ID: %s\n' "$GATEWAY_DEVICE_IDS"
        printf 'Operator token: %s\n' "$GATEWAY_OPERATOR_TOKEN"
        printf '\nKeep this file private. Delete it after securely saving the token.\n'
    } > "$DATA_DIR/first-run-credentials.txt"
    chmod 0600 "$DATA_DIR/first-run-credentials.txt"
fi
echo "Health Monitoring Helmet is ready on port 8765."
echo "First-run operator credential: docker exec <container> cat /data/first-run-credentials.txt"
exec python -m dashboard.server
