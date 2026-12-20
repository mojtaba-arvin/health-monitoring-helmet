#!/bin/sh
set -eu
umask 077
export LANG=C LC_ALL=C
if ! command -v openssl >/dev/null 2>&1; then
    echo "OpenSSL CLI is required for first-run local TLS identity creation." >&2
    exit 1
fi
DATA_DIR=/data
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
create_secret central-operator-token
create_secret central-responder-token

export GATEWAY_DEVICE_TOKEN="$(cat "$SECRET_DIR/device-token")"
export GATEWAY_OPERATOR_TOKEN="$(cat "$SECRET_DIR/operator-token")"
export GATEWAY_PRIVACY_TOKEN="$(cat "$SECRET_DIR/privacy-token")"
export CENTRAL_OPERATOR_TOKEN="$(cat "$SECRET_DIR/central-operator-token")"
export CENTRAL_RESPONDER_TOKEN="$(cat "$SECRET_DIR/central-responder-token")"

export GATEWAY_TENANT_ID=local-demo
export GATEWAY_DEVICE_IDS=demo-helmet-01
export GATEWAY_METADATA_TTL_SECONDS=2592000
export GATEWAY_TOMBSTONE_TTL_SECONDS=7776000
export GATEWAY_AUDIT_TTL_SECONDS=2592000
export GATEWAY_RATE_LIMIT_PER_MINUTE=120
export GATEWAY_DB_PATH="$DATA_DIR/gateway.sqlite3"
export GATEWAY_PROFILE_DB_PATH="$DATA_DIR/profiles.sqlite3"
export GATEWAY_DEVICE_DB_PATH="$DATA_DIR/devices.sqlite3"
export HELMET_TRACE_IMPORT_ROOT="$DATA_DIR/trace-import"
export HELMET_NATIVE_RESOLVER_BIN=/usr/local/bin/helmet-py
export GATEWAY_HOST=0.0.0.0
export GATEWAY_PORT=8765

export CENTRAL_DB_PATH="$DATA_DIR/central.sqlite3"
export CENTRAL_RETENTION_SECONDS=2592000
export CENTRAL_TOMBSTONE_TTL_SECONDS=7776000
export CENTRAL_HOST=0.0.0.0
export CENTRAL_PORT=9443
export CENTRAL_API_ORIGIN=https://127.0.0.1:9443
export CENTRAL_BROWSER_ORIGINS=http://127.0.0.1:8765
export CENTRAL_INCIDENT_ACK_DEADLINE_SECONDS=60
export CENTRAL_NOTIFICATION_MAX_ATTEMPTS=3
export CENTRAL_INCIDENT_ESCALATION_INTERVAL_SECONDS=5

if [ ! -s "$SECRET_DIR/ca.crt" ] || [ ! -s "$SECRET_DIR/ca.key" ] ||
   [ ! -s "$SECRET_DIR/central-server.crt" ] || [ ! -s "$SECRET_DIR/central-server.key" ] ||
   [ ! -s "$SECRET_DIR/gateway-client.crt" ] || [ ! -s "$SECRET_DIR/gateway-client.key" ]; then
    rm -f "$SECRET_DIR/ca.crt" "$SECRET_DIR/ca.key" "$SECRET_DIR/central-server.crt" \
        "$SECRET_DIR/central-server.key" "$SECRET_DIR/gateway-client.crt" \
        "$SECRET_DIR/gateway-client.key" "$SECRET_DIR/central-server.csr" \
        "$SECRET_DIR/gateway-client.csr" "$SECRET_DIR/server.ext" "$SECRET_DIR/client.ext"
    openssl req -x509 -newkey rsa:2048 -nodes \
        -keyout "$SECRET_DIR/ca.key" -out "$SECRET_DIR/ca.crt" \
        -subj "/CN=Health Monitoring Helmet Local Demo CA" -days 3650 \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign"
    openssl req -newkey rsa:2048 -nodes \
        -keyout "$SECRET_DIR/central-server.key" -out "$SECRET_DIR/central-server.csr" \
        -subj "/CN=127.0.0.1"
    printf 'subjectAltName=IP:127.0.0.1,DNS:localhost\nextendedKeyUsage=serverAuth\n' > "$SECRET_DIR/server.ext"
    openssl x509 -req -in "$SECRET_DIR/central-server.csr" \
        -CA "$SECRET_DIR/ca.crt" -CAkey "$SECRET_DIR/ca.key" -CAcreateserial \
        -out "$SECRET_DIR/central-server.crt" -days 825 -sha256 -extfile "$SECRET_DIR/server.ext"
    openssl req -newkey rsa:2048 -nodes \
        -keyout "$SECRET_DIR/gateway-client.key" -out "$SECRET_DIR/gateway-client.csr" \
        -subj "/CN=local-demo-gateway"
    printf 'extendedKeyUsage=clientAuth\n' > "$SECRET_DIR/client.ext"
    openssl x509 -req -in "$SECRET_DIR/gateway-client.csr" \
        -CA "$SECRET_DIR/ca.crt" -CAkey "$SECRET_DIR/ca.key" -CAcreateserial \
        -out "$SECRET_DIR/gateway-client.crt" -days 825 -sha256 -extfile "$SECRET_DIR/client.ext"
fi
chmod 0600 "$SECRET_DIR"/*
export CENTRAL_SERVER_CERT_FILE="$SECRET_DIR/central-server.crt"
export CENTRAL_SERVER_KEY_FILE="$SECRET_DIR/central-server.key"
export CENTRAL_CLIENT_CA_FILE="$SECRET_DIR/ca.crt"
CENTRAL_GATEWAY_CERT_SHA256="$(python -c 'import hashlib,ssl,sys; print(hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(sys.argv[1], encoding="ascii").read())).hexdigest())' "$SECRET_DIR/gateway-client.crt")"
export CENTRAL_INCIDENT_TOKENS="$(python -c 'import json,os; print(json.dumps({os.environ["CENTRAL_OPERATOR_TOKEN"]: {"tenant_id":"local-demo","site_ids":["local-demo-site"],"roles":["operator"],"purposes":["safety_response"]},os.environ["CENTRAL_RESPONDER_TOKEN"]: {"tenant_id":"local-demo","site_ids":["local-demo-site"],"roles":["responder"],"purposes":["safety_response"],"subject_id":"demo-responder-01"}}))')"

if [ ! -f "$DATA_DIR/demo-seeded-v1" ]; then
    python /app/container/seed_demo.py
    : > "$DATA_DIR/demo-seeded-v1"
fi

python -m central.server provision \
    --tenant local-demo --site local-demo-site --gateway local-demo-gateway \
    --certificate-sha256 "$CENTRAL_GATEWAY_CERT_SHA256" >/dev/null

CREDENTIALS_FILE="$DATA_DIR/first-run-credentials.txt"
if [ ! -s "$CREDENTIALS_FILE" ]; then
    {
        printf 'Local operator credentials for this data volume\n'
        printf 'Dashboard: http://127.0.0.1:8765\n'
        printf 'Device ID: %s\n' "$GATEWAY_DEVICE_IDS"
    } > "$CREDENTIALS_FILE"
fi
if ! grep -q '^Dashboard operator token:' "$CREDENTIALS_FILE"; then
    printf 'Dashboard operator token: %s\n' "$GATEWAY_OPERATOR_TOKEN" >> "$CREDENTIALS_FILE"
fi
if ! grep -q '^Central service:' "$CREDENTIALS_FILE"; then
    {
        printf 'Responder application: http://127.0.0.1:8765/responder/\n'
        printf 'Central service: %s\n' "$CENTRAL_API_ORIGIN"
        printf 'Central site ID: local-demo-site\n'
        printf 'Central operator token: %s\n' "$CENTRAL_OPERATOR_TOKEN"
        printf 'Responder token: %s\n' "$CENTRAL_RESPONDER_TOKEN"
        printf 'Local CA certificate inside container: /data/secrets/ca.crt\n'
        printf '\nKeep this file private. Import the local CA certificate before using central HTTPS endpoints.\n'
        printf 'Copy it with: docker cp health-monitoring-helmet:/data/secrets/ca.crt ./helmet-local-ca.crt\n'
    } >> "$CREDENTIALS_FILE"
fi
chmod 0600 "$CREDENTIALS_FILE"

export HELMET_CONTAINER_MODE=true
export HELMET_DEMO_MODE=true

echo "Starting the local central service and synthetic uplink."
python -m central.server &
CENTRAL_PID=$!

ready=false
attempt=0
while [ "$attempt" -lt 30 ]; do
    if python -c 'import ssl,urllib.request; c=ssl.create_default_context(cafile="/data/secrets/ca.crt"); urllib.request.urlopen("https://127.0.0.1:9443/healthz", context=c, timeout=1).read()' >/dev/null 2>&1; then
        ready=true
        break
    fi
    attempt=$((attempt + 1))
    sleep 1
done
if [ "$ready" != true ]; then
    kill "$CENTRAL_PID" 2>/dev/null || true
    echo "Central service did not become ready." >&2
    exit 1
fi

python /app/container/demo_uplink.py &
UPLINK_PID=$!
python -m dashboard.server &
DASHBOARD_PID=$!

shutdown() {
    kill "$DASHBOARD_PID" "$UPLINK_PID" "$CENTRAL_PID" 2>/dev/null || true
    wait "$DASHBOARD_PID" "$UPLINK_PID" "$CENTRAL_PID" 2>/dev/null || true
}
trap 'shutdown; exit 0' INT TERM

set +e
wait "$DASHBOARD_PID"
status=$?
set -e
shutdown
exit "$status"
