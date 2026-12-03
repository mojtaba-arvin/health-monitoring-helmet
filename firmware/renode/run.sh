#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$BASH_SOURCE")/../.." && pwd)"
ELF="$ROOT/firmware/target/thumbv7em-none-eabihf/release/helmet-firmware"
TEMPLATE="$ROOT/firmware/renode/nrf52840dk.resc.in"
test -f "$ELF"
command -v docker >/dev/null
command -v arm-none-eabi-nm >/dev/null
ADDRESS="$(arm-none-eabi-nm -n "$ELF" | awk '$3 == "HELMET_BOOT_TICKS" { print "0x" $1; exit }')"
test -n "$ADDRESS"
SCRIPT="$(mktemp)"
trap 'rm -f "$SCRIPT"' EXIT
sed "s/__BOOT_COUNTER_ADDRESS__/$ADDRESS/" "$TEMPLATE" > "$SCRIPT"
docker run --rm \
  -v "$ROOT:/workspace" \
  -v "$SCRIPT:/tmp/helmet-nrf52840dk.resc:ro" \
  mcr.microsoft.com/dotnet/runtime:10.0-noble \
  bash -lc '
    set -euo pipefail
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends ca-certificates wget
    wget -q https://github.com/renode/renode/releases/download/v1.17.1/renode-1.17.1.linux.tar.gz -O /tmp/renode.tar.gz
    echo "d47db2dbdea8f1c47cd6a2b6cfe08c19939d5429fad9a7939e87280387867bbe  /tmp/renode.tar.gz" | sha256sum --check --status
    tar -xzf /tmp/renode.tar.gz -C /opt
    RENODE_BIN="$(find /opt -maxdepth 4 -type f -name renode -perm /111 -print -quit)"
    test -n "$RENODE_BIN"
    RENODE_VERSION_OUTPUT="$("$RENODE_BIN" --version)"
    grep -Fq "1.17.1" <<< "$RENODE_VERSION_OUTPUT"
    "$RENODE_BIN" --disable-gui --console --execute "include @/tmp/helmet-nrf52840dk.resc"
  '
