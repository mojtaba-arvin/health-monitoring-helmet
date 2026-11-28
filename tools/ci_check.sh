#!/usr/bin/env bash
# Canonical T1 check sequence shared by local `just check` and GitHub Actions.
set -euo pipefail

python3 tools/size_guard.py
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
python3 -m compileall -q tools tests
python3 -m unittest discover -s tests -v
python3 tools/evidence validate
python3 tools/results_from_manifests.py --check
python3 tools/trace.py
python3 tools/docs_check.py
