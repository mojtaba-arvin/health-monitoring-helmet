# System architecture

The default deployment is a local-first software product. One WSGI Dashboard serves the operator UI and local profile/device workflows. The Gateway service and SQLite-backed store provide the local event and incident workflow. A separate central service supports multi-site telemetry and the responder PWA over a local HTTPS origin.

## Main components

- Dashboard: operator overview, synthetic demo, profile builder, profile simulation, device inventory, diagnostics, telemetry and import tools.
- Gateway: authenticated event ingestion, device and incident state transitions, authorization, idempotency and audit records.
- Store: durable local state for events, devices, incidents and operational records.
- Profile registry: immutable design-profile revisions, content hashes, declarative compatibility and selection checks.
- Device registry: pseudonymous instance inventory and component metadata; it is not a live hardware probe.
- Central service: site-scoped telemetry and responder workflow over the configured local HTTPS endpoint.
- Responder PWA: a local workflow for viewing and acknowledging assigned incidents; adapter receipt and human acknowledgement remain distinct.
- Simulation: deterministic fixture generators and profile previews for software contract testing.
- Native resolver: bounded declarative capability resolution; it does not load or execute arbitrary drivers.

The implementation entry points include dashboard/server.py, gateway/service.py, gateway/store.py, dashboard/profile_simulation.py, and sim/scenarios/runner.py.

## Data flow

1. A software adapter or synthetic fixture produces an event with an explicit source and status.
2. The Gateway validates authorization, schema, sequence and idempotency constraints.
3. The store persists the event and updates the derived device/incident view.
4. The Dashboard presents state, freshness, diagnostics and event history.
5. The responder workflow consumes an authorized incident assignment and records its own acknowledgement.

The interactive demo uses deterministic synthetic events through the same local service and event store. It is not a separate hardware simulator and does not imply a sensor is connected.

## Why the boundaries are separate

The profile registry describes intended design. The device registry describes an observed instance. Evidence records describe a test or inspection procedure tied to an exact profile and assembly. Combining these into one mutable device record would make it too easy to confuse an intended design with a verified physical assembly.

The architecture and data-lifecycle sources are [end-to-end system architecture](../architecture/end-to-end-system-architecture.md), [domain model](../architecture/domain-model.md), and [data lifecycle](../privacy/data-lifecycle.md).