# Officers' Health-Monitoring Helmet

Private software project for a modular helmet-based occupational health-monitoring system.

## Start here (new agent)

1. Read [AGENTS.md](AGENTS.md) and [verified project status](docs/STATUS.md).
2. Read the canonical [Software Engineering Specification](docs/spec/ENGINEERING.md) before interpreting the project scope.
3. Follow the [agent readiness contract](docs/spec/AGENT-READINESS.md).
4. Read the [engineering implementation contract](docs/spec/ENGINEERING-CONTRACT.md), [milestone acceptance criteria](docs/spec/ACCEPTANCE.md), and [specification coverage matrix](docs/spec/COVERAGE-MATRIX.md).
5. Review [human decision gates](docs/spec/HUMAN-GATES.md), [path ownership](docs/OWNERS.md), [requirements](docs/requirements/requirements.yaml), [hazards](docs/safety/hazards.yaml), and relevant ADRs.
6. Verify live GitHub state. Work from an Issue on an `agent/<issue>-<slug>` branch. Never push directly to `main`.

## Authority and evidence

`docs/spec/ENGINEERING.md` is the canonical sanitized engineering specification. `ENGINEERING-CONTRACT.md` supplies the concise implementation invariants; ADRs record approved decisions/deviations. Conflicts are blockers. The private working brief is intentionally not copied verbatim into Git. Evidence states in AGENT-READINESS are not interchangeable.

## Architecture map

| Component | Purpose |
|---|---|
| `crates/helmet-core` | Deterministic `no_std` signal-processing and alert core |
| `crates/helmet-hal`, `contracts/sensors/` | Typed sensor/channel interfaces and sensor contracts |
| `crates/helmet-proto`, `proto/` | Versioned telemetry protocol |
| `firmware/` | Embassy MCU tasks, watchdog and local alert |
| `sim/` | Synthetic sensors, channels and deterministic fault injection |
| `crates/helmet-py` | Python binding to the exact Rust core |
| `eval/` | Reproducible evaluation and scientific metrics |
| `gateway/` | Local-first ingress, SQLite WAL, API and replay |
| `dashboard/` | Live state, fault/stale display and replay |
| `hil/` | Hardware bring-up and driver conformance |
| `tools/`, `.github/` | Engineering tools and CI |
| `docs/`, `evidence/` | Specification, decisions, traceability and small evidence manifests |

## Current phase and implementation boundary

The project is in documentation/specification alignment, not active product development. The repository is a foundation, not a finished monitoring system. HR/SpO2 estimation, fall detection, alert policy, physical drivers, firmware, full simulator, Python binding, gateway service, dashboard, HIL and scientific evaluation are not claimed implemented. Sensor/board selection and protocol wire parameters remain open.

Simulation is implementation verification only; it does not establish physiological accuracy. No medical, regulatory, or functional-safety certification is claimed. Do not commit health data, raw datasets, credentials, private research plans, budgets or agent prompts.

## Development checks (for authorized future implementation)

- `just check`: format, clippy, Rust/Python smoke tests, traceability and size policy.
- `just test <area>`: current workspace and Python smoke tests.
- `just sim`: currently only simulator package smoke tests; full simulation is planned.
- `just budget`: currently reports billing usage integration is not configured.
- `just exp <id>`: intentionally fails until an experiment is registered.

See [project status](docs/STATUS.md) for verified progress and blockers.
