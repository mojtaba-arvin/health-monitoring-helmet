# Officers' Health-Monitoring Helmet

Private software project for a modular helmet-based occupational health-monitoring system.

## Start here (new agent)

1. Read [AGENTS.md](AGENTS.md) and the [canonical engineering specification](docs/spec/ENGINEERING.md).
2. Read the canonical [Software Engineering Specification](docs/spec/ENGINEERING.md) before interpreting the project scope.
3. Follow the [agent readiness contract](docs/spec/AGENT-READINESS.md), [multi-agent orchestration contract](docs/spec/AGENT-ORCHESTRATION.md), and [first-arrival test protocol](docs/spec/ONBOARDING-TEST.md), plus the [work-package execution contract](docs/spec/WORK-PACKAGE-EXECUTION.md).
4. Read the [engineering implementation contract](docs/spec/ENGINEERING-CONTRACT.md), [milestone acceptance criteria](docs/spec/ACCEPTANCE.md), and [specification coverage matrix](docs/spec/COVERAGE-MATRIX.md).
5. Review [decision and external-authorization policy](docs/spec/HUMAN-GATES.md), [path ownership](docs/OWNERS.md), [requirements](docs/requirements/requirements.yaml), [hazards](docs/safety/hazards.yaml), and relevant ADRs.
6. Use live [GitHub Issues](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues), [Pull Requests](https://github.com/mojtaba-arvin/health-monitoring-helmet/pulls), and [Actions](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions) as the current project-status surface; `docs/plan/plan.yaml` is the canonical task DAG.
7. Work from an open Issue on a `<type>/issue-<number>-<slug>` branch. Never create `agent/*` branches; retire legacy refs only after the classification and safe-cleanup procedure in the branch lifecycle skill. Never push directly to `main`.

## Authority and evidence

`docs/spec/ENGINEERING.md` is the canonical sanitized engineering specification. `docs/spec/ENGINEERING-CONTRACT.md` supplies concise implementation invariants; ADRs record approved decisions/deviations. Conflicts are blockers. The private working brief is intentionally not copied verbatim into Git. Evidence states in AGENT-READINESS are not interchangeable.

## Architecture map

| Component | Stable responsibility and evidence boundary |
|---|---|
| `crates/helmet-core` | Deterministic `no_std` processing primitives and alert state machine; physiological thresholds remain unset and no diagnostic claims are made |
| `crates/helmet-hal`, `contracts/sensors/` | Typed sensor-port contracts and simulator backend; no physical sensor driver or approved production sensor model |
| `crates/helmet-proto`, `proto/` | Typed telemetry envelope and protocol design boundary; normative wire encoding follows the M2 protocol decision |
| `firmware/` | Reserved for Embassy MCU tasks; firmware execution is milestone-gated |
| `sim/` | Deterministic seeded raw-count fixtures and channel/sequence fault injection; not a physiological or hardware simulator |
| `crates/helmet-py` | Python batch bridge to the Rust core; offline/batch use, not a per-sample real-time path |
| `eval/` | Synthetic-only metrics and a separate event/ground-truth harness; fixture metrics are not detector-performance or scientific evidence |
| `gateway/`, `dashboard/` | Local-first gateway and operator dashboard remain planned components; no deployed telemetry data plane is claimed |
| `hil/` | Reserved for physical bring-up and HIL; no physical board test or HIL result is claimed |
| `tools/`, `.github/` | Plan validation/seeding, targeted T1 routing, exact-head CI, evidence gates, and authorized integration |
| `docs/`, `evidence/` | Canonical engineering contracts, ADRs, traceability, and sanitized evidence manifests; no routine status ledger |

Roadmap progress is intentionally not duplicated in this README. Use the live GitHub Issues, PRs, milestone dependencies, and Actions linked above.
 
## M0 foundation closeout (completed)

M0 is complete. PR #99 merged the independent Blind Onboarding evidence; Issues #48, #51, and #4 are closed. M1 entry and approval infrastructure are also complete through Issues #52 and #53, with implementation merged in PRs #102 and #103.

## Current phase and implementation boundary

The current executable phase, blockers, and next tasks are determined from the canonical task DAG and live GitHub Issues/PRs/Actions. This README intentionally does not duplicate that status.

## Research and evidence boundaries

M0–M5 sequencing and acceptance are defined by the canonical task DAG and live GitHub dependencies, not by a manually maintained status paragraph. Preserve exact evidence classes: a documented design is not implementation; implementation is not tested; software simulation is not physical HIL, physiological validation, clinical evidence, or scientific confirmation.

No numeric physiological/fall thresholds, diagnostic behavior, confirmed-fall classification, emergency dispatch, or medical claims are authorized without validated requirements and evidence. Do not collect human data or run participant-facing studies until applicable independent ethics, consent, data-rights, privacy/legal, and safety prerequisites are evidenced. Do not commit raw health data, recordings, restricted datasets, credentials, private keys, budgets, or private research plans.

## Development checks (for authorized M0 and later work)

- `just check`: format, Clippy, Rust/Python smoke tests, traceability and size policy.
- `just test <area>`: current workspace and Python smoke tests.
- `just sim`: currently only the Python package smoke test; no simulator is implemented.
- `just bootstrap`: read-only bootstrap preview for `mojtaba-arvin/health-monitoring-helmet`; pass a different `repo` argument to target another repository.
- `just bootstrap-apply`: applies labels, milestones, and squash-only/branch-cleanup repository settings using `gh auth login` with repository Administration write access. It does not configure branch protection, rulesets, secrets, or external repositories. Always review the dry-run first.
- `CI_MODE` controls T1 admission slots only; it is not a billing measurement. No `just budget` command or project-specific billing guard exists.
- `just exp <id>`: intentionally fails until an experiment is registered.

See [CI admission controls](docs/spec/CI-BUDGET-CONTROLS.md), [evidence manifest policy](evidence/MANIFESTS.md), and [the canonical task DAG](docs/plan/plan.yaml). Verify live GitHub state before acting.
