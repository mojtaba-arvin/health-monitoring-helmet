set shell := ["bash", "-euo", "pipefail", "-c"]

default:
    @just --list

setup:
    rustup show
    python3 --version

check:
    bash tools/ci_check.sh

test area:
    cargo test --workspace --locked
    python3 -m unittest discover -s tests -v

sim:
    python3 -m unittest discover -s sim/tests -v

gate task:
    python3 tools/gates.py --task "{{task}}" --close

exp id:
    python3 tools/experiment.py "{{id}}" --verify-only
    @echo "Confirmatory scientific T4 experiments remain disabled until signed preregistration, applicable ethics/consent/data-rights approvals, and the dedicated evidence workflow are in place. M1 software verification uses its separate hash-identified workflow." >&2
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

trace-inspect package:
    python3 tools/trace_package.py inspect "{{package}}"

trace-seal package:
    python3 tools/trace_package.py seal "{{package}}"

trace-validate package:
    python3 tools/trace_package.py validate "{{package}}"

trace-replay package:
    python3 tools/trace_package.py replay "{{package}}"
