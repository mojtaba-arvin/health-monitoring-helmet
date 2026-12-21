# Domain-Driven Design Model

**Status:** Normative software architecture; implementation maturity is tracked independently in Issues and evidence manifests.  
**Decision basis:** [ADR 0028](../adr/0028-universal-hardware-platform-and-fleet-operations.md), [ADR 0029](../adr/0029-device-integration-and-signal-processing.md), [ADR 0008](../adr/0008-protocol-wire-contract.md), [ADR 0009](../adr/0009-privacy-retention.md), [ADR 0021](../adr/0021-offline-delivery-and-recovery.md), and [ADR 0024](../adr/0024-milestone-acceptance-and-evidence-authority.md).

This model defines ownership and dependency boundaries. A bounded context is a language and consistency boundary, not a claim that a corresponding deployable service or physical capability is complete. The [end-to-end architecture](end-to-end-system-architecture.md), [hardware platform contract](hardware-platforms.md), and canonical [engineering specification](../spec/ENGINEERING.md) remain authoritative for implementation status and safety limits.

## 1. Domain invariants

1. Raw sensor acquisition, candidate signal processing, local alerting, and bounded buffering continue without Gateway, Internet, central service, Dashboard, or Responder availability.
2. Every value carries source, time, sequence, quality/fault state, configuration identity, and evidence class. Synthetic values remain visibly simulated.
3. Device/profile declarations, driver implementation, host conformance, target build, simulator verification, and physical acceptance are distinct maturity states.
4. Contexts exchange versioned contracts and stable identifiers; they do not share another context's private persistence schema.
5. Tenant, purpose, role, and device scopes are enforced at every authorization boundary. Research data and production operational data remain separated.
6. No context invents physiological thresholds, calibration, physical support, clinical validity, or emergency-response guarantees.

## 2. Bounded contexts and ownership

| Context | Owns | Inputs | Outputs / published contracts | Explicit boundary |
|---|---|---|---|---|
| **Device & Profile** | Device identity, profile revisions, capability declarations, enrollment, firmware/configuration intent, assembly and calibration references | Provisioning records, validated profile documents, device health | Versioned profile/device identity, configuration revision, capability and support-maturity result | Does not own incident assignment, responder workflow, or clinical interpretation |
| **Acquisition & HAL** | Typed sensor-role ports, raw samples, bus/driver status, timestamps, sequence, channel and configuration metadata | Physical driver or deterministic simulator observations | Raw PPG/IMU/environment/location samples and explicit missing/stale/fault states | Drivers do not create physiological estimates, alert decisions, or physical acceptance claims |
| **Signal Processing** | Signal-quality state, deterministic candidate estimators, motion/fall candidate events, algorithm/configuration versions | Raw samples and declared configuration | Candidate estimates/events with quality, uncertainty/validity and provenance | Does not own device enrollment, tenant identity, incident workflow, or persistence |
| **Telemetry & Delivery** | Versioned envelope, framing, sequence/replay semantics, bounded queue, retry and acknowledgement | Raw/candidate events, device identity, transport state | Authenticated telemetry envelope, delivery receipt, replay/deduplication metadata | At-least-once delivery; no exactly-once network claim and no alert-priority loss |
| **Gateway / Edge** | Local ingest, authentication boundary, schema validation, durable store-and-forward, offline operation and upstream synchronization | Telemetry envelopes, local device/profile registry, authenticated commands | Validated event stream, durable receipt, local operational status | Must not depend on Dashboard or central service for local device continuity |
| **Alerting & Event** | Event identity, candidate/confirmed/fault semantics, deterministic event evaluation, alert lifecycle and escalation state | Candidate signal events, device faults, operator configuration and authorized policy | Versioned incident/alert events, deduplicated state transitions and audit references | Local alert path remains independent of network; central event rules cannot rewrite raw sensor truth |
| **Central Operations** | Tenant-scoped operational state, incident records, assignment, acknowledgement, history, retention and export authorization | Authenticated Gateway events and authorized operator actions | Incident/query APIs, scoped event history, authorized notification intents | Does not own sensor drivers or device-local safety decisions |
| **Identity & Access** | User, role, tenant, device principal, credentials, policy and authorization decisions | Enrollment, authentication proofs, scoped requests | Authenticated principal and allow/deny decision with reason | Supplies authorization; does not own device telemetry or incident business state |
| **Response** | Responder assignment, receipt, acknowledgement, action queue, offline intent and conflict resolution | Authorized incident projections and user actions | Responder state changes and delivery/acknowledgement receipts | Consumes incident contracts; never controls sensor sampling or local alert thresholds |
| **Operator Experience** | Dashboard views, profile builder, diagnostics, fleet workflows and presentation state | Authorized read models and operator commands | Validated commands and user-facing projections | Presentation must not become the system of record or alter evidence maturity |
| **Research & Evidence** | Dataset registry, protocol provenance, experiment manifests, derived results, evidence classification and research access boundaries | Synthetic/released data, authorized research inputs, source/configuration metadata | Reproducible manifests, claims, derived artifacts and explicit uncertainty | No raw human data in Git/CI/Releases; no promotion of simulation to clinical or physical evidence |
| **Operations & Observability** | Logs, metrics, traces, SLO measurements, runbooks and operational diagnostics | Sanitized events and correlation context from other contexts | Diagnostic signals and operational projections | Observability is non-critical to the sensing/alert path and must not become a runtime dependency |

## 3. Context relationships

The graph in [dependency-graph.json](c4/dependency-graph.json) defines the permitted service-level dependency direction. Edges mean “consumer depends on provider”; arrows in C4 views show information flow and may therefore point in the opposite direction.

- Device & Profile publishes immutable profile and device identity revisions to Acquisition, Gateway, and authorized Operator workflows.
- Acquisition publishes raw, typed samples to Signal Processing and Telemetry. Signal Processing consumes the same raw contract used by deterministic simulation and host evaluation.
- Signal Processing publishes candidate estimates/events to Alerting and Telemetry. It does not publish latent simulator truth as estimator input.
- Telemetry carries versioned events to Gateway. Gateway validates, persists, deduplicates, and forwards them to Central Operations.
- Alerting consumes candidate events and faults. The device-local alert path is a separate local policy/output boundary and has no dependency on Gateway, Central Operations, or clients.
- Central Operations publishes authorized incident projections to Operator Experience and Response. Response actions return as authenticated, idempotent commands.
- Identity & Access is a shared security capability; it does not become an owner of each context's domain records.
- Research & Evidence consumes explicitly classified data and produces separate manifests. It does not sit in the production ingest or alert critical path.
- Operations & Observability receives sanitized telemetry from contexts; critical contexts never require an observability backend to function.

## 4. Dependency rules

- Dependencies point inward to stable contracts and domain capabilities; vendor SDKs and hardware-specific details remain behind driver/BSP adapters.
- Device Runtime, Signal Processing, local Alerting, Telemetry, Gateway, Central Operations, Event Engine, Persistence, and Identity are critical services.
- Dashboard, Responder UI, Research tooling, reporting, and Observability are non-critical services. Critical services MUST NOT depend on these non-critical services.
- The device-local alert path MUST NOT depend on Gateway, central APIs, cloud, mobile clients, notification providers, or Observability.
- No cyclic service dependency is allowed. Cross-context calls that would create a cycle must be replaced with a versioned event or read model.
- A new dependency requires a documented contract, owner, failure behavior, authorization boundary, and tests. A diagram is not evidence that an implementation exists.

## 5. C4 views

The C4 diagrams are maintained beside the machine-readable graph:

- [Context](c4/context.mmd)
- [Container](c4/container.mmd)
- [Component](c4/component.mmd)
- [Code / critical device path](c4/code.mmd)

The diagrams describe the target software architecture. They do not upgrade a component's implementation or evidence state.
