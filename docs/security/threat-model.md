# STRIDE threat model and security traceability

**Status:** M4 software threat inventory for Issue #974.
**Method:** STRIDE (Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege).
**Scope:** Device, Telemetry, Alerting, Response, Identity, and Research logical bounded contexts. These are security analysis boundaries across the monorepo, not claims that each is a separately deployed service.

## Security assumptions and rules

1. Treat profiles, device input, telemetry, browser requests, imported datasets, restored backups, and external service responses as untrusted.
2. Default deny. Authenticate the principal, authorize the exact action and resource scope, validate freshness/revision, then persist.
3. Preserve provenance and audit metadata without copying credentials, tokens, private keys, or sensitive payloads into logs.
4. Bound request bodies, collections, retries, queues, CPU, and retention. Reject malformed, stale, conflicting, or unclassified inputs.
5. Keep local alert behavior independent of network delivery. Distinguish simulated, stale, unavailable, invalid, and live states.
6. Link each high-risk scenario to a control, executable verification, hazard, requirement, and tracking issue.

## Context inventories

- [Device](contexts/device.md) — provisioning, identity binding, profile/configuration lifecycle and firmware state.
- [Telemetry](contexts/telemetry.md) — ingest, framing, sequence/freshness, durable persistence, replay and export.
- [Alerting](contexts/alerting.md) — signal/fault inputs, alert state, local output and remote notification separation.
- [Response](contexts/response.md) — responder/operator access, acknowledgement, escalation and privacy boundary.
- [Identity](contexts/identity.md) — sessions, credentials, roles, purpose, tenant/device scope and audit.
- [Research](contexts/research.md) — datasets, experiments, evidence manifests, provenance and human-data separation.

## Cross-context trust boundaries

| Boundary | Untrusted side | Required enforcement | Existing verification |
|---|---|---|---|
| Device to Gateway | Device identity, firmware/profile claims, sensor payload | Exact device/profile binding, authenticated identity, schema and sequence validation | tests/test_device_provisioning.py; tests/test_gateway_sensor_telemetry.py |
| Browser to Gateway | Origin, session, CSRF token, route and forwarded headers | Secure session lifecycle, CSRF/origin checks, host/proxy validation, default-deny authorization | tests/test_gateway_multiuser_security.py; tests/test_remote_gateway_security.py |
| Gateway to storage | Retried writes, partial failures, restored data | Transactional persistence, idempotency, bounded retention, tombstones | tests/test_gateway_sensor_telemetry.py; tests/test_privacy_retention.py |
| Research inputs to evaluation | Dataset files, metadata, claims and run outputs | Explicit source classification, immutable hashes, path confinement and claim verification | tests/test_research_preparation.py; tests/test_evidence_manifest.py |
| Alert engine to responder | Alert state, notification delivery and acknowledgement | Keep local output independent; scope responder actions; preserve audit trail | tests/test_alert_thresholds.py; tests/test_local_alert_outputs.py; tests/test_gateway_multiuser_security.py |

## Risk treatment

Severity is a qualitative prioritization, not a measured likelihood or safety classification. HIGH means a plausible compromise can cross tenant/device boundaries, corrupt safety-relevant state, expose sensitive data, or suppress availability. A HIGH entry is not accepted merely because a test exists; the control and verification must remain linked and passing in CI.

## Residual risk register

| Residual risk | Why repository tests cannot close it | Required separate evidence |
|---|---|---|
| Compromised production host, signing key, or operator workstation | Repository tests do not inspect deployed host/key custody | Deployment hardening, key ceremony, monitoring and incident exercise |
| Physical access, board debug ports, RF jamming, sensor substitution | Host tests and Renode are not physical security tests | Board-specific secure-boot/HIL/RF and physical assessment |
| Human-data re-identification or unlawful processing | Synthetic fixtures do not authorize real data use | Controller-led DPIA, lawful basis, ethics and data permissions |
| Third-party service outage or provider compromise | Local tests do not establish external provider behavior | Provider due diligence, service contract and operational fallback |

## Non-claims

This inventory is not a penetration-test report, formal threat proof, security certification, regulatory or legal opinion, clinical validation, or evidence that production deployment is secure. Existing controls are referenced as implementation evidence, not as proof that all threats are eliminated.

## Governance

Changes to trust boundaries, threat severity, controls, or residual-risk treatment require a linked Issue and reviewable PR. Do not mark an external or physical risk accepted by changing documentation alone. See the related hardware/profile threat model in hardware-profile-threat-model.md and Issue #607, identity/audit work in Issue #600, and this cross-context inventory in Issue #974.