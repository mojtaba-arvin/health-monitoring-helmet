#!/bin/sh
set -eu
IMAGE="${1:?usage: smoke.sh IMAGE}"
NAME="helmet-smoke-$$"
VOLUME="helmet-smoke-$$"
cleanup() {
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
import json
import pathlib
import subprocess
import urllib.request

credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Operator token: "))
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
page = urllib.request.urlopen("http://127.0.0.1:8765/", timeout=3).read().decode()
assert "SYNTHETIC DEMO DATA" in page
catalog = json.load(urllib.request.urlopen("http://127.0.0.1:8765/v1/hardware/catalog", timeout=3))
assert catalog["catalog_version"] == "0.1.0"
assert len(catalog["profiles"]) == 3
assert [entry["driver_id"] for entry in catalog["bundled_driver_catalog"]["entries"]] == ["adi.max86141.ppg", "bosch.bme280.environment", "tdk.icm42686.imu"]

resolver_request = {
    "schema_version": 1,
    "resolver_version": "1.0.0",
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
import urllib.request
credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Operator token: "))
request = urllib.request.Request("http://127.0.0.1:8765/v1/devices/demo-helmet-01/replay", headers={"Authorization": "Bearer " + token})
with urllib.request.urlopen(request, timeout=3) as response:
    events = json.load(response)["events"]
assert len(events) == 5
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
import urllib.request
credentials = pathlib.Path("/data/first-run-credentials.txt").read_text()
token = next(line.split(": ", 1)[1] for line in credentials.splitlines() if line.startswith("Operator token: "))
request = urllib.request.Request("http://127.0.0.1:8765/v1/devices/demo-helmet-01/replay", headers={"Authorization": "Bearer " + token})
with urllib.request.urlopen(request, timeout=3) as response:
    events = json.load(response)["events"]
assert len(events) == 5
PY
