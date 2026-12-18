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
PY
docker stop "$NAME" >/dev/null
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
