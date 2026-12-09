#!/usr/bin/env bash
# Canonical T1 check sequence; no argument preserves the complete T0/T1 suite.
set -euo pipefail

SUITE="${1:-full}"
DOCS_CHECKED_SEPARATELY="${2:-false}"
python3 tools/size_guard.py

case "$SUITE" in
  full)
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
    cargo fmt --manifest-path hil/Cargo.toml -- --check
    cargo clippy --manifest-path hil/Cargo.toml --all-targets --locked -- -D warnings
    cargo test --manifest-path hil/Cargo.toml --locked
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
