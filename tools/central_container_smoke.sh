#!/usr/bin/env bash
set -euo pipefail

tmp_dir="$(mktemp -d)"
container_name="central-smoke-${GITHUB_RUN_ID:-local}"
host_port="${CENTRAL_SMOKE_PORT:-19443}"
cleanup() {
  docker rm -f "$container_name" >/dev/null 2>&1 || true
  docker image rm central-service:smoke >/dev/null 2>&1 || true
  sudo rm -rf "$tmp_dir"
}
trap cleanup EXIT

mkdir -p "$tmp_dir/certs" "$tmp_dir/data"
cd "$tmp_dir/certs"

openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem \
  -subj "/CN=Central Container Smoke CA" -days 2 \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign"
openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -subj "/CN=localhost"
openssl req -newkey rsa:2048 -nodes -keyout client.key -out client.csr -subj "/CN=smoke-gateway"
printf '%s\n' "subjectAltName=IP:127.0.0.1,DNS:localhost" "extendedKeyUsage=serverAuth" "keyUsage=critical,digitalSignature,keyEncipherment" > server.ext
printf '%s\n' "extendedKeyUsage=clientAuth" "keyUsage=critical,digitalSignature,keyEncipherment" > client.ext
openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out server.pem -days 2 -extfile server.ext
openssl x509 -req -in client.csr -CA ca.pem -CAkey ca.key -CAserial ca.srl -out client.pem -days 2 -extfile client.ext
chmod 644 ca.pem server.pem server.key client.pem client.key

cd "$GITHUB_WORKSPACE"
sudo chown 10001:10001 "$tmp_dir/data"
docker build -f central/Dockerfile -t central-service:smoke .
docker save central-service:smoke -o "$tmp_dir/central-service.tar"
docker image rm central-service:smoke
docker load -i "$tmp_dir/central-service.tar"

docker run -d --name "$container_name" \
  -p "127.0.0.1:$host_port:9443" \
  -v "$tmp_dir/certs:/certs:ro" -v "$tmp_dir/data:/data" \
  -e CENTRAL_HOST=0.0.0.0 -e CENTRAL_PORT=9443 \
  -e CENTRAL_DB_PATH=/data/central.sqlite3 \
  -e CENTRAL_RETENTION_SECONDS=86400 -e CENTRAL_TOMBSTONE_TTL_SECONDS=172800 \
  -e CENTRAL_SERVER_CERT_FILE=/certs/server.pem \
  -e CENTRAL_SERVER_KEY_FILE=/certs/server.key \
  -e CENTRAL_CLIENT_CA_FILE=/certs/ca.pem \
  central-service:smoke

fingerprint="$(openssl x509 -in "$tmp_dir/certs/client.pem" -outform DER | sha256sum | cut -d' ' -f1)"
for attempt in $(seq 1 30); do
  if curl --silent --show-error --fail --cacert "$tmp_dir/certs/ca.pem" \
    --cert "$tmp_dir/certs/client.pem" --key "$tmp_dir/certs/client.key" \
    "https://127.0.0.1:$host_port/healthz" >/dev/null; then
    break
  fi
  if [ "$attempt" -eq 30 ]; then
    docker logs "$container_name"
    exit 1
  fi
  sleep 1
done

docker exec "$container_name" python -m central.server provision \
  --tenant smoke-tenant --site smoke-site --gateway smoke-gateway \
  --certificate-sha256 "$fingerprint"

curl --silent --show-error --fail --cacert "$tmp_dir/certs/ca.pem" \
  --cert "$tmp_dir/certs/client.pem" --key "$tmp_dir/certs/client.key" \
  "https://127.0.0.1:$host_port/v1/site" > "$tmp_dir/site.json"
python3 - "$tmp_dir/site.json" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as stream:
    site = json.load(stream)
assert site["tenant_id"] == "smoke-tenant"
assert site["site_id"] == "smoke-site"
assert site["gateway_id"] == "smoke-gateway"
assert site["connectivity"] == "no_recent_events"
PY
test "$(docker exec "$container_name" id -u)" = "10001"
