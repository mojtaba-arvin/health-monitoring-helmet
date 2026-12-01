#!/usr/bin/env bash
# Canonical T1 check sequence; no argument preserves the complete T0/T1 suite.
set -euo pipefail

SUITE="${1:-full}"
python3 tools/size_guard.py

case "$SUITE" in
  full)
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
    python3 -m compileall -q tools tests
    python3 -m unittest discover -s tests -v
    ;;
  rust)
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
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

# Shared integrity/evidence checks remain mandatory for every implementation suite.
python3 tools/evidence validate
python3 tools/results_from_manifests.py --check
python3 tools/trace.py
python3 tools/docs_check.py
