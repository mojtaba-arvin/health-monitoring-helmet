# Officers' Health-Monitoring Helmet

Private software project for a modular helmet-based occupational health-monitoring system.

## Start here (new agent)

1. Read [AGENTS.md](AGENTS.md) and [verified project status](docs/STATUS.md).
2. Follow the [agent readiness contract](docs/spec/AGENT-READINESS.md).
3. Read the [engineering contract](docs/spec/ENGINEERING-CONTRACT.md), [milestone acceptance criteria](docs/spec/ACCEPTANCE.md), and [specification coverage matrix](docs/spec/COVERAGE-MATRIX.md).
4. Review [human decision gates](docs/spec/HUMAN-GATES.md), [path ownership](docs/OWNERS.md), [requirements](docs/requirements/requirements.yaml), [hazards](docs/safety/hazards.yaml), and the relevant ADR before changing a contract.
5. Verify the live GitHub state. Work from an Issue on an `agent/<issue>-<slug>` branch. Never push directly to `main`.

## Authority and evidence

The engineering contract is the sanitized technical source of truth. ADRs record approved decisions and deviations; unresolved conflicts are blockers. The private working brief is intentionally not copied verbatim into Git. Use the evidence vocabulary in the agent readiness contract: DOCUMENTED, IMPLEMENTED, TESTED, CI_VERIFIED, HARDWARE_VERIFIED, SCIENTIFICALLY_VALIDATED, BLOCKED, and UNVERIFIED are not interchangeable.

## Architecture map

| Area | Purpose |
|---|---|
| `crates/helmet-core` | Deterministic `no_std` processing core |
| `crates/helmet-hal` | Sensor and channel ports/adapters |
| `crates/helmet-proto`, `proto/` | Telemetry codec and wire schema |
| `firmware/` | MCU application and board integration |
| `sim/` | Synthetic sensors, channels, and fault injection |
| `crates/helmet-py` | Python binding to the shared Rust core (planned) |
| `eval/` | Reproducible scientific evaluation |
| `gateway/` | Local-first ingress, storage, API, and replay |
| `dashboard/` | Live status and session replay |
| `hil/` | Hardware bring-up and conformance |
| `tools/`, `.github/` | Engineering gates and CI |
| `docs/`, `evidence/` | Decisions, traceability, protocols, and small evidence manifests |

## Current implementation boundary

The repository is a foundation, not a finished monitoring system. HR/SpO2 estimation, fall detection, alert thresholds, physical drivers, firmware, gateway service, dashboard, and scientific evaluation are not yet implemented. Sensor/board selections and protocol wire parameters remain open.

Simulation is implementation verification only; it does not establish physiological accuracy. No medical, regulatory, or functional-safety certification is claimed. Do not commit health data, raw datasets, credentials, private research plans, budgets, or agent prompts.

## Development checks

- `just check`: format, clippy, Rust/Python smoke tests, traceability, and size policy.
- `just test <area>`: current workspace and Python smoke tests.
- `just sim`: currently only simulator package smoke tests; full simulation is planned.
- `just budget`: currently reports that billing usage integration is not configured.
- `just exp <id>`: intentionally fails until an experiment is registered.

See [project status](docs/STATUS.md) for verified progress and blockers.
