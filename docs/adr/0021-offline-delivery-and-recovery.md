# ADR 0021: Offline-first telemetry delivery and recovery

- Status: PARTIALLY IMPLEMENTED — local-first gateway slice; end-to-end upstream delivery remains NOT IMPLEMENTED
- Date: 2026-11-30
- Issue: #188
- Milestone: M3
- Decision scope: end-to-end delivery semantics across device, link, gateway, durable storage, restart, and upstream ingestion
- Explicit exclusions: wire encoding, CRC, cryptographic algorithms, device identity/key lifecycle (#68); privacy policy ownership and legal determinations (#73); emergency-delivery or real-world latency guarantees

## Context

The architecture requires local alerting to remain independent of connectivity and describes gateway persistence/replay. Connectivity can fail independently at the radio, DNS, TLS, gateway process, storage, and upstream service layers. A transport acknowledgement is not proof that an application has durably accepted an event. Retries can duplicate deliveries; clocks can regress; queues can fill; and power loss can interrupt a write or acknowledgement.

This ADR defines a bounded, observable store-and-forward contract. It does not choose protocol bytes. The implementation status and conformance boundary below distinguish the delivered local gateway slice from the still-unimplemented end-to-end upstream delivery contract.

## Evidence and source boundary

Sources were accessed on 2026-11-30:

1. OASIS, MQTT Version 5.0, §4.3.2, QoS 1: the protocol defines at-least-once delivery with a PUBLISH/PUBACK exchange; the packet-level acknowledgement does not define this project's gateway/cloud durable-commit boundary. https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html
2. AWS IoT Core MQTT documentation: QoS 1 repeats until PUBACK; persistent-session queues are bounded by service limits, and expired sessions discard queued messages. This is a concrete provider example, not a dependency or guarantee adopted by this project. https://docs.aws.amazon.com/iot/latest/developerguide/mqtt.html
3. AWS Well-Architected IoT Lens, IOTREL12-BP01: recommends durable offline storage, bounded local storage, and store-and-forward on reconnection. Its suggested FIFO overwrite strategy is not adopted as a universal policy because priority and loss visibility matter here. https://docs.aws.amazon.com/wellarchitected/latest/iot-lens/failure-management.html
4. AWS Well-Architected IoT Lens, Data protection: recommends data minimization and protection of persisted device data; this ADR defers normative retention and legal rules to #73. https://docs.aws.amazon.com/wellarchitected/latest/iot-lens/data-protection.html
5. SQLite, Write-Ahead Logging: WAL commits append commit records; with synchronous=FULL, SQLite syncs the WAL at each transaction commit. NORMAL omits that per-commit sync and can lose recent commits after power loss/hard reboot. Filesystem, OS, controller, and storage-device behavior still condition the guarantee. https://www.sqlite.org/wal.html

The AWS material is vendor architecture guidance, not a standard. The MQTT standard defines transport protocol behavior, not end-to-end application durability. SQLite documentation describes SQLite's own guarantees and does not establish gateway hardware behavior. No benchmark, physical power-loss test, or project implementation result is claimed.

## Decision

### 1. Delivery and acknowledgement contract

- Device-to-gateway and gateway-to-ingestion delivery use **at-least-once attempts** where supported by the selected transport. Duplicate delivery is expected and must be harmless.
- A sender retains an event until it receives an acknowledgement from the next layer that explicitly represents that layer's required acceptance boundary. A transport ACK alone must never be represented as cloud ingestion or durable application commit.
- The gateway acknowledges local acceptance only after the complete event and its idempotency key have committed in one durable local transaction. For the SQLite WAL implementation candidate, use WAL mode and `synchronous=FULL` for the acceptance transaction; if commit or sync reports an error, do not acknowledge. A successful SQLite sync is still not proof against a storage controller or device that violates flush semantics, so confirm actual storage and filesystem behavior in later platform-specific verification.
- Upstream ingestion acknowledges durable acceptance only after the event and deduplication record have committed atomically to the ingestion system's durable store. The exact API response and transaction are implementation decisions for the gateway/cloud slice.
- The gateway does not delete its local copy on socket write, TCP acknowledgement, MQTT PUBACK, HTTP 2xx without the defined durable-commit contract, or a timeout. It deletes/compacts only after the upstream durable-commit acknowledgement has been authenticated and correlated to the event or batch.
- If an ACK is lost after a successful commit, retry is safe: the receiver returns the prior committed outcome for the same event identity.

This is an application-level at-least-once design with idempotent effects, not exactly-once transport or an exactly-once end-to-end claim.

### 2. Identity, deduplication, and ordering

- Every event must carry a stable immutable event identity that survives retries, gateway restarts, and replay. Its wire representation and device-identity binding remain owned by #68.
- The gateway persists the identity and source metadata with the payload in the same transaction. Deduplication is keyed by the stable event identity, not by payload equality or wall-clock timestamp.
- The ingestion service must atomically insert-or-recognize the identity with the durable event record. Repeated identity plus identical content returns the original accepted outcome; repeated identity with conflicting content is a protocol/data-integrity fault, not a silent overwrite.
- Preserve per-device source order metadata where available, but do not claim global total ordering across devices. A receiver must tolerate duplicates, late arrival, and reordering.
- Record event/capture time separately from gateway receive time and durable-commit time. Wall-clock time is descriptive metadata; it is not the deduplication key or a monotonic ordering oracle.
- Clock rollback, reboot, sequence discontinuity, and unknown ordering must be surfaced as uncertainty rather than silently repaired by rewriting event time.

### 3. Bounded queue and overflow

- Buffer capacity must be bounded by both bytes and event count. The configured limits must be explicit deployment parameters derived from storage capacity and the retention policy; no numeric capacity is selected in this ADR.
- Partition capacity into priority classes. Preserve fault/alert and integrity/health events ahead of routine telemetry, while reserving enough capacity for recovery/control metadata. Exact classes and quotas require product-level sizing.
- Apply backpressure before exhaustion. If admission cannot be guaranteed, reject or explicitly mark the affected event as not durably accepted; never acknowledge and then silently discard it.
- Do not use unconditional FIFO overwrite for safety-relevant events. On exhaustion, apply an explicit class-specific policy: routine data may be expired or dropped only with a durable loss record and visible counters; higher-priority events must not be silently displaced. If no safe admission path remains, expose a persistent degraded/storage-exhausted state.
- Retention/expiry is based on explicit policy metadata and monotonic elapsed time where possible. Wall-clock rollback must not extend retention indefinitely or make stale events appear fresh.
- Queue metrics include bytes/events by class, oldest age, retry count, replay backlog, expired/dropped counts, storage errors, and time since last successful upstream commit. Metrics must not contain raw physiological payloads or personal identifiers.

### 4. Replay and reconnection

- Replay is resumable and idempotent. A crash at any point may cause an event to be sent again; this is expected.
- Use bounded batches and bounded concurrency. Keep new high-priority events from being starved by an unbounded historical backlog; use weighted scheduling with a documented fairness policy.
- Apply exponential backoff with jitter to repeated connection failures, respect server retry hints where safe, and cap retry rates to avoid synchronized reconnection storms. The exact base, cap, and jitter distribution remain deployment parameters.
- Reconnect recovery must not assume DNS/TLS success merely because the link is associated. Distinguish link, name resolution, TLS/authentication, server availability, throttling, and storage failures in diagnostics.
- A successful replay response advances only the acknowledged durable cursor/identity set. A partial batch response must identify accepted, retryable, and permanently rejected records unambiguously.
- Permanent rejection must be retained as a visible quarantine/dead-letter record with a reason and operator action; it must not be retried forever or silently deleted.

### 5. Failure and recovery semantics

| Failure | Required behavior |
|---|---|
| Link loss, DNS failure, captive portal, TLS failure | Keep locally accepted events; expose connectivity stage and backlog; retry with bounded backoff |
| Gateway process crash/restart | Recover committed rows; ignore/repair only incomplete transaction state using database guarantees; resume idempotent replay |
| Power loss during transaction | Event is either present as a committed transaction or not acknowledged; test this on target storage before claiming hardware durability |
| Storage full/read-only/I/O error | Stop acknowledging new local acceptance; preserve existing committed events; expose persistent fault and loss accounting |
| Upstream commit succeeds but ACK is lost | Retry same identity; receiver returns prior commit result |
| Duplicate, late, reordered batch | Deduplicate by stable identity; preserve source and receive timestamps; expose ordering uncertainty |
| Clock drift/rollback/reboot | Keep separate event, receive, and commit times; do not infer freshness from wall clock alone |
| Queue overflow/expiry | Apply explicit priority policy and persist a loss/expiry record; no silent overwrite |
| Reconnection storm | Jittered capped retries, bounded batches/concurrency, and admission control |
| Credential/key failure or suspected compromise | Stop authenticated transmission, preserve encrypted/local data only within the approved retention boundary, surface fault; key lifecycle remains #68/#73 scope |

## Architecture alternatives

### A. Direct device-to-cloud delivery

Advantages: fewer components and no gateway queue. Disadvantages: device connectivity and credentials become cloud dependencies; offline operation needs durable device storage and replay; constrained-device storage and operational visibility may be limited.

### B. Phone/edge gateway relay

Advantages: can centralize local durable buffering, protocol adaptation, and connectivity recovery. Disadvantages: gateway becomes a failure domain; its storage, power, clock, lifecycle, and security must be operated and tested.

### C. Local-first gateway with store-and-forward (selected as the design baseline)

Advantages: local acceptance and alerting can remain independent of cloud availability; durable replay can be observed and tested; the upstream path is decoupled from capture. Disadvantages: requires explicit bounded storage, deduplication, retention, secure local storage, and recovery operations. This is an architectural baseline, not a final deployment selection; M3 entry and the gateway implementation remain gated.

### Delivery policy alternatives

- Best-effort / QoS 0: unsuitable for events whose loss must be observable; no retry/acknowledgement protocol.
- At-least-once / QoS 1 plus durable application commit and idempotency: selected contract. It permits duplicates but makes retry and recovery tractable.
- Exactly-once delivery: rejected as a project promise. Transport-level QoS cannot guarantee atomic effects across independently failing gateway and ingestion stores; idempotent durable processing is the defensible contract.

## Time and observability model

Persist distinct fields for source event time, source sequence/epoch metadata (when defined by #68), gateway receive time, gateway durable-commit time, upstream receive time, and upstream durable-commit time. Record clock-quality/epoch metadata when available. Dashboard consumers must distinguish current, delayed, stale, replayed, missing, expired, rejected, and unknown-time data. A delayed historical sample must never be presented as a current healthy measurement.

## Privacy and security coordination

- Store only the minimum fields required for replay and audit; no raw recordings or unnecessary payload copies.
- Encrypt local persisted telemetry where the selected platform supports it and protect keys separately. Exact mechanism, key lifecycle, deletion, and retention limits are owned by #68/#73 and must be reconciled before implementation.
- Restrict local database, dead-letter, diagnostic, backup, and export access. Logs contain identifiers only where approved and never raw physiological payloads, credentials, or key material.
- Device loss, gateway decommissioning, backup deletion, and retention expiry require a verified deletion lifecycle. This ADR does not establish legal basis or authorize human-data collection.

## Failure-injection and acceptance plan

The implementation slice should add deterministic tests for:

1. No ACK before durable local transaction commit.
2. Crash/restart after commit but before send; replay recovers the event.
3. Upstream commit followed by lost ACK; retry deduplicates to one durable record.
4. Same identity with conflicting content fails visibly.
5. Duplicate, reordered, and delayed batches preserve identity and timestamps.
6. Storage full/read-only and transaction I/O errors stop acceptance without silent loss.
7. Queue byte/event limits and priority-aware overflow preserve loss accounting.
8. Expiry and retention do not rely solely on wall-clock time.
9. Partial batch response advances only confirmed durable commits.
10. Retry backoff is bounded and jittered; reconnect storms do not create unbounded work.
11. DNS, TLS, authentication, gateway, and upstream outages are distinguishable.
12. Diagnostics and artifacts contain no raw payloads or secrets.

Power-loss tests on the actual gateway storage, filesystem, and hardware are a separate HIL requirement. Unit tests and process-kill tests do not establish physical power-loss durability.

## Consequences and implementation sequence

1. Keep #68 responsible for protocol identity/framing/authentication; reconcile its final contract before wire-level implementation.
2. Complete #73 privacy/retention policy and map its approved limits to local queues, logs, dead-letter records, and deletion.
3. After M3-ENTRY and the M2/M3 dependency chain close, implement the durable gateway transaction and idempotent ingestion contract.
4. Add fault-injection tests and dashboard visibility for backlog, late/replayed data, rejection, expiry, and loss.
5. Perform target-storage crash/power-loss testing only when hardware and authorization are available.

## Unresolved parameters (intentionally not invented)

- Queue byte/event capacity, priority quotas, retention periods, expiry windows, and dead-letter retention.
- Maximum batch size/concurrency, retry base/cap/jitter, and reconnection admission limits.
- Event identity encoding and source sequence/boot-epoch representation (#68).
- Storage medium, filesystem, sync behavior, encryption/key storage, and verified deletion (#68/#73).
- Cloud ingestion API, durable transaction boundary, and deduplication retention.
- Clock synchronization and uncertainty representation.

## Implementation status and conformance boundary

The M3 implementation delivers a **local-first gateway slice**, not the complete device-to-gateway-to-upstream store-and-forward system described by this ADR. M3 gateway/dashboard acceptance (Issues #74–#77; PRs #488–#489) and the corresponding tests establish the following software behavior only.

### Implemented and tested locally

- The standard-library WSGI gateway binds to loopback only. A physical gateway deployment and remote network exposure are not implemented.
- The accepted event schema is an allow-listed, synthetic/non-human operational-status record. Raw PPG/IMU payloads and human-subject data are not accepted or stored.
- SQLite is configured for WAL, `synchronous=FULL`, foreign keys, and secure deletion. The local ingest acknowledgement is returned only after the event transaction commits; storage errors do not return a successful acknowledgement.
- Event identity is immutable. A retry with the same identity and canonical content returns the prior accepted result; conflicting identity reuse and non-increasing per-device sequence values are rejected.
- Capture/device time, gateway receive time, commit marker, and acknowledgement time are represented separately. Local replay is read-only and ordered by per-device sequence.
- Event and deletion-tombstone retention use explicit finite configuration. Tenant, role, purpose, and device scopes are checked; stale and fault states remain visible.
- The dashboard and the Renode-to-gateway-to-dashboard replay path are covered by `tests/test_gateway.py` and `tests/e2e/test_renode_gateway_dashboard_replay.py`. The process-exit/reopen test demonstrates SQLite WAL process-crash recovery, not physical power-loss durability.

### Implemented bounded software outbox slice (Issue #544)

The following hardware-independent software slice is implemented for the gateway's existing synthetic, non-human operational metadata events only:

- An opt-in SQLite outbox is created only when the caller supplies an explicit `DeliveryPolicy`. Event-count, serialized-byte, priority-reserve, batch, retry-cap and jitter parameters are validated; no production capacities or retention durations are selected by this repository.
- The accepted event and its outbox row commit in the same SQLite transaction. A full queue rejects local acceptance before ACK; existing pending or quarantined records are not silently displaced.
- Fault, invalid, unavailable and danger events use reserved priority capacity and are selected ahead of routine events. The outbox is bounded by both event count and serialized bytes.
- A provider-neutral `UpstreamTransport` interface accepts bounded batches. The adapter contract requires an authenticated application-level durable-commit acknowledgement before an event can be reported accepted. Socket writes, transport ACKs, unauthenticated responses, malformed outcomes and timeouts never remove an outbox row.
- Retry attempts, next-attempt times and reason codes are persisted. Exponential backoff is capped and jittered using explicit policy parameters. Partial batch outcomes are handled per event; permanent rejections remain quarantined as payload-free reason codes.
- Payload-free metrics expose pending/quarantined counts and bytes by priority, oldest age, attempts and last successful durable-commit time.
- Pending and quarantined outbox records are retained across process restart and excluded from the ordinary event TTL purge. This preserves delivery work but does not establish a monotonic expiry or deletion schedule.

This is a software outbox and scheduler only. The transport is injectable; deterministic tests use a fake receiver. No real network adapter or upstream service is selected, configured, or enabled.

### Implemented opt-in HTTPS/mTLS client adapter slice (Issue #547)

The bounded outbox now has an optional provider-neutral HTTPS client adapter. It is code only and is never constructed by default:

- Construction requires an explicit HTTPS URL, pseudonymous tenant scope, CA trust bundle, client certificate/key, finite timeout, and request/response byte limits. URL userinfo, query strings, and fragments are rejected.
- The adapter uses certificate and hostname verification, requires TLS 1.2 or newer, loads the explicitly supplied client identity, disables ambient proxy configuration, and rejects redirects.
- The v1 request is strict bounded UTF-8 JSON containing only the tenant scope and the already validated synthetic, non-human operational event fields. Its exact envelope is:

```json
{
  "protocol_version": 1,
  "tenant_id": "synthetic-lab",
  "events": [{
    "event_id": "event-1",
    "device_id": "bench-device-01",
    "sequence": 1,
    "device_timestamp_ms": 10,
    "state": "current",
    "fault_code": null,
    "source_class": "synthetic",
    "human_data": false
  }]
}
```

The exact response envelope is:

```json
{
  "protocol_version": 1,
  "acknowledgement": "durable-commit",
  "accepted_event_ids": ["event-1"],
  "retryable": {},
  "permanent": {}
}
```

The response partitions every submitted event ID exactly once across `accepted_event_ids`, `retryable`, and `permanent`. Reason values are bounded machine codes, never arbitrary upstream text. HTTP 401/403, 408/425/429 and 5xx are retryable; other non-2xx responses are permanent rejections; redirects are rejected. A 2xx response without the exact durable-commit acknowledgement is retryable and never accepted.
- The v1 response parser rejects duplicate keys, unknown/missing fields, unsupported versions, oversized bodies, invalid UTF-8, and event-ID partitions that do not exactly match the submitted batch.
- A per-event accepted result is returned only for a 2xx response whose authenticated TLS peer returns the exact application acknowledgement `durable-commit`. Authenticated HTTP rejection responses may classify events as retryable or permanent but cannot acknowledge them as accepted.
- The adapter does not prove that a remote server actually persisted data; the upstream service must independently implement commit-before-ACK. No such service, endpoint, trust bundle, certificate, or deployment has been selected or configured.

### Not implemented or not established

- Device-side durable offline queues and an upstream ingestion service are not implemented. The HTTPS/mTLS client adapter is present as opt-in code only; there is no server, selected endpoint, production authentication/key integration, or end-to-end sender-retention/deletion protocol.
- The software outbox has one priority reserve and backpressure admission; production multi-class quotas, class-specific expiry/drop policy, durable loss accounting, and reserved recovery/control capacity remain unresolved.
- The provider-neutral scheduler and HTTPS client support bounded batches, partial outcomes, capped exponential backoff/jitter and quarantine, but there is no reconnect-stage state machine, operator remediation workflow, or production concurrency/deployment policy.
- Retention for pending/quarantined outbox rows is not time-bounded in this slice. Monotonic expiry and clock-rollback guarantees required by this ADR are not established; pending rows remain bounded by configured count/byte capacity and are not silently purged.
- The local gateway is loopback-only; remote TLS/authentication deployment and cloud delivery are not implemented. The mTLS client is not configured or activated.
- No selected physical storage medium, filesystem/controller behavior, physical power-cut test, or hardware durability result is established. Process-crash tests and Renode/host CI are not substitutes for physical HIL.

Accordingly, M3's local gateway/dashboard and the M4 opt-in synthetic-event outbox/scheduler plus explicit HTTPS/mTLS client adapter have software implementation and regression coverage. This does **not** mark this ADR's full end-to-end delivery contract IMPLEMENTED, TESTED, or HARDWARE_VERIFIED. Actual upstream ingestion service, device-side queues, production security/deployment, bounded retention/expiry, and physical-storage guarantees remain open implementation or verification work; unresolved parameters below remain unresolved.
 
## Evidence boundary

DOCUMENTED is not IMPLEMENTED. Process-level tests are not physical power-loss verification. Synthetic tests are not field reliability measurements. This ADR makes no emergency-delivery, availability, latency, clinical, worker-safety, or exactly-once claim.
