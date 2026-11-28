# Officers' Health-Monitoring Helmet

Private software project for a modular helmet-based occupational health-monitoring system.

## Start here (new agent)

1. Read [AGENTS.md](AGENTS.md) and the dated [project status snapshot](docs/STATUS.md).
2. Read the canonical [Software Engineering Specification](docs/spec/ENGINEERING.md) before interpreting the project scope.
3. Follow the [agent readiness contract](docs/spec/AGENT-READINESS.md), [multi-agent orchestration contract](docs/spec/AGENT-ORCHESTRATION.md), and [first-arrival test protocol](docs/spec/ONBOARDING-TEST.md).
4. Read the [engineering implementation contract](docs/spec/ENGINEERING-CONTRACT.md), [milestone acceptance criteria](docs/spec/ACCEPTANCE.md), and [specification coverage matrix](docs/spec/COVERAGE-MATRIX.md).
5. Review [decision and external-authorization policy](docs/spec/HUMAN-GATES.md), [path ownership](docs/OWNERS.md), [requirements](docs/requirements/requirements.yaml), [hazards](docs/safety/hazards.yaml), and relevant ADRs.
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
| `tools/`, `.github/` | M0/M1 tooling includes task-DAG validation, global T1 admission, manifest validation, and agent-owned research, decisions, implementation, and verification; T2–T4 remain milestone-gated and external execution remains separately approved |
| `docs/`, `evidence/` | Specification, orchestration/CI contracts, traceability, and validated small run manifests; sanitized derived bundles are designated for GitHub Releases |

## M0 foundation closeout (completed)

M0 is complete. PR #99 merged the independent Blind Onboarding evidence; Issues #48, #51, and #4 are closed. M1 entry and approval infrastructure are also complete through Issues #52 and #53, with implementation merged in PRs #102 and #103.

## Current phase and implementation boundary

The current phase and next work are determined from live GitHub state and the task DAG. Mechanical human-gate / blocked-human requirements are removed: agents may make research and engineering decisions with primary-source evidence, ADRs, tests, substantive review, and exact-head CI. External ethics, consent, data rights, legal/privacy, procurement/payment, and physical-safety prerequisites remain applicable; simulation is not hardware or physiological validation.

Product priority is to finish M1 as a deterministic, testable core and simulator before starting sequential M2–M5 work. The next implementation chain is approved sensor contract → deterministic Rust core → typed HAL → seeded simulator/fault injection → Python parity → baseline evaluation and alert FSM. No hardware purchase, participant data collection, or physiological accuracy claim is authorized by proposal preparation. No project-specific billing integration or private backup/restore provisioning is required.

The owner authorized M0–M5 planning and implementation on 2026-11-24 (recorded in Issue #4 and ADR 0014). Milestone entry/exit gates and evidence requirements remain mandatory; mechanical owner-attestation gates are removed. Agents make decisions through research, trade-off analysis, ADRs, tests, and review. External ethics/consent/data rights, legal obligations, procurement/payment authorization, and physical safety remain separate prerequisites. No physiological or hardware claim may exceed the evidence.

Simulation is implementation verification only; it does not establish physiological accuracy. No medical, regulatory, or functional-safety certification is claimed. Do not commit health data, raw datasets, credentials, private research plans, budgets, prompts, or agent conversations.



## GitHub Free / private-repository enforcement boundary

The owner has made a standing decision: this repository remains **private**, and no paid GitHub plan will be purchased to obtain branch-protection features. GitHub returned HTTP 403 for the private-repository branch-protection endpoint with the explicit plan message that GitHub Pro or public visibility is required. Treat this as an accepted, non-actionable platform limitation—not an open engineering blocker.

Agents MUST NOT make the repository public, change its visibility, recommend a paid upgrade as routine remediation, repeatedly probe branch-protection or ruleset endpoints, attempt to configure those features, or create follow-up work to obtain them under the current plan and visibility constraints. Do not spend further task time on this topic unless the owner explicitly changes the private/no-paid-plan decision.

Keep the existing compensating controls: short-lived task branches, the authorized exact-head CI/T0/dependency/ADR merge workflow, and the post-push main-guard. Describe these accurately: they are repository workflow controls, **not GitHub-enforced branch protection**. main-guard is detective and runs after a push; it cannot prevent a direct push by an actor with write access. The residual direct-push risk is accepted under the current account constraints. Do not claim that CI or tools/merge.sh makes the GitHub branch-protection limitation disappear.

## Development checks (for authorized M0 and later work)

- `just check`: format, Clippy, Rust/Python smoke tests, traceability and size policy.
- `just test <area>`: current workspace and Python smoke tests.
- `just sim`: currently only the Python package smoke test; no simulator is implemented.
- `just bootstrap`: read-only bootstrap preview for `mojtaba-arvin/health-monitoring-helmet`; pass a different `repo` argument to target another repository.
- `just bootstrap-apply`: applies labels, milestones, and squash-only/branch-cleanup repository settings using `gh auth login` with repository Administration write access. It does not configure branch protection, rulesets, secrets, or external repositories. Always review the dry-run first.
- `CI_MODE` controls T1 admission slots only; it is not a billing measurement. No `just budget` command or project-specific billing guard exists.
- `just exp <id>`: intentionally fails until an experiment is registered.

See [project status](docs/STATUS.md), [CI admission controls](docs/spec/CI-BUDGET-CONTROLS.md), [evidence manifest policy](evidence/MANIFESTS.md), and the live M1 task graph for current state. Verify live GitHub state before acting.
