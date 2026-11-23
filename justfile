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
    python3 -m compileall -q tools tests
    python3 -m unittest discover -s tests -v
    python3 tools/evidence validate
    python3 tools/results_from_manifests.py --check
    python3 tools/trace.py
    python3 tools/docs_check.py

test area:
    cargo test --workspace --locked
    python3 -m unittest discover -s tests -v

sim:
    python3 tools/budget.py --repo "mojtaba-arvin/health-monitoring-helmet" --tier T2 --manual
    python3 -m unittest discover -s sim/tests -v

gate:
    @echo "Advisory only until repository branch controls and independent review are configured."

budget tier="T1":
    python3 tools/budget.py --repo "mojtaba-arvin/health-monitoring-helmet" --tier "{{tier}}" --set-mode

budget-manual tier="T2":
    python3 tools/budget.py --repo "mojtaba-arvin/health-monitoring-helmet" --tier "{{tier}}" --manual --set-mode

exp id:
    python3 tools/experiment.py "{{id}}" --verify-only
    python3 tools/budget.py --repo "mojtaba-arvin/health-monitoring-helmet" --tier T4 --protocol-tag "protocol/{{id}}-v1"
    @echo "T4 remains disabled until the dedicated evidence workflow and archive prerequisites are verified." >&2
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
