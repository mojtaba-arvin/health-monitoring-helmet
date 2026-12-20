#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$BASH_SOURCE")/../.." && pwd)"
ELF="$ROOT/firmware/target/thumbv7em-none-eabihf/release/helmet-firmware"
TEMPLATE="$ROOT/firmware/renode/nrf52840dk.resc.in"
SCENARIO_JSON="${RENODE_SCENARIO_JSON:-$ROOT/firmware/renode/default-scenario.json}"
if [[ "${RENODE_BUILD_FIRMWARE:-1}" == "1" ]]; then
  if ! command -v cargo >/dev/null 2>&1; then
    echo "[renode] ERROR: cargo is required to build the sensor-test firmware." >&2
    exit 1
  fi
  cargo rustc --locked --manifest-path "$ROOT/firmware/Cargo.toml" --target thumbv7em-none-eabihf --release --features renode-sensor-test --bin helmet-firmware -- -C link-arg=--undefined=HELMET_BOOT_TICKS -C link-arg=--undefined=HELMET_RENODE_STATUS
fi
if [[ ! -f "$SCENARIO_JSON" ]]; then
  echo "[renode] ERROR: deterministic scenario JSON not found: $SCENARIO_JSON" >&2
  exit 1
fi
SCENARIO_JSON="$(cd "$(dirname "$SCENARIO_JSON")" && pwd)/$(basename "$SCENARIO_JSON")"
if [[ ! -f "$ELF" ]]; then
  echo "[renode] ERROR: firmware ELF not found: $ELF" >&2
  exit 1
fi
if ! command -v docker >/dev/null 2>&1; then
  echo "[renode] ERROR: docker is not installed on the host." >&2
  exit 1
fi
if ! command -v arm-none-eabi-nm >/dev/null 2>&1 || ! command -v arm-none-eabi-readelf >/dev/null 2>&1 || ! command -v arm-none-eabi-objdump >/dev/null 2>&1; then
  echo "[renode] ERROR: arm-none-eabi-nm/readelf/objdump are missing; install binutils-arm-none-eabi." >&2
  exit 1
fi
# The linker owns the Cortex-M vector table location. Read __vector_table
# directly rather than guessing from PT_LOAD ordering or physical addresses.
PROGRAM_HEADERS="$(arm-none-eabi-readelf -lW "$ELF")"
echo "[renode] ELF LOAD program headers (Type Offset VirtAddr PhysAddr FileSiz MemSiz Flags Align):"
printf '%s\n' "$PROGRAM_HEADERS" | awk '$1 == "LOAD" { print }'
if ! printf '%s\n' "$PROGRAM_HEADERS" | awk '$1 == "LOAD" && $(NF-1) == "E" { found = 1 } END { exit !found }'; then
  echo "[renode] ERROR: firmware ELF has no executable LOAD segment; linker script was not applied." >&2
  printf '%s\n' "$PROGRAM_HEADERS" >&2
  exit 1
fi
NM_OUTPUT="$(arm-none-eabi-nm -n "$ELF")"
VECTOR_TABLE_ADDRESS="$(awk '$NF == "__vector_table" { print "0x" $1; exit }' <<< "$NM_OUTPUT")"
if [[ -z "$VECTOR_TABLE_ADDRESS" ]]; then
  echo "[renode] ERROR: __vector_table was not found in the firmware ELF." >&2
  printf '%s\n' "$NM_OUTPUT" | grep -iE 'vector|reset|HELMET|boot' >&2 || true
  exit 1
fi
VECTOR_TABLE_RESET_ADDRESS="$(printf '0x%08x' "$((VECTOR_TABLE_ADDRESS + 4))")"
echo "[renode] linker-defined vector table address: $VECTOR_TABLE_ADDRESS"
echo "[renode] linker-defined reset-vector word address: $VECTOR_TABLE_RESET_ADDRESS"
VECTOR_TABLE_DUMP="$(arm-none-eabi-objdump -s -j .vector_table "$ELF" 2>&1)" || {
  echo "[renode] ERROR: unable to inspect the linked .vector_table section." >&2
  printf '%s\n' "$VECTOR_TABLE_DUMP" >&2
  exit 1
}
echo "[renode] ELF .vector_table section dump:"
while IFS= read -r line; do echo "[renode] $line"; done <<< "$VECTOR_TABLE_DUMP"
if ! grep -Eq '^[[:space:]]*[[:xdigit:]]+[[:space:]]+[[:xdigit:]]{8}' <<< "$VECTOR_TABLE_DUMP"; then
  echo "[renode] ERROR: linked .vector_table section contains no emitted words." >&2
  exit 1
fi
ADDRESS="$(awk '$NF == "HELMET_BOOT_TICKS" { print "0x" $1; exit }' <<< "$NM_OUTPUT")"
if [[ -z "$ADDRESS" ]]; then
  echo "[renode] ERROR: HELMET_BOOT_TICKS was not found in the firmware ELF." >&2
  printf '%s\n' "$NM_OUTPUT" | grep -iE 'HELMET|boot' >&2 || true
  exit 1
fi
echo "[renode] boot counter symbol address: $ADDRESS"
STATUS_ADDRESS="$(awk '$NF == "HELMET_RENODE_STATUS" { print "0x" $1; exit }' <<< "$NM_OUTPUT")"
if [[ -z "$STATUS_ADDRESS" ]]; then
  echo "[renode] ERROR: HELMET_RENODE_STATUS was not found; build with renode-sensor-test." >&2
  exit 1
fi
STATUS_SAMPLES_ADDRESS="$(printf '0x%08x' "$((STATUS_ADDRESS))")"
STATUS_MISSED_ADDRESS="$(printf '0x%08x' "$((STATUS_ADDRESS + 4))")"
STATUS_LINK_ADDRESS="$(printf '0x%08x' "$((STATUS_ADDRESS + 8))")"
STATUS_ALERT_ADDRESS="$(printf '0x%08x' "$((STATUS_ADDRESS + 12))")"
echo "[renode] Renode status symbol address: $STATUS_ADDRESS"
echo "[renode] deterministic scenario file: $SCENARIO_JSON"
FIRMWARE_GIT_SHA="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unavailable)"
FIRMWARE_ELF_SHA256="$(sha256sum "$ELF" | awk '{print $1}')"
SCENARIO_SHA256="$(sha256sum "$SCENARIO_JSON" | awk '{print $1}')"
MODEL_SHA256="$(sha256sum "$ROOT/firmware/renode/icm42686.py" | awk '{print $1}')"
SCENARIO_ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["scenario_id"])' "$SCENARIO_JSON")"
SCENARIO_SEED="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["seed"])' "$SCENARIO_JSON")"
SCENARIO_TIMESTAMP_STEP_US="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["timestamp_step_us"])' "$SCENARIO_JSON")"
echo "[renode] firmware_git_sha=$FIRMWARE_GIT_SHA"
echo "[renode] firmware_elf_sha256=$FIRMWARE_ELF_SHA256"
echo "[renode] model_revision=icm42686-ds000348-r1.4-v1"
echo "[renode] model_datasheet_revision=DS-000348-Rev-1.4-2024-11-19"
echo "[renode] model_sha256=$MODEL_SHA256"
echo "[renode] scenario_id=$SCENARIO_ID"
echo "[renode] scenario_seed=$SCENARIO_SEED"
echo "[renode] scenario_timestamp_step_us=$SCENARIO_TIMESTAMP_STEP_US"
echo "[renode] scenario_sha256=$SCENARIO_SHA256"
SCRIPT="$(mktemp)"
trap 'rm -f "$SCRIPT"' EXIT
sed -e "s/__BOOT_COUNTER_ADDRESS__/$ADDRESS/" \
  -e "s/__VECTOR_TABLE_ADDRESS__/$VECTOR_TABLE_ADDRESS/" \
  -e "s/__VECTOR_TABLE_RESET_ADDRESS__/$VECTOR_TABLE_RESET_ADDRESS/" \
  -e "s/__STATUS_SAMPLES_ADDRESS__/$STATUS_SAMPLES_ADDRESS/" \
  -e "s/__STATUS_MISSED_ADDRESS__/$STATUS_MISSED_ADDRESS/" \
  -e "s/__STATUS_LINK_ADDRESS__/$STATUS_LINK_ADDRESS/" \
  -e "s/__STATUS_ALERT_ADDRESS__/$STATUS_ALERT_ADDRESS/" "$TEMPLATE" > "$SCRIPT"
echo "[renode] starting pinned Renode container."
docker run --rm \
  -v "$ROOT:/workspace" \
  -v "$SCENARIO_JSON:/tmp/helmet-scenario.json:ro" \
  -v "$SCRIPT:/tmp/helmet-nrf52840dk.resc:ro" \
  mcr.microsoft.com/dotnet/runtime:10.0-noble \
  bash -lc '
    set -euo pipefail
    echo "[renode] installing runtime prerequisites."
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends ca-certificates wget
    echo "[renode] downloading Renode 1.17.1."
    wget --server-response --timeout=30 --tries=3 https://github.com/renode/renode/releases/download/v1.17.1/renode-1.17.1.linux.tar.gz -O /tmp/renode.tar.gz > /tmp/renode-download.log 2>&1
    tail -n 20 /tmp/renode-download.log
    echo "[renode] verifying the official archive SHA-256."
    echo "d47db2dbdea8f1c47cd6a2b6cfe08c19939d5429fad9a7939e87280387867bbe  /tmp/renode.tar.gz" | sha256sum --check
    echo "[renode] extracting the verified archive."
    tar -xzf /tmp/renode.tar.gz -C /opt
    RENODE_BIN="$(find /opt -maxdepth 4 -type f -name renode -perm /111 -print -quit)"
    if [[ -z "$RENODE_BIN" ]]; then
      echo "[renode] ERROR: executable not found after extraction." >&2
      find /opt -maxdepth 4 -type f -name renode -print >&2 || true
      exit 1
    fi
    echo "[renode] resolved executable: $RENODE_BIN"
    RENODE_VERSION_OUTPUT="$("$RENODE_BIN" --version)"
    echo "[renode] version: $RENODE_VERSION_OUTPUT"
    grep -Fq "1.17.1" <<< "$RENODE_VERSION_OUTPUT"
    echo "[renode] executing the nRF52840 DK startup script."
    "$RENODE_BIN" --disable-gui --console -p /tmp/helmet-nrf52840dk.resc
    echo "[renode] Renode exited successfully."
  '
