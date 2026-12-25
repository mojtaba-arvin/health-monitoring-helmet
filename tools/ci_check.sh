#!/usr/bin/env bash
# Canonical T1 check sequence; no argument preserves the complete T0/T1 suite.
set -euo pipefail

SUITE="${1:-full}"
DOCS_CHECKED_SEPARATELY="${2:-false}"
python3 tools/size_guard.py
python3 tools/quality/check.py --base origin/main --head HEAD

if ! command -v node >/dev/null 2>&1; then
  echo "Node.js is required for closed-PR workflow selector tests." >&2
  exit 1
fi
node tests/ci/closed_pr_run_selection.test.js

check_second_vendor_bsp() {
  local manifest="crates/helmet-bsp-second-vendor/Cargo.toml"
  local target="thumbv8m.main-none-eabihf"
  rustup toolchain install 1.88.0 --profile minimal --component rustfmt --component clippy
  rustup target add --toolchain 1.88.0 "$target"
  cargo +1.88.0 fmt --manifest-path "$manifest" -- --check
  cargo +1.88.0 clippy --manifest-path "$manifest" --target "$target" --features stm32u585ci --locked -- -D warnings
  cargo +1.88.0 check --manifest-path "$manifest" --target "$target" --features stm32u585ci --locked
  cargo +1.88.0 test --manifest-path "$manifest" --locked
  python3 crates/helmet-bsp-second-vendor/check_licenses.py --manifest-path "$manifest" --locked --toolchain 1.88.0
  local ppg_manifest="crates/helmet-drivers-ppg-max86141/Cargo.toml"
  cargo +1.88.0 clippy --manifest-path "$ppg_manifest" --target "$target" --locked -- -D warnings
  cargo +1.88.0 check --manifest-path "$ppg_manifest" --target "$target" --locked
  local max30102_manifest="crates/helmet-drivers-ppg-max30102/Cargo.toml"
  cargo +1.88.0 clippy --manifest-path "$max30102_manifest" --target "$target" --locked -- -D warnings
  cargo +1.88.0 check --manifest-path "$max30102_manifest" --target "$target" --locked
  local icm42686_manifest="crates/helmet-drivers-imu-icm42686/Cargo.toml"
  cargo +1.88.0 clippy --manifest-path "$icm42686_manifest" --target "$target" --locked -- -D warnings
  cargo +1.88.0 check --manifest-path "$icm42686_manifest" --target "$target" --locked
}

case "$SUITE" in
  full)
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
    cargo fmt --manifest-path hil/Cargo.toml -- --check
    cargo clippy --manifest-path hil/Cargo.toml --all-targets --locked -- -D warnings
    cargo test --manifest-path hil/Cargo.toml --locked
    check_second_vendor_bsp
    python3 -m compileall -q tools tests
    python3 -m unittest discover -s tests -v
    ;;
  rust)
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
    cargo fmt --manifest-path hil/Cargo.toml -- --check
    cargo clippy --manifest-path hil/Cargo.toml --all-targets --locked -- -D warnings
    cargo test --manifest-path hil/Cargo.toml --locked
    check_second_vendor_bsp
    ;;
  python)
    python3 -m compileall -q tools tests
    python3 -m unittest discover -s tests -v
    ;;
  *)
    echo "Unknown CI suite '$SUITE'; refusing to skip validation." >&2
    exit 2
    ;;
esac

# Evidence checks remain mandatory for every implementation suite. Documentation
# integrity and traceability run in ci-docs when that workflow is triggered, avoiding
# duplicate execution for mixed code/documentation PRs.
python3 tools/evidence validate
python3 tools/results_from_manifests.py --check
if [[ "$DOCS_CHECKED_SEPARATELY" != "true" ]]; then
  python3 tools/trace.py
  python3 tools/docs_check.py
fi
