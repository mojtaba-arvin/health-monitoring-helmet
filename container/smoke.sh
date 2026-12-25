#!/bin/sh
set -eu
IMAGE="${1:?usage: smoke.sh IMAGE}"
NAME="helmet-smoke-$$"
VOLUME="helmet-smoke-$$"
cleanup() {
    result=$?
    if [ "$result" -ne 0 ]; then
        echo "Container smoke test failed (exit $result); container diagnostics follow." >&2
        docker inspect "$NAME" >&2 2>/dev/null || true
        docker logs "$NAME" >&2 2>/dev/null || true
    fi
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker volume rm "$VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM
docker volume create "$VOLUME" >/dev/null
docker run -d --name "$NAME" --network none --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=64m \
    --cap-drop ALL --security-opt no-new-privileges:true \
    --mount "type=volume,src=$VOLUME,dst=/data" "$IMAGE" >/dev/null
ready=false
attempt=0
while [ "$attempt" -lt 60 ]; do
    if docker exec "$NAME" python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8765/healthz", timeout=1).read()' >/dev/null 2>&1; then
        ready=true
        break
    fi
    attempt=$((attempt + 1))
    sleep 1
done
[ "$ready" = true ]
docker exec "$NAME" sh -c 'test "$(id -u)" = 10001 && test -x /usr/local/bin/helmet-py && test -s /data/first-run-credentials.txt'
docker exec "$NAME" python - <<'PY'
import os
from pathlib import Path
root = Path(os.environ["HELMET_DATA_IMPORT_ROOT"])
assert root == Path("/data/research-imports"), root
assert root.is_dir() and os.access(root, os.W_OK)
assert (root / "sessions").is_dir() and (root / "datasets").is_dir()
assert root.stat().st_mode & 0o777 == 0o700
PY
docker exec "$NAME" python - <<'PY'
import json
import pathlib
import ssl
import subprocess
import time
import urllib.request

credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Dashboard operator token: "))
headers = {"Authorization": "Bearer " + token}
def get(path):
    request = urllib.request.Request("http://127.0.0.1:8765" + path, headers=headers)
    with urllib.request.urlopen(request, timeout=3) as response:
        return json.load(response)
state = get("/v1/devices/demo-helmet-01/state")
assert state["device_id"] == "demo-helmet-01"
events = get("/v1/devices/demo-helmet-01/replay")["events"]
assert len(events) == 5, events
assert [item["state"] for item in events] == ["current", "stale", "unavailable", "fault", "current"]
assert all(item["source_class"] == "synthetic" and item["human_data"] is False for item in events)
central_operator = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Central operator token: "))
responder_token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Responder token: "))
tls = ssl.create_default_context(cafile="/data/secrets/ca.crt")
tls.load_cert_chain("/data/secrets/gateway-client.crt", "/data/secrets/gateway-client.key")

def central_get(path, bearer=None):
    request_headers = {"Accept": "application/json"}
    if bearer:
        request_headers["Authorization"] = "Bearer " + bearer
    request = urllib.request.Request("https://127.0.0.1:9443" + path, headers=request_headers)
    with urllib.request.urlopen(request, context=tls, timeout=5) as response:
        return json.load(response)

site = central_get("/v1/site")
assert site["site_id"] == "local-demo-site"
central_events = central_get("/v1/replay")["events"]
assert len(central_events) >= 5
assert all(item["source_class"] == "synthetic" and item["human_data"] is False for item in central_events)
incidents = []
for _ in range(30):
    incidents = central_get("/v1/incidents", central_operator)["incidents"]
    assigned = [item for item in incidents if item["device_id"] == "demo-helmet-01" and item["assigned_to"] == "demo-responder-01"]
    if assigned:
        break
    time.sleep(1)
assert assigned, incidents
responder_incidents = central_get("/v1/incidents", responder_token)["incidents"]
assert {item["id"] for item in assigned}.issubset({item["id"] for item in responder_incidents})
notification_receipts = []
for _ in range(30):
    notification_receipts = central_get("/v1/incidents/" + assigned[0]["id"] + "/notifications", responder_token)["notifications"]
    if any(item["status"] == "delivered" for item in notification_receipts):
        break
    time.sleep(1)
assert any(item["status"] == "delivered" for item in notification_receipts), notification_receipts
stream_request = urllib.request.Request(
    "https://127.0.0.1:9443/v1/stream?site_id=local-demo-site&after_id=0&limit=1",
    headers={"Authorization": "Bearer " + central_operator, "Last-Event-ID": "0"},
)
with urllib.request.urlopen(stream_request, context=tls, timeout=5) as response:
    assert response.readline().startswith(b"id: ")
telemetry_page = urllib.request.urlopen("http://127.0.0.1:8765/telemetry-view", timeout=3).read().decode()
assert "Live central telemetry" in telemetry_page
responder_page = urllib.request.urlopen("http://127.0.0.1:8765/responder/", timeout=3).read().decode()
assert "Responder" in responder_page
page = urllib.request.urlopen("http://127.0.0.1:8765/", timeout=3).read().decode()
assert "SYNTHETIC DEMO DATA" in page
catalog = json.load(urllib.request.urlopen("http://127.0.0.1:8765/v1/hardware/catalog", timeout=3))
assert catalog["catalog_version"] == "0.1.0"
assert len(catalog["profiles"]) == 3
assert [entry["driver_id"] for entry in catalog["bundled_driver_catalog"]["entries"]] == ["adi.max86141.ppg", "bosch.bme280.environment", "tdk.icm42686.imu"]

resolver_request = {
    "schema_version": 1,
    "resolver_version": "1.1.0",
    "profile_sha256": "a" * 64,
    "profile": {
        "schema_version": 1,
        "profile_id": "oci-driver-catalog-smoke",
        "board": {
            "vendor": "Synthetic fixture",
            "model": "Resolver smoke board",
            "revision": {"state": "UNVERIFIED", "reason": "Synthetic test fixture only."},
        },
        "processor": {
            "vendor": "Synthetic fixture",
            "model": "Resolver smoke MCU",
            "revision": {"state": "UNVERIFIED", "reason": "Synthetic test fixture only."},
        },
        "devices": [{
            "device_id": "ppg-front",
            "role": "ppg",
            "vendor": "Analog Devices",
            "model": "MAX86141",
            "hardware_revision": {"state": "UNVERIFIED", "reason": "No physical hardware is present."},
            "driver": {
                "id": "adi.max86141.ppg",
                "version": "0.1.0",
                "source": "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/31d18acc59ffd8c06dc5d198f17e54b7e9e9d566/crates/helmet-drivers-ppg-max86141",
                "license": "MPL-2.0",
            },
            "interfaces": [{
                "interface_id": "ppg-spi",
                "kind": "spi",
                "bus_id": "spi-0",
                "clock_hz": 1000000,
                "pins": ["P0.01"],
            }],
            "capabilities": ["spi"],
        }],
        "bus_topology": [{
            "bus_id": "spi-0",
            "kind": "spi",
            "frequency_hz": 8000000,
            "optional": False,
        }],
        "pin_assignments": [{
            "pin_id": "P0.01",
            "signal": "CS",
            "direction": "output",
            "voltage_domain": "1v8",
        }],
        "clock_domains": [],
        "power_rails": [],
        "isolation_domains": [],
        "capabilities": {"available": ["spi"], "required": ["spi"], "optional": []},
    },
    "requirements": {
        "required_device_roles": ["ppg"],
        "required_capabilities": [],
        "optional_capabilities": [],
        "driver_query": {
            "driver_id": "adi.max86141.ppg",
            "version": "0.1.0",
            "device_role": "ppg",
            "interface": "spi",
            "firmware_version": "0.1.0",
            "toolchain_version": "1.88.0",
            "minimum_conformance": "HOST_TESTED",
            "require_redistributable": True,
        },
    },
}
resolved = subprocess.run(
    ["/usr/local/bin/helmet-py", "resolve-json"],
    input=json.dumps(resolver_request).encode(),
    capture_output=True,
    check=True,
    timeout=5,
)
catalog_result = json.loads(resolved.stdout)["driver_catalog"]
assert catalog_result["status"] == "available"
assert [item["driver_id"] for item in catalog_result["entries"]] == [
    "adi.max86141.ppg", "tdk.icm42686.imu"
]
assert [item["source_revision"] for item in catalog_result["entries"]] == [
    "31d18acc59ffd8c06dc5d198f17e54b7e9e9d566",
    "7aee2f756f83abc26680f6b7980fbf9e4689b3df",
    "31d18acc59ffd8c06dc5d198f17e54b7e9e9d566",
]
assert all(item["conformance"] == "HOST_TESTED" for item in catalog_result["entries"])
assert catalog_result["resolution"]["status"] == "resolved"
assert catalog_result["resolution"]["bus_id"] == "spi-0"
PY
docker stop --time 10 "$NAME" >/dev/null
EXIT_CODE="$(docker inspect --format '{{.State.ExitCode}}' "$NAME")"
[ "$EXIT_CODE" = "0" ]
docker start "$NAME" >/dev/null
docker exec "$NAME" python - <<'PY'
import json
import pathlib
import ssl
import urllib.request
credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Dashboard operator token: "))
request = urllib.request.Request("http://127.0.0.1:8765/v1/devices/demo-helmet-01/replay", headers={"Authorization": "Bearer " + token})
with urllib.request.urlopen(request, timeout=3) as response:
    events = json.load(response)["events"]
assert len(events) == 5
tls = ssl.create_default_context(cafile="/data/secrets/ca.crt")
tls.load_cert_chain("/data/secrets/gateway-client.crt", "/data/secrets/gateway-client.key")
with urllib.request.urlopen("https://127.0.0.1:9443/v1/site", context=tls, timeout=5) as response:
    assert json.load(response)["site_id"] == "local-demo-site"
with urllib.request.urlopen("https://127.0.0.1:9443/v1/replay", context=tls, timeout=5) as response:
    assert len(json.load(response)["events"]) >= 5
credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
central_operator = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Central operator token: "))
responder_token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Responder token: "))
def incidents(token):
    request = urllib.request.Request("https://127.0.0.1:9443/v1/incidents", headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, context=tls, timeout=5) as response:
        return json.load(response)["incidents"]
operator_incidents = incidents(central_operator)
responder_incidents = incidents(responder_token)
assert any(item["assigned_to"] == "demo-responder-01" for item in operator_incidents)
assert any(item["assigned_to"] == "demo-responder-01" for item in responder_incidents)
incident = next(item for item in responder_incidents if item["assigned_to"] == "demo-responder-01")
request = urllib.request.Request("https://127.0.0.1:9443/v1/incidents/" + incident["id"] + "/notifications", headers={"Authorization": "Bearer " + responder_token})
with urllib.request.urlopen(request, context=tls, timeout=5) as response:
    assert any(item["status"] == "delivered" for item in json.load(response)["notifications"])
PY
BACKUP="$(docker exec "$NAME" python /app/container/volume.py backup)"
case "$BACKUP" in /data/backups/*.tar.gz) ;; *) echo "unexpected backup path: $BACKUP" >&2; exit 1 ;; esac
docker stop "$NAME" >/dev/null
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
    --cap-drop ALL --security-opt no-new-privileges:true \
    --mount "type=volume,src=$VOLUME,dst=/data" \
    --entrypoint python "$IMAGE" /app/container/volume.py restore "$BACKUP"
docker start "$NAME" >/dev/null
ready=false
attempt=0
while [ "$attempt" -lt 60 ]; do
    if docker exec "$NAME" python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8765/healthz", timeout=1).read()' >/dev/null 2>&1; then
        ready=true
        break
    fi
    attempt=$((attempt + 1))
    sleep 1
done
[ "$ready" = true ]
docker exec "$NAME" python - <<'PY'
import json
import pathlib
import ssl
import urllib.request
credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Dashboard operator token: "))
request = urllib.request.Request("http://127.0.0.1:8765/v1/devices/demo-helmet-01/replay", headers={"Authorization": "Bearer " + token})
with urllib.request.urlopen(request, timeout=3) as response:
    events = json.load(response)["events"]
assert len(events) == 5
tls = ssl.create_default_context(cafile="/data/secrets/ca.crt")
tls.load_cert_chain("/data/secrets/gateway-client.crt", "/data/secrets/gateway-client.key")
with urllib.request.urlopen("https://127.0.0.1:9443/v1/site", context=tls, timeout=5) as response:
    assert json.load(response)["site_id"] == "local-demo-site"
with urllib.request.urlopen("https://127.0.0.1:9443/v1/replay", context=tls, timeout=5) as response:
    assert len(json.load(response)["events"]) >= 5
central_operator = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Central operator token: "))
responder_token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Responder token: "))
for token in (central_operator, responder_token):
    request = urllib.request.Request("https://127.0.0.1:9443/v1/incidents", headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, context=tls, timeout=5) as response:
        restored_incidents = json.load(response)["incidents"]
        assert any(item["assigned_to"] == "demo-responder-01" for item in restored_incidents)
        incident = next(item for item in restored_incidents if item["assigned_to"] == "demo-responder-01")
        notification_request = urllib.request.Request("https://127.0.0.1:9443/v1/incidents/" + incident["id"] + "/notifications", headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(notification_request, context=tls, timeout=5) as notification_response:
            assert any(item["status"] == "delivered" for item in json.load(notification_response)["notifications"])
PY
