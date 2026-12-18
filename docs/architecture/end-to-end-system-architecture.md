# End-to-End System Architecture

**Document ID:** HMH-ARCH-E2E  
**Status:** Normative target architecture with an explicitly separated implementation snapshot  
**Version:** 1.0  
**Baseline reviewed:** 2026-12-18, default branch `main` at `c20f46e5e00064caee59f5cc9f1cac69602fd8cc`  
**Scope:** Hardware-independent software product, device integration contracts, telemetry, edge processing, Gateway/server, Dashboard, responder experience, alerts, data lifecycle, deployment and verification.

> This document describes the intended complete software system. It does not claim that every target component is already implemented, that a physical device is qualified, that a physiological estimate is clinically valid, or that an emergency service is guaranteed. Status labels in this document are deliberate: **IMPLEMENTED**, **PARTIAL**, **TARGET**, **SIMULATED**, and **EXTERNAL ACCEPTANCE** are not interchangeable.

## 1. Product intent and design invariants

The product is an occupational monitoring and incident-coordination system. It receives data from a modular sensor assembly or deterministic simulator, evaluates signal and device state, makes local warnings available independently of network connectivity, transfers operational telemetry to an edge Gateway, persists and distributes authorized state to operators, and supports a responder workflow on a phone.

It is an operational monitoring aid, not a medical diagnostic device, clinical decision system, certified functional-safety controller, or guarantee of emergency response. Heart rate, SpO2, motion and fall outputs are candidate estimates/events until validated against appropriately authorized reference evidence. Software simulation is not clinical, physical, calibration, RF, battery, mechanical, or regulatory acceptance.

### 1.1 Non-negotiable invariants

1. **Hardware-independent completion:** every software capability has a typed contract, deterministic fake/simulator, test fixtures and a software acceptance path. No physical board, sensor, radio, site, mobile store, cloud account, SMS provider or external operator is needed to implement or test repository-owned software.
2. **No fake live data:** synthetic samples and simulated location are visibly labelled. A simulator can exercise the production software path but can never be presented as a real worker measurement or physical qualification.
3. **Local safety first:** local warning behavior must not depend on the Gateway, Internet, cloud, phone, notification provider or server. Network loss must not disable local sensing, local fault indication or locally configured warning output.
4. **Fail closed:** missing drivers, unknown profile fields, invalid calibration, low signal quality, stale data, invalid timestamps, incompatible firmware, unsupported transports and untrusted commands produce explicit unavailable/fault/indeterminate states, never plausible defaults.
5. **Evidence maturity is explicit:** declaration, schema validity, capability compatibility, driver implementation, host conformance, target build, simulator verification and physical acceptance are distinct states.
6. **Bounded and deterministic core:** the Rust domain/core path remains platform-independent, timestamp-injected, bounded, deterministic and `no_std`; no I/O, wall-clock reads, unbounded allocation, panic or hidden network dependency in the critical sample path.
7. **At-least-once delivery with idempotency:** retries may duplicate transport delivery. Stable event identity, sequence checks and durable deduplication make replay safe. Do not claim exactly-once network delivery.
8. **Freshness is part of every value:** the UI distinguishes current, delayed, stale, unavailable, invalid, uncertain and simulated data. Last-known data is never relabelled as current.
9. **Privacy by design:** tenant and purpose scopes apply at every read/write boundary. Collect and retain the minimum required data. Synthetic/non-human and human-origin data are explicitly classified.
10. **No invented limits:** physiological thresholds, sampling rates, latency, accuracy, battery life, resource ceilings and retention durations are not selected by intuition. They must be configured from evidence or remain UNSET/UNKNOWN.

## 2. System context and deployment topology

### 2.1 Logical architecture

```mermaid
flowchart LR
  subgraph Device["Helmet / Device Runtime"]
    S["Sensors and virtual sensors"]
    D["Bus drivers and device adapters"]
    H["Typed HAL ports"]
    C["Deterministic signal core"]
    A["Local alert policy and outputs"]
    B["Bounded event/sample buffer"]
    S --> D --> H --> C
    C --> A
    C --> B
  end
  subgraph Edge["Site / Phone / Local Gateway"]
    T["BLE / IP transport adapters"]
    G["Gateway ingest and validation"]
    Q["Durable queue / SQLite WAL"]
    L["Local rules and offline operation"]
    T --> G --> Q
    G --> L
  end
  subgraph Server["Self-hosted central service (target)"]
    I["Device and tenant identity"]
    API["Application API"]
    E["Event and alert engine"]
    DB["Operational store and history"]
    N["Notification outbox and adapters"]
    I --> API
    API --> E
    E --> DB
    E --> N
  end
  subgraph Clients["Human-facing clients"]
    O["Operator Dashboard"]
    R["Responder phone web app / PWA"]
    W["Wearer status / local feedback"]
  end
  B --> T
  Q --> API
  DB --> O
  DB --> R
  N --> O
  N --> R
  A --> W
```

This diagram is a target topology, not a claim that the current repository already contains every box. The current Gateway/Dashboard are local-first software components; a separately deployed multi-site central server and a responder client are target product surfaces.

### 2.2 Deployment profiles

| Profile | Components | Intended use | Software acceptance |
|---|---|---|---|
| Local demo | Simulator, core, local Gateway, Dashboard, demo fixtures | Single developer/operator; no hardware | Fully offline deterministic demo |
| Single-site edge | Real or simulated devices, site Gateway, local Dashboard | Worksite with intermittent Internet | Gateway persists and serves local state through WAN outage |
| Central self-hosted | Central API, event/alert service, persistence, web clients | Multiple sites and fleet-wide administration | Container integration, tenant isolation, restart and load tests |
| Hybrid | Site Gateway plus central self-hosted service | Local continuity with central oversight | Partition, replay, deduplication and reconciliation tests |

A site Gateway is not a mandatory dedicated physical appliance. It can run as a process/container on a supported host, or on a phone acting as a BLE-to-IP bridge when the chosen OS permissions and background execution model permit it. The software simulator must expose the same adapter contract so that no physical gateway is needed in CI.

## 3. Device and sensor data acquisition

### 3.1 Acquisition path

For a directly connected sensor, the normal path is:

1. A versioned profile declares the device identity, sensor role, bus/interface, address or chip-select, required capabilities, firmware/BSP constraints, electrical facts, resource needs and driver identity.
2. The profile resolver checks that the declaration is structurally valid and that the exact driver/catalog entry satisfies the requested role, interface, firmware, toolchain and conformance level.
3. A driver adapter performs bounded register/FIFO operations through a typed HAL bus port.
4. The driver returns raw samples and explicit metadata. It does not invent a calibrated engineering value or silently substitute a default configuration.
5. The acquisition scheduler assigns a monotonic sequence and sample time, applies bounds and records transport/driver faults.
6. The deterministic core performs signal-quality assessment and candidate processing.
7. Local events/alerts and outbound telemetry are produced through separate interfaces.

For a sensor that communicates over BLE, the adapter receives a versioned GATT service/characteristic stream and converts it into the same HAL/domain sample contract. A sensor or device that cannot be represented by a supported contract is rejected with a compatibility report; the user is not asked to write software after connecting it.

### 3.2 Interface mapping

| Interface | Typical role | Software boundary | Simulation method |
|---|---|---|---|
| I2C | PPG AFE, IMU, environmental sensor, fuel gauge | Bus read/write, address, timeout, bus recovery | Mock register bus and scripted device model |
| SPI | High-rate ADC, sensor FIFO, external flash | Chip-select, mode, bounded burst and transfer error | Mock SPI FIFO/register model |
| UART | GNSS receiver, modem, external coprocessor | Framed byte stream, parser, timeout and resynchronization | Recorded synthetic NMEA-like sentences or protocol fixtures |
| ADC | Analog temperature, pressure, auxiliary sensor | Raw code, reference/range metadata, conversion identity | Deterministic raw-code source |
| GPIO/interrupt | Data-ready, button, tamper, local output | Edge/event abstraction with debounce and bounded queue | Virtual interrupt and clock |
| BLE/GATT | External sensor or helmet-to-Gateway link | Service/characteristic contract, notify/indicate, write command, pairing/security policy | In-process GATT peer and packet/fault simulator |
| IP | Gateway/server uplink | Authenticated TLS transport, message framing and durable ACK | Loopback broker/API test double |

I2C and SPI are transport interfaces, not proof that any arbitrary sensor is electrically compatible. Voltage, logic levels, pull-ups, timing, power sequence, address conflicts, DMA, clocking and reset behavior remain profile-specific facts. Unknown electrical facts must remain indeterminate.

### 3.3 Sensor families and signal meaning

The profile and catalog model must cover all useful sensor classes without promising universal plug-and-play support:

- Optical/PPG: red/infrared or other explicitly documented optical channels, raw FIFO data, contact/ambient/motion quality and calibration identity.
- Inertial: accelerometer, gyroscope and optionally magnetometer axes, ranges, sample timestamps, saturation and self-test status.
- Environmental: temperature, humidity, pressure, ambient light, proximity, gas/air quality and thermal arrays where a valid part/driver exists.
- Position: GNSS, UWB ranging/anchors, BLE beacon and Wi-Fi positioning adapters. A position fix carries its source and uncertainty; indoor zone/floor may be more meaningful than latitude/longitude.
- Power/device: voltage/current/charge/fuel gauge, brownout/reset cause, battery state and device health.
- Specialty: ADC, storage, tamper, acoustic or other devices only when a reviewed profile/driver contract exists.

Each sample preserves raw source identity, unit, range, conversion/calibration identity, sample time, quality and error state. A value without an applicable unit or calibration context is not silently normalized.

### 3.4 PPG, heart rate and SpO2

The software pipeline is deliberately layered:

`raw optical samples → contact/ambient checks → clipping and saturation checks → motion-artifact assessment → signal-quality score/state → estimator candidate → validity/uncertainty → telemetry/event`

- Heart rate is a candidate estimate derived from suitable PPG windows. Motion, poor contact, clipping, low perfusion-like signal quality, missing samples and inconsistent peaks can make the estimate invalid.
- SpO2 requires a suitable red/infrared optical configuration and algorithm assumptions tied to the sensor and measurement geometry. An arbitrary single-channel PPG stream cannot be treated as SpO2.
- A quality failure returns INVALID/UNAVAILABLE with a reason; it does not hold a stale number in a live tile.
- Every estimate carries algorithm/version, input window, quality, validity, uncertainty where supported, calibration/configuration identity and evidence class.
- Synthetic waveform tests prove implementation behavior only. Clinical/physiological validity requires separate authorized datasets and reference comparisons under M5 gates.

### 3.5 IMU, motion and fall candidates

The IMU path retains axis/range/orientation metadata, sampling gaps, saturation, bias/calibration identity and source timestamps. Motion classification, impact candidates, posture and stillness are algorithm outputs with confidence and validity, not a confirmed medical event. Candidate detection must preserve raw-window references and the reason for each state transition. A fall candidate must never be silently promoted to a confirmed emergency solely because a simulated threshold was crossed.

### 3.6 Position and location quality

Position is an independent data domain, not an inferred property of a health sensor.

- Outdoor GNSS adapter: latitude, longitude, coordinate reference, fix time, fix type, accuracy/uncertainty, satellite/quality metadata when available, source and validity.
- Indoor UWB adapter: anchor-set identity, ranging quality, computed position/zone, floor and uncertainty. Anchor geometry and site calibration are configuration/evidence, not assumptions.
- BLE/Wi-Fi positioning: approximate zone/proximity or provider estimate with source, timestamp and uncertainty; never display as precise GNSS.
- Manual/last-known position: clearly marked with source and age; never shown as live.
- Simulated position: separate SIMULATED badge/state and deterministic virtual site map. It must not be sent to a real dispatch channel.

The client displays a marker only with the age and uncertainty context needed to interpret it. A stale coordinate remains visible only as **last known**, with an explicit stale label and timestamp.

## 4. Device-side processing and alert independence

### 4.1 Processing responsibilities on the helmet

The device runtime owns operations that must continue without any network:

- sensor scheduling and driver health;
- timestamping, sequence assignment and bounded acquisition queues;
- basic filtering, clipping checks and signal-quality gating;
- candidate estimators and local fusion where the target profile can afford them;
- configured local event policy and local buzzer/LED/vibration outputs;
- storage of a bounded, privacy-conscious event/sample buffer;
- watchdog, reset-cause and brownout state handling;
- secure identity and command validation.

The device does not need to run a database server, web application, map service, multi-tenant identity provider or long-term analytics engine. Those are Gateway/server responsibilities.

### 4.2 Processing responsibilities on the Gateway

The Gateway owns:

- authenticated device/session admission and profile compatibility checks;
- frame validation, tenant/device scope checks and source classification;
- sequence, duplicate, timestamp and replay validation;
- durable local acceptance before acknowledgement;
- store-and-forward queue, retry schedule, backpressure and quarantine;
- site-local state and operator visibility during WAN outage;
- local notification adapter dispatch where configured;
- bounded fan-in from multiple devices and safe reconnect/reconciliation.

The Gateway may compute derived operational state, but it must not replace the device's network-independent local warning. A Gateway outage must not suppress local device alerts.

### 4.3 Processing responsibilities on the central server

The central server target owns:

- fleet/site/workspace identity and authorization;
- long-term operational history and retention;
- cross-site incident and alert correlation;
- notification policy, routing, escalation and delivery receipts;
- dashboards and responder work queues;
- device/profile/catalog distribution and audit;
- aggregate analytics and reporting;
- integration APIs and export controls.

The server is not in the critical loop for the immediate wearer alert. A single modular service with clear internal boundaries is the preferred initial implementation; microservices are not a prerequisite and should be introduced only when measured scale or independent lifecycle needs justify them.

## 5. Telemetry and event contract

### 5.1 Canonical envelope

All transports adapt to one versioned application envelope. The wire encoding may differ by constrained link (CBOR) or browser/API (JSON), but the semantic fields remain consistent.

| Field | Required meaning |
|---|---|
| schema_version | Explicit envelope version; unknown major versions fail closed |
| event_id | Stable globally unique idempotency identity |
| tenant_id | Opaque tenant/workspace scope; never a human email |
| device_id | Pseudonymous device identity |
| profile_id / profile_revision / profile_digest | Exact immutable profile used to interpret the sample |
| boot_id | Device boot/session identity to disambiguate sequence reset |
| sequence | Monotonic per boot stream sequence; gaps are measurable |
| event_type | Typed telemetry, sample batch, device status, location, fault, alert, ACK or command result |
| captured_at | UTC wall-clock capture time, if known |
| monotonic_ticks | Monotonic device time for ordering/latency analysis |
| received_at | Gateway/server receive time; assigned by receiver, not trusted from sender |
| source_class | Semantic classes are SYNTHETIC, NON_HUMAN_BENCH, HUMAN or UNKNOWN (lowercase snake_case on the JSON wire); unknown is never treated as synthetic |
| payload | Typed event payload with explicit units and bounds |
| quality / validity | VALID, DEGRADED, INVALID, UNAVAILABLE or UNKNOWN plus reason codes |
| calibration_id / algorithm_id | Exact calibration/configuration/algorithm identity where relevant |
| location_ref | Optional separately versioned location object; no coordinate guessing |
| integrity | Frame integrity/authentication metadata appropriate to the transport |

A sample batch may carry a bounded array of channel values with a common clock context. High-rate raw PPG/IMU should not be serialized as one HTTP event per sample. Use bounded windows/chunks, explicit sample period or per-sample timestamps, and a profile-defined maximum batch size.

### 5.2 Event classes

- `sensor.sample_batch`: raw or preprocessed bounded sample windows.
- `measurement.candidate`: HR/SpO2 or other estimator output with quality/validity.
- `device.status`: battery/power, firmware, profile, connectivity and diagnostic state.
- `location.fix`: position and uncertainty.
- `sensor.fault` / `device.fault`: explicit faults and recovery.
- `risk.candidate`: algorithmic candidate with supporting evidence references.
- `alert.opened`, `alert.updated`, `alert.acknowledged`, `alert.assigned`, `alert.escalated`, `alert.resolved`: incident lifecycle.
- `command.requested` / `command.result`: authenticated, scoped and expiring remote command lifecycle.
- `audit.record`: security/administrative action metadata without credentials or raw health payload.

### 5.3 Ordering, idempotency and recovery

1. Each event has immutable `event_id` and per-stream `sequence`.
2. Receiver validates device, tenant, profile, schema, source class, bounds and integrity before acceptance.
3. Same event ID and same canonical content returns the prior durable result; same ID with different content is a conflict.
4. A lower or repeated sequence with a new ID is rejected or quarantined according to the stream policy; gaps are recorded, not silently filled.
5. A durable ACK is emitted only after the local transaction commits.
6. Delivery retries preserve the same event ID. A successful transport handshake alone is not a durable application ACK.
7. Replay is ordered, bounded, cursor-based and read-only. Retention/tombstones must cover the supported backup/restore and replay window.
8. Queue capacity and priority reservation are explicit. A full queue returns backpressure and never silently discards a higher-priority fault or alert.

### 5.4 Schema evolution

Use `proto/protocol.cddl` as the canonical constrained-wire contract. Keep JSON/API schema and CBOR mapping generated or checked against the same semantic model. Additive optional fields may be introduced only with compatibility tests. Breaking semantics require a new major schema and a documented migration/compatibility policy. Golden vectors, round-trip tests, malformed-frame tests, fuzzing and maximum-size tests are mandatory for wire changes. Do not fork a second source of truth in Dashboard JavaScript or Python.

## 6. Transport architecture

| Link | Preferred mechanism | Responsibility | Important constraints |
|---|---|---|---|
| Sensor-to-MCU | I2C/SPI/UART/ADC/GPIO as declared by profile | Driver acquisition | Exact part datasheet and board electrical design control; software simulator covers logic |
| External sensor-to-device | BLE GATT or a profile-declared wired adapter | Sensor data/control | Explicit services/characteristics, security, MTU/fragmentation, reconnect and version behavior |
| Helmet-to-phone/site Gateway | BLE GATT where appropriate; IP where device supports it | Local telemetry and commands | Gateway can be phone software or site process; no phone-specific code in core |
| Gateway-to-server | MQTT 5.0 over TLS for telemetry fan-out, or HTTPS batch ingest where simpler | Store-and-forward uplink | QoS 1 plus event idempotency is the default target; no exactly-once claim |
| Client-to-server | HTTPS JSON APIs | Authentication, inventory, configuration, incident operations | RBAC, purpose scope, CSRF/origin policy for browser sessions, request limits |
| Server-to-browser | WebSocket or Server-Sent Events | Live event updates | Reconnect cursor, auth expiry, bounded subscriptions, backpressure and stale-state UI |
| Notification adapters | Provider-neutral adapter interface | Push/email/SMS/voice/local output | Simulated adapter is the CI default; real credentials are optional deployment configuration |

### 6.1 BLE/GATT

The preferred BLE topology for a wearable that advertises its service is helmet/device as GATT server/peripheral and phone/site Gateway as GATT client/central. The service exposes version/capability discovery, telemetry notifications, bounded control writes, diagnostic/status characteristics and explicit error responses. Exact UUIDs, security level, pairing/bonding and command permissions belong in an ADR and versioned profile; do not invent production UUIDs in this architecture document.

The transport adapter handles fragmentation, MTU variation, notification loss, reconnect, duplicate delivery, clock drift and bounded buffering. The application envelope remains transport-independent.

### 6.2 MQTT and HTTPS

MQTT 5.0 is a suitable publish/subscribe transport for constrained device/Gateway and Gateway/server fan-out. Use distinct topic namespaces by tenant/site/device and typed event class; authorization must bind the authenticated identity to allowed topics, not trust topic strings from a client. QoS 1 is the default delivery target where retry is needed; duplicate delivery is expected and handled by event identity. Commands use expiry, correlation IDs, authorization, replay protection and explicit result events.

HTTPS remains appropriate for onboarding, identity, device/profile inventory, configuration, history queries, administrative operations and batch telemetry ingestion. Avoid sending unbounded high-rate samples as one request per sample.

### 6.3 Live Dashboard delivery

The Dashboard must not poll at a rate that multiplies load by the number of open browsers. A server-side event stream publishes compact state deltas; the client reconnects with a cursor and obtains a bounded snapshot before applying deltas. WebSocket is appropriate when bidirectional interaction is required; SSE is simpler for server-to-client updates with ordinary HTTPS commands. Both must be tested with reconnect, auth expiry, duplicate, out-of-order and stale scenarios.

## 7. Gateway, server and persistence

### 7.1 Gateway acceptance pipeline

`transport receive → authenticate → tenant/device scope → parse and bound → schema/profile validation → integrity/sequence/idempotency → durable transaction → ACK → event fan-out`

Invalid input is rejected with a typed error and safe audit metadata. It must not be written into operational tables or reflected in user-visible error messages with secrets. Store raw/high-rate data only under an explicit retention and access policy; operational status can be stored separately from sensitive waveform data.

### 7.2 Persistence model

Logical data domains:

- device registry, tenant/site/workspace, profile revisions and device-profile bindings;
- event inbox, sequence cursors, idempotency keys and replay checkpoints;
- time-series/measurement projections and quality/freshness state;
- incident/alert lifecycle, assignments, acknowledgements and escalation history;
- notification outbox, provider delivery attempts and receipts;
- user identities, sessions, role/purpose scopes and audit trail;
- synthetic fixture catalog, simulation runs and reproducibility manifests;
- configuration, migrations, backup metadata and deletion tombstones.

SQLite WAL is appropriate for the existing local Gateway and small single-node product. A server deployment may begin with a relational database that supports transactional constraints and indexed time-series queries. A specialized time-series database, broker cluster or object store is a scale-driven adapter choice, not a software-completion prerequisite. Raw waveform storage may use bounded object storage later; metadata and event history must remain queryable without downloading waveforms.

### 7.3 Retention and deletion

Retention is a deployment policy, not a hard-coded universal number. Every data class declares purpose, owner, sensitivity, maximum configured retention, deletion behavior, backup implications and audit evidence. Deletion must cover primary rows, indexes, projections, queued notifications, caches and export paths; tombstones prevent restored backups from resurrecting deleted identities/events during the supported recovery window. Physical erasure of storage media is a separate claim from logical deletion.

## 8. Live Dashboard and user experiences

### 8.1 Wearer experience

The wearer needs immediate, unambiguous local feedback:
- device ready/not ready and sensor contact/quality;
- normal operation versus warning versus fault;
- a short actionable instruction when configured (for example, check sensor contact or move to a safe location);
- confirmation that an alert was raised when the product has that capability;
- no medical diagnosis or false reassurance from missing measurements.

The wearer must not need a phone or Internet for local warnings. The device UI must avoid alarm fatigue and use distinct audible/visual/haptic patterns only when the hardware profile declares those outputs.

### 8.2 Operator Dashboard

The default landing view is a fleet/site overview, not a wall of unexplained charts. It should answer:
1. Which workers/devices need attention now?
2. Which alert is unacknowledged or escalated?
3. Is the displayed information current, stale, unavailable or simulated?
4. Where was the device last located, with what source and uncertainty?
5. What action is expected from this operator?

Device detail views expose signal quality, last sample time, last Gateway receipt, sequence gaps, battery/device state, profile/firmware, connectivity and diagnostics. Historical charts distinguish measured samples from derived candidate estimates and mark gaps/fault intervals. A chart must not interpolate across missing or invalid windows in a way that suggests a continuous measurement.

### 8.3 Responder phone experience

The first software-complete responder client should be a responsive web application/PWA served by the same self-hosted product. This avoids making native iOS/Android packaging or app-store accounts a prerequisite while still providing a usable phone workflow. A native shell may later reuse the same API and UX contracts.

Responder workflow:

1. Receive an assigned incident in an authenticated work queue.
2. Open incident details: pseudonymous worker/device identity, event reason, severity, last valid location, source/accuracy, floor/zone, last update and data freshness.
3. Acknowledge receipt. The system records actor, time, incident version and acknowledgement outcome.
4. Accept or decline assignment with a reason; dispatch policy assigns another available responder or escalates if unassigned.
5. View a map/floor plan and open the device's last valid coordinate/zone in a configured map adapter. The UI clearly states if external navigation is unavailable.
6. See only the operational health context needed for the response, including signal quality and candidate status; never infer a diagnosis.
7. Update status: en route, on scene, handoff, resolved, false alarm or unable to locate, with structured reason and audit trail.
8. If connectivity is lost, preserve a locally cached incident snapshot with an offline banner. Queue safe acknowledgements/status updates with idempotency and show PENDING SYNC until server confirmation.
9. On reconnect, reconcile by incident version; conflicting updates are surfaced for operator resolution, not silently overwritten.

### 8.4 Safety manager and administrator

Safety managers configure site response policies, on-call groups, escalation rules, device assignment and operational reports. Administrators manage tenants, identities, roles, profiles, retention and deployment health. These roles must not share a generic administrator token or gain broader access than their purpose requires. Administrative configuration changes are versioned and audited.

### 8.5 Accessibility and localization

All primary journeys support keyboard-only operation, screen readers, focus management, reduced motion, scalable text, non-color status cues, high contrast and responsive layouts. Persian RTL and English LTR are first-class layouts; numbers, dates, units and directionality must be formatted by locale without changing the underlying values or event semantics. Critical alert state must never rely on color alone.

## 9. Alert and incident lifecycle

### 9.1 Separate local warning from remote incident coordination

Local device warning and remote incident dispatch are separate state machines.

- Local warning: sensor/core detects a configured candidate or fault → local policy evaluates quality and configuration → buzzer/LED/vibration output → local acknowledgement/reset policy. This path remains available offline.
- Remote incident: Gateway/server receives an eligible event → alert policy creates/updates an incident → notification outbox dispatches to authorized roles → acknowledgement/assignment → escalation/resolution.

A server notification failure must not clear a local warning. A local warning does not prove that a remote responder has been notified.

### 9.2 Alert severity

Use configurable semantic levels, not universal medical thresholds:

| Level | Meaning | Typical routing |
|---|---|---|
| P0 | Immediate configured safety response required | Local wearer output; operator and designated responder/on-call group; safety manager escalation |
| P1 | Abnormal/candidate condition needing prompt human review | Wearer/operator; safety manager according to site policy |
| P2 | Device, sensor, connectivity, battery or data-quality fault | Wearer/operator/device support; escalate only if operational policy requires |
| INFO | Status, recovery, maintenance or acknowledgement | Relevant operator/admin history |

Thresholds and conditions are profile/site configuration with version, provenance, approver context and tests. No numeric HR, SpO2, fall or temperature thresholds are defined here. Unvalidated values must not be enabled as medical rules.

### 9.3 Incident state machine

```mermaid
stateDiagram-v2
  [*] --> DETECTED
  DETECTED --> OPEN: policy accepts candidate
  DETECTED --> SUPPRESSED: duplicate / quality gate / policy
  OPEN --> ACKNOWLEDGED: authorized human ACK
  OPEN --> ESCALATED: ACK deadline expires
  ESCALATED --> ACKNOWLEDGED: responder ACK
  ACKNOWLEDGED --> ASSIGNED: responder accepts
  ASSIGNED --> EN_ROUTE
  EN_ROUTE --> ON_SCENE
  ON_SCENE --> HANDOFF
  ON_SCENE --> RESOLVED
  HANDOFF --> RESOLVED
  OPEN --> RESOLVED: authorized operator resolution
  SUPPRESSED --> [*]
  RESOLVED --> [*]
```

The implementation must define legal transitions, actor authorization, optimistic concurrency/version checks, idempotency, timestamps, reason codes and immutable history. Reopening an incident creates a new version or linked incident; it does not erase the old audit trail.

### 9.4 Notification pipeline

`policy decision → durable outbox record → adapter attempt → provider/test-double result → receipt state → retry/backoff or escalation`

The outbox is written transactionally with the incident transition. Each attempt has a unique attempt ID and provider-neutral status. Retry only transient failures, with bounded exponential backoff and jitter; permanent rejection is visible and not retried indefinitely. A notification is not considered delivered merely because an API request returned success: record the strongest available receipt semantics and distinguish ACCEPTED, SENT, DELIVERED, FAILED, UNKNOWN and ACKNOWLEDGED.

Adapters:
- in-app Dashboard and responder event stream;
- browser notification/push adapter;
- email;
- SMS;
- voice/call;
- site-local Gateway alarm and device-local output.

CI uses deterministic in-memory/local fake adapters for all channels. Live provider integration is optional configuration and cannot block software completion. Real-world dispatch and provider delivery are external acceptance, not simulation claims.

## 10. Identity, security and privacy

### 10.1 Trust boundaries

- Device identity authenticates the device, not the wearer.
- Tenant/site/device/profile scopes are enforced server-side for every request and subscription.
- A device may publish only its own allowed telemetry and may not choose another tenant or device ID in an untrusted payload.
- Operator, safety manager, responder, installer and administrator are distinct roles with purpose scopes and minimum privileges.
- Commands are signed/authenticated, scoped, versioned, expiring and replay-protected. Configuration updates are immutable revisions with audit.
- Browser sessions use secure transport, same-origin protections, CSRF defense for mutations, short-lived credentials and revocation. No bearer token in URL, localStorage or logs.
- Device/Gateway/server links use TLS 1.3 where IP transport is used. Mutual authentication is preferred for managed device identities where supported.
- Keys are provisioned/rotated/revoked through a documented lifecycle; no private key or production credential is committed to the repository.

### 10.2 Data classification

| Class | Examples | Default treatment |
|---|---|---|
| Public software metadata | version, supported profile catalog | Public only when intentionally released |
| Operational metadata | device status, connectivity, fault code | Tenant-scoped; finite retention |
| Sensitive telemetry | location, physiological samples/estimates, incident details | Minimized, purpose-scoped, encrypted, finite retention |
| Credentials/secrets | tokens, keys, passwords | Never logged or committed; hashed/encrypted as appropriate |
| Synthetic fixtures | generated waveforms and virtual locations | Mark SYNTHETIC end-to-end; never merge with human-data analytics |

Do not collect human data for tests or demos. M5 ethics, consent, data-rights and preregistration requirements remain mandatory before any applicable human-data study. A synthetic marker is not a legal determination if the source cannot be proven.

## 11. Simulation-first development and test architecture

### 11.1 The simulator must exercise the real path

A simulator is not a separate demo implementation. It injects deterministic data at the same sensor/HAL or transport boundary used by real adapters, then executes the same core, Gateway validation, persistence, event fan-out, Dashboard and responder workflows.

Simulation components:
- virtual sensor drivers for every declared sensor role and family;
- waveform generators with reproducible seeds and explicit scenario manifests;
- virtual GNSS/UWB/BLE location providers and indoor floor plans;
- virtual clock, monotonic ticks and controllable time jumps;
- multi-device and multi-tenant site topology;
- BLE/IP transport peers and an MQTT broker test double;
- deterministic notification adapters;
- fault injection for sensor missing/stuck/saturated, bus timeout, invalid calibration, packet loss, duplicate, reorder, corruption, delay, clock drift, Gateway outage, server outage, storage full, process crash, restart, power/brownout state and reconnect;
- scenario replay, event trace export and SHA-256 manifest.

### 11.2 Test layers

| Layer | Tests | What it proves |
|---|---|---|
| Unit/property | drivers, codecs, estimators, state machines, validators | Deterministic software behavior for specified inputs |
| Contract/golden | HAL, CDDL, JSON/CBOR, GATT adapter, API | Interface compatibility and malformed-input rejection |
| Host conformance | all driver families with mock buses/register models | Driver behavior against the documented register contract |
| Renode/emulation | firmware runtime, virtual peripherals, clock and fault scenarios | Firmware/software integration in the emulator |
| Gateway integration | durable ingest, replay, idempotency, outbox, tenant scopes | Local service behavior under software-controlled conditions |
| Browser E2E | Dashboard and responder journeys, live updates, accessibility, RTL | User workflows and state visibility |
| Container acceptance | pull/run, offline demo, non-root, persistence, backup/restore | Packaged software behavior on a clean host |
| Physical HIL | real board, sensor, RF/optical, battery, mechanical assembly | Only the exact physical property measured; never replaced by simulation |
| Scientific/clinical | authorized reference datasets, protocols and approvals | Only claims covered by that evidence and approval |

### 11.3 Required scenario matrix

At minimum, every end-to-end release candidate runs:
- healthy synthetic PPG/IMU/environmental/device/location streams;
- absent sensor, bus timeout, corrupted frame, unsupported driver and profile mismatch;
- low signal quality, motion artifact, invalid estimator and stale value;
- location unavailable, stale GNSS, indoor zone only and simulated coordinate;
- packet loss, duplicates, out-of-order sequence, clock skew and reconnect;
- Gateway offline with local alert active and queued records;
- server offline with local Gateway operating;
- full queue/backpressure, disk full, process crash, restore and replay;
- unacknowledged alert, responder assignment, decline, escalation and resolution;
- notification provider failure, delayed receipt, duplicate receipt and no network;
- tenant-crossing access attempt, expired session, revoked credential and unauthorized command;
- synthetic data displayed on every client with an unmistakable SIMULATED state.

## 12. Resource sizing and capacity model

Do not publish fixed server requirements without a measured workload. Calculate capacity from configured devices, channels, sample rates, encoded sizes, retention and concurrent clients.

Let:
- (N) = concurrent devices;
- (r_i) = messages or sample windows per second per device for stream (i);
- (b_i) = encoded bytes per message/window including envelope;
- (k) = replication/overhead factor measured for the chosen storage/transport;
- (T) = retention seconds;
- (C) = concurrently connected clients;
- (u) = update events delivered per second per client.

Then estimate:
- ingress bytes/sec: (N 	imes sum_i(r_i b_i));
- daily ingress bytes: ingress bytes/sec (	imes 86{,}400);
- retained bytes: daily ingress bytes (	imes (T/86{,}400) 	imes k);
- fan-out deliveries/sec: (C 	imes u), before batching/coalescing;
- outbox capacity: peak event rate (	imes) maximum tolerated upstream outage (	imes) average encoded event bytes, plus explicit reserved priority capacity.

Measure CPU, RSS, queue depth, disk write latency, event-to-UI delay, reconnect storm behavior and recovery time with reproducible synthetic load. Keep measured, estimated, simulated and UNSET values distinct. Per-device CPU/RAM/flash/stack/queue/energy budgets belong in immutable hardware profiles and must not be inferred from a generic server estimate.

## 13. Failure and degradation semantics

| Failure | Device behavior | Gateway/server behavior | User-visible behavior |
|---|---|---|---|
| Sensor absent/driver mismatch | Mark unavailable; preserve local warning capability where possible | Record fault metadata | Sensor tile says UNAVAILABLE/FAULT; no zero value |
| Low-quality PPG | Suppress invalid estimate | Preserve quality/fault reason | INVALID/LOW QUALITY; last valid value marked stale |
| GNSS unavailable | Keep source state explicit | Keep last valid fix with timestamp | Location unavailable or last known; no fake coordinates |
| BLE/IP disconnect | Local processing and alert continue; bounded buffer | Reconnect and replay with sequence | Connectivity degraded; last receipt time shown |
| Gateway down | Local device continues | Device buffers within declared bound | Site dashboard shows Gateway unavailable |
| WAN/server down | Local alerts unaffected | Gateway persists and retries | Site-local status remains available; central state stale |
| Queue/storage full | Never silently overwrite critical events | Return backpressure; reserve priority capacity | Explicit delivery/storage fault and operator action |
| Notification provider down | Local output unaffected | Retry transient errors; escalate via configured alternate path | Delivery FAILED/UNKNOWN, not SENT |
| Clock drift | Use monotonic sequence/order | Store receive time separately; estimate drift | Show capture time uncertainty and receive age |
| Server/client reconnect | Continue durable operation | Snapshot + cursor replay | No silent gaps; reconnecting indicator |
| Invalid/unauthorized command | Reject; record safe reason | Audit and rate-limit | Clear permission/error state, no secret leakage |

## 14. Stakeholder journeys and usability rules

| Stakeholder | Primary task | Required experience |
|---|---|---|
| Wearer | Understand device status and act on local warning | Simple, immediate, offline-capable, no diagnosis |
| Operator | Monitor a site and triage events | Fleet overview, freshness, location confidence, fault explanation, acknowledgement |
| Safety manager | Coordinate response and review incidents | Assignment, escalation, team status, audit and reports |
| Responder | Locate and assist the worker | Phone-first incident flow, last valid position, accuracy/floor, acknowledgement and offline snapshot |
| Administrator | Configure fleet, users, policy and retention | Scoped access, safe defaults, previews, immutable revisions and audit |
| Installer/integrator | Connect supported device/profile | Compatibility explanation, no code-writing after connection, diagnostics and precise missing evidence |
| Developer/tester | Reproduce and verify behavior | Deterministic fixtures, virtual clock, traces, fault injection and reproducible manifests |

Universal UX rules:
- never hide a fault behind a green/normal state;
- never use a stale value as a current value;
- always show source, timestamp and uncertainty for location/derived estimates;
- never ask an operator to interpret raw protocol bytes to resolve a common issue;
- every alert has one clear next action and an accountable owner;
- acknowledgement means “seen/accepted”, not “resolved”;
- offline updates are visibly pending until durable server confirmation;
- destructive actions require preview, scope confirmation and audit;
- synthetic mode is obvious on every screen and in every exported artifact.

## 15. Software-only completion versus external acceptance

| Capability | Software completion path | Separate external evidence |
|---|---|---|
| Sensor driver | Datasheet-backed implementation, mock registers, host conformance, fuzzing | Exact physical sensor/bus electrical and HIL test |
| MCU/BSP | Compile target, no_std build, emulator integration | Real board boot and peripheral behavior |
| BLE/GNSS/UWB | Protocol adapter, virtual peer/provider, loss/reconnect tests | RF range, antenna, indoor geometry and location accuracy |
| HR/SpO2 | Deterministic signal pipeline, quality gates, synthetic/public authorized dataset tests | Reference-device/clinical validation and approvals |
| Local warning | State-machine and virtual-output tests | Acoustic/visual/haptic output and human-factors acceptance |
| Gateway/server | Container, API, database, fault and load tests | Customer site/network operational acceptance |
| Dashboard/responder | Browser/PWA E2E, offline queue, accessibility and localization tests | Real provider/app-store and field usability where chosen |
| Notifications | Provider-neutral outbox and deterministic fake adapters | Live provider credentials, carrier delivery and real dispatch |
| Security/privacy | Threat tests, authorization, audit, retention and restore tests | Applicable legal, regulatory and organizational approvals |

No physical or third-party prerequisite may be used to defer an independently testable software task. Conversely, software completion must not be presented as physical, clinical, safety, legal or production acceptance.

## 16. Current implementation snapshot and gaps

This section records the reviewed repository baseline at the commit named in the document header. It must be refreshed when material implementation changes are merged; it is not a second live status ledger.

### 16.1 Implemented foundations

- Rust-first workspace with deterministic core and typed HAL boundaries.
- Sensor acquisition/driver abstractions, profile schema/resolution and driver conformance infrastructure.
- Firmware/emulation scaffolding and deterministic simulator/trace tooling.
- Sensor ecosystem and platform roadmap in #794, ADR 0030 and `docs/hardware/sensor-ecosystem-roadmap.md`.
- Device integration, PPG quality/preprocessing, candidate heart-rate estimation, constrained dual-channel SpO2 estimation, IMU motion/fall-candidate processing, multimodal fusion, local alert policy, resource budgets and Dashboard accessibility are implemented as software foundations under completed Epic #611 (including Issues #622–#628 and PRs #702, #714–#718). These are implementation-verification results, not physiological/clinical validation or physical sensor acceptance.
- Local-first Python WSGI Gateway with SQLite WAL, device/profile inventory, identity scopes, diagnostics, replay and optional durable delivery outbox.
- Local same-origin Dashboard with telemetry/status views, diagnostics, profile builder, inventory, trace import, accessibility and localization.
- Containerized local product and operations/backup/restore documentation in progress under #769.

### 16.2 Explicit limitations at the reviewed baseline

- The Gateway README states that only allow-listed synthetic operational metadata is accepted. Raw PPG/IMU values, free-form payloads and direct identifiers are rejected. This is not yet a full physiological telemetry ingestion pipeline.
- The Dashboard/Gateway are local loopback services by default. Remote Gateway access requires an explicit TLS deployment profile; a complete central multi-site server and live browser event stream are not established by the current local service.
- The responder phone workflow, incident assignment/coordination UI and end-to-end alert escalation/notification adapters are target capabilities, not a currently proven field dispatch service.
- Live GNSS/UWB/site positioning and actual location accuracy are not established by a virtual position provider.
- A profile declaration or host test is not physical support. Physical acceptance remains governed by #80, #195, #196 and #81.
- M5 scientific/ethics/data-rights gates #82–#88 remain separate. No human-data or clinical claim is inferred from synthetic tests.
- Open #794 owns sensor/platform expansion; open #769 owns the pull-and-run hardware-independent product. The architecture documentation task is #800. Closed #611 remains closed as software-complete.

### 16.3 Backlog disposition rule

The architecture review must map each missing deliverable to an existing open Issue before creating a new one. Use the Issue Creation Decision skill. A new Issue is justified only for an independently actionable, agent-executable software gap with unique paths, testable acceptance and no existing owner. Physical and scientific gates remain visible but must not block unrelated software work.

## 17. Normative references and source selection

The following sources inform protocol and simulation choices. They do not establish conformance or physical qualification.

| Area | Source | Use in this architecture |
|---|---|---|
| Bluetooth LE | Bluetooth Core Specification v7.0 (2026-11-02), especially Generic Attribute Profile (GATT): https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core_v7.0/out/en/index-en.html | BLE roles, GATT service discovery, read/write, notify/indicate and interoperability |
| MQTT | OASIS MQTT Version 5.0 Standard (2019-03-07): https://docs.oasis-open.org/mqtt/mqtt/v5.0/os/mqtt-v5.0-os.html | Publish/subscribe telemetry, QoS, session and message properties |
| TLS | RFC 9846, The Transport Layer Security (TLS) Protocol Version 1.3 (2026-07): https://www.rfc-editor.org/rfc/rfc9846.html | Protected IP links; supersedes RFC 8446 |
| WebSocket | RFC 6455, The WebSocket Protocol: https://www.rfc-editor.org/rfc/rfc6455.html | Full-duplex browser/server event transport |
| CBOR | RFC 8949, Concise Binary Object Representation: https://www.rfc-editor.org/rfc/rfc8949.html | Compact extensible binary payloads for constrained links |
| CDDL | RFC 8610, Concise Data Definition Language: https://www.rfc-editor.org/rfc/rfc8610.html | Formal description of CBOR/JSON message structures |
| Sensor framework | Zephyr sensor subsystem: https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/index.html | Role/channel/attribute/trigger concepts and upstream driver ecosystem |
| Device configuration | Zephyr sensor DeviceTree: https://docs.zephyrproject.org/latest/hardware/peripherals/sensor/device_tree.html | Binding a concrete device to bus and device-specific configuration |
| Virtual sensor environment | Renode sensors and virtual environment: https://renode.readthedocs.io/en/latest/basic/sensors.html | Deterministic virtual environmental sensor inputs |

### 17.1 Standards use policy

**External standards/documentation access date:** 2026-12-18. Recheck the authoritative source before implementing a protocol adapter or claiming conformance; protocol versions can be superseded.

- Pin the exact revision and access date in the implementation ADR or source manifest when a behavior depends on a specific clause.
- Prefer the current authoritative edition over a stale tutorial or vendor blog.
- A protocol standard describes interoperability; it does not select electrical design, sensor calibration, medical thresholds, data retention, or product safety.
- I2C/SPI/UART/ADC electrical and timing details must be taken from the exact selected component and MCU/BSP datasheets and recorded in the profile/driver evidence. Do not invent a universal electrical profile.
- GNSS sentence formats and receiver behavior must be tied to the chosen receiver's documented interface; do not assume all modules expose identical messages.
- Licensing and redistribution conditions for each driver and datasheet-derived artifact must be reviewed before packaging.

## 18. Change control and acceptance

Material architecture changes require a linked Issue, reviewable PR, updated ADR where a design decision changes, executable tests for changed contracts, and exact-head CI. Changes to `contracts/` or `proto/` require an ADR and golden-vector review. Changes must preserve the existing M4 physical and M5 scientific gates.

A release candidate is software-complete only when:
- all in-scope software components are implemented and packaged;
- demo/simulator uses the real software path and covers nominal, stale, invalid, unavailable, fault, recovery and multi-device scenarios;
- API, event, profile and transport contracts are versioned and tested;
- operator, wearer and responder workflows are usable and accessible;
- offline behavior, durable ingest, replay, alert lifecycle and notification outbox are verified;
- privacy, security, tenant isolation, backup/restore and retention behavior pass automated tests;
- docs, traceability, resource budgets and support maturity are accurate;
- the exact image/commit is reproducible and CI-verified.

This Definition of Done is software-only. Physical M4, M5 scientific evidence, legal/regulatory approval, real-provider delivery and customer-site acceptance remain independently represented and must never be inferred from this checklist.
