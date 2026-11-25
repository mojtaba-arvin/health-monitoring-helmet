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
    cargo build -p helmet-py --locked
    python3 -m compileall -q tools tests
    python3 -m unittest discover -s tests -v
    python3 tools/evidence validate
    python3 tools/results_from_manifests.py --check
    python3 tools/trace.py
    python3 tools/docs_check.py

test area:
    cargo test --workspace --locked
    cargo build -p helmet-py --locked
    python3 -m unittest discover -s tests -v

sim:
    python3 -m unittest discover -s tests -p 'test_simulator.py' -v

gate task:
    python3 tools/gates.py --task "{{task}}" --close

exp id:
    python3 tools/experiment.py "{{id}}" --verify-only
    @echo "T4 remains disabled until approved protocol, ethics/data rights, and evidence workflow gates are satisfied." >&2
    exit 2

fig:
    @echo "No figures registered." >&2
    exit 2

size-guard:
    python3 tools/size_guard.py

bootstrap repo="mojtaba-arvin/health-monitoring-helmet":
    python3 tools/bootstrap_repo.py --repo "{{repo}}"

bootstrap-apply repo="mojtaba-arvin/health-monitoring-helmet":
    python3 tools/bootstrap_repo.py --repo "{{repo}}" --apply

plan:
    python3 tools/seed-plan.py

next:
    python3 tools/orchestrate.py next --json

slots:
    python3 tools/orchestrate.py slots

status:
    python3 tools/orchestrate.py status

sweep:
    python3 tools/orchestrate.py sweep

work:
    python3 tools/orchestrate.py work --loop
