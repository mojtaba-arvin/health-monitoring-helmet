# M3 Gateway-to-Dashboard End-to-End Protocol

- Protocol ID: m3-gateway-dashboard-e2e
- Validation level: implementation
- Evidence class: implementation-verification
- Data source: accepted M2 Renode report, run 48824617469, pinned at evidence/runs/m2-firmware-renode-tier2/48824617469/report.json
- Test entry point: tests/e2e/test_renode_gateway_dashboard_replay.py

## Purpose

Verify that the M2 Renode implementation evidence can be represented as minimized operational events, accepted by the local-first gateway, retained under a finite TTL, replayed deterministically, and rendered by the local operator dashboard with explicit current, stale, unavailable, fault, and replayed semantics.

This protocol validates software integration only. The test uses the accepted M2 report as a pinned source fixture; it does not start a second Renode emulator. The separate Tier 2 workflow reruns the repository's pinned Renode 1.17.1 firmware regression.

## Input provenance

The fixture must remain bound to the exact successful M2 implementation-verification report. Assertions cover the source PR and merge provenance, vector-table initial SP/reset vector, post-observation CPU SP/PC, Renode boot marker, and boot-counter progression. The fixture is not a physiological dataset and contains no human subject identifiers.

## Minimized event schema

The synthetic device scope is renode-nrf52840dk-01. The gateway accepts only:
- immutable event_id;
- pseudonymous device_id;
- strictly increasing signed-64-bit integer sequence;
- non-negative signed-64-bit monotonic device_timestamp_ms;
- bounded operational state (current, stale, unavailable, invalid, fault, danger);
- allow-listed fault_code, required for unavailable, invalid, and fault states;
- explicit source_class=synthetic and human_data=false.

Raw PPG, heart rate, oxygen saturation, identity, free-form clinical text, and arbitrary payload fields are prohibited. The test injects no such values except one negative raw_ppg field used to assert rejection.

## Procedure

1. Validate the pinned M2 report and its exact implementation-only provenance.
2. Start an isolated temporary SQLite WAL store with explicit finite event and tombstone TTLs, a test-only 30-second freshness threshold, and separate device/operator principals with exact device scopes.
3. POST sequence 1 with immutable event identity, state current, and explicit synthetic/non-human source classification through the same-origin HTTP API.
4. Read the operator state and assert current.
5. Advance the injected clock beyond the 30-second freshness window and assert stale.
6. POST sequence 2 with state fault and the allow-listed link_lost code.
7. Assert fault is preserved and replay returns sequences 1 then 2 in deterministic order.
8. Read the static dashboard and JavaScript from the same origin; assert replayed/unavailable semantics are present.
9. Read the same device as a different tenant and assert unavailable.
10. Submit a raw_ppg field and assert the gateway rejects the payload.
11. Run the full repository T1 regression and pinned Tier 2 Renode workflow against the exact PR head/merge tree.

## Acceptance

- M2 fixture provenance and boot assertions match the indexed report.
- Gateway accepts only minimized allow-listed events and enforces immutable event identity, idempotency, sequence, tenant, role, purpose, device scope, and finite TTL boundaries.
- Current transitions to stale when freshness expires; explicit fault remains fault.
- Replay preserves order and historical events are labelled REPLAYED in the UI.
- Dashboard/API are same-origin, loopback-only, and require role and per-device authorization for data routes.
- Missing/failed state is UNAVAILABLE, never healthy/current; production freshness is UNKNOWN unless an operator explicitly configures a threshold.
- Raw physiological payloads are rejected.
- Exact-head T1 and post-merge Tier 2 Renode regression succeed.

## Limits

No physical board, hardware-in-the-loop, sensor calibration, human data, physiological accuracy, clinical, medical, safety, regulatory, or production-readiness claim is made. The gateway's deployment-specific key lifecycle, legal retention approval, physical deletion from WAL/filesystem/backups, remote TLS, and operational deployment remain separate decisions.
