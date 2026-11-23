# Officers' Health-Monitoring Helmet

Private software project for a modular helmet-based occupational health-monitoring system.

## Start here (new agent)

1. Read [AGENTS.md](AGENTS.md) and the dated [project status snapshot](docs/STATUS.md).
2. Read the canonical [Software Engineering Specification](docs/spec/ENGINEERING.md) before interpreting the project scope.
3. Follow the [agent readiness contract](docs/spec/AGENT-READINESS.md), [multi-agent orchestration contract](docs/spec/AGENT-ORCHESTRATION.md), and [first-arrival test protocol](docs/spec/ONBOARDING-TEST.md).
4. Read the [engineering implementation contract](docs/spec/ENGINEERING-CONTRACT.md), [milestone acceptance criteria](docs/spec/ACCEPTANCE.md), and [specification coverage matrix](docs/spec/COVERAGE-MATRIX.md).
5. Review [human decision gates](docs/spec/HUMAN-GATES.md), [path ownership](docs/OWNERS.md), [requirements](docs/requirements/requirements.yaml), [hazards](docs/safety/hazards.yaml), and relevant ADRs.
6. Verify live GitHub state: default branch, HEAD SHA, open PRs/Issues, and latest relevant Actions runs. STATUS is a dated snapshot, not a live source.
7. Work from an Issue on an `agent/<issue>-<slug>` branch. Never push directly to `main`.

## Authority and evidence

`docs/spec/ENGINEERING.md` is the canonical sanitized engineering specification. `docs/spec/ENGINEERING-CONTRACT.md` supplies concise implementation invariants; ADRs record approved decisions/deviations. Conflicts are blockers. The private working brief is intentionally not copied verbatim into Git. Evidence states in AGENT-READINESS are not interchangeable.

## Architecture map

| Component | Purpose and current implementation boundary |
|---|---|
| `crates/helmet-core` | Deterministic `no_std` processing primitives; physiological algorithms are not implemented |
| `crates/helmet-hal`, `contracts/sensors/` | Minimal typed sensor status contract; no physical driver or approved sensor models |
| `crates/helmet-proto`, `proto/` | Draft telemetry envelope; no normative wire format or codec |
| `firmware/` | Planned Embassy MCU tasks; no firmware implementation |
| `sim/` | Package placeholder; see [simulator status](sim/README.md) |
| `crates/helmet-py` | Planned PyO3 binding; not implemented |
| `eval/` | Package placeholder; see [evaluation status](eval/README.md) |
| `gateway/` | Package placeholder; see [gateway status](gateway/README.md) |
| `dashboard/` | Documentation placeholder; no dashboard implementation |
| `hil/` | Bring-up placeholder; hardware and HIL are blocked |
| `tools/`, `.github/` | M0 tooling includes task-DAG validation, global T1 admission, and manifest validation; T2–T4 and billing-aware budget enforcement remain open |
| `docs/`, `evidence/` | Specification, orchestration/CI contracts, traceability, and validated small run manifests; private archive/backup/restore remain blocked |

## Current phase and implementation boundary

The current phase is **M0 foundation closeout**. Documentation/specification alignment is complete, but M0 remains open until all acceptance evidence is recorded.

Authorized M0 work includes repository governance, onboarding, documentation/traceability validation, build and test tooling, lockfile policy, CI/budget controls where account access and command behaviour are verified, repository bootstrap, size-guard negative tests, and backup setup only after destination access is proven.

M0 does not authorize product functionality. HR/SpO2 estimation, impact/fall/stillness detection, risk and alert behaviour, physical drivers, firmware, telemetry codecs or byte-level protocol decisions, simulator models, scientific evaluation, gateway services, dashboard behaviour, and HIL remain unimplemented and phase-gated. M1–M5 require separate explicit owner authorization and all relevant human gates. A repository-maintenance or merge instruction is not approval of hardware, safety, privacy, scientific, regulatory, or publication decisions.

Simulation is implementation verification only; it does not establish physiological accuracy. No medical, regulatory, or functional-safety certification is claimed. Do not commit health data, raw datasets, credentials, private research plans, budgets, prompts, or agent conversations.

## Development checks (for authorized M0 and later work)

- `just check`: format, Clippy, Rust/Python smoke tests, traceability and size policy.
- `just test <area>`: current workspace and Python smoke tests.
- `just sim`: currently only the Python package smoke test; no simulator is implemented.
- `just bootstrap`: read-only bootstrap preview for `mojtaba-arvin/health-monitoring-helmet`; pass a different `repo` argument to target another repository.
- `just bootstrap-apply`: applies labels, milestones, and squash-only/branch-cleanup repository settings using `gh auth login` with repository Administration write access. It does not configure branch protection, rulesets, secrets, or external repositories. Always review the dry-run first.
- `just budget`: currently reports that billing usage integration is not configured.
- `just exp <id>`: intentionally fails until an experiment is registered.

See [project status](docs/STATUS.md), [CI scheduling and budget controls](docs/spec/CI-BUDGET-CONTROLS.md), [evidence manifest policy](evidence/MANIFESTS.md), and [Issue #4](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/4) for M0 blockers. Verify live GitHub state before acting.
