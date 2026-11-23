set shell := ["bash", "-euo", "pipefail", "-c"]
default:
    @just --list
setup:
    rustup show
    python3 --version
check: size-guard
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets --locked -- -D warnings
    cargo test --workspace --locked
    python3 -m unittest discover -s tests -v
    python3 tools/trace.py
test area:
    cargo test --workspace --locked
    python3 -m unittest discover -s tests -v
sim:
    python3 -m unittest discover -s tests -v
gate:
    @echo "Advisory only until branch protection and independent review are configured."
budget:
    @echo "Billing usage API is not configured; do not assume budget availability."
exp id:
    @echo "No experiments registered: {{id}}" >&2
    exit 2
fig:
    @echo "No figures registered." >&2
    exit 2
size-guard:
    python3 tools/size_guard.py
bootstrap:
    python3 tools/bootstrap_repo.py
bootstrap-apply:
    python3 tools/bootstrap_repo.py --apply
