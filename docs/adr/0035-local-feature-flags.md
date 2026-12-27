# ADR 0035 — Local, fail-closed feature flags and device-scoped snapshots

- **Status:** accepted
- **Date:** 2026-12-27
- **Decision owner:** Repository maintainers
- **Scope:** Local feature-flag definitions/evaluation for Dashboard, apps, and services; device/profile-scoped firmware capability snapshot export.
- **Requirements:** none; the source proposal's feature-rollout request is tracked by Issue #1019 and is not yet normalized into stable requirement IDs in the current requirements catalog.
- **Implementation Issues:** #1019
- **Verification:** \`tests/test_feature_flags.py\`; exact-head CI evidence pending.
- **Review:** not_reviewed; no completed review date or next review due date is recorded.

## Context

The product requires gradual rollout for optional Dashboard/application/service behavior and device-level firmware capabilities without making a hosted feature-flag provider a runtime dependency. Existing configuration-rollout and identity/audit work provide adjacent foundations, but a separate feature-flag contract is needed for deterministic scoped evaluation, immutable revisions, and replay.

The implementation is constrained to local self-hosted use. It must not turn safety, privacy, security, or emergency behavior into runtime-configurable flags. Unknown flags, missing or invalid tenant context, and absent rules must remain disabled. A device-targeted export must be bound to the exact tenant/site/device/profile and must not be mistaken for an authenticated deployment artifact.

The normative schema dialect is JSON Schema Draft 2020-12 (https://json-schema.org/draft/2020-12/schema). The implementation uses Python's standard library and SQLite; no external feature-flag SDK or provider account is required.

## Decision

1. Store tenant-owned flag definitions and append-only change events in a local SQLite registry. Each mutation increments a per-flag revision and writes the new state and audit event in one immediate transaction.
2. Expose `FeatureFlagService` as the public API and require an explicit caller-supplied authorization callback for creation, mutation, evaluation, history, replay, and firmware export. Keep the raw SQLite registry internal and out of the package exports so callers cannot bypass the authorization facade. The integrating application must derive the actor from its existing authenticated identity and enforce role, purpose, tenant, site, device, and profile scopes. Missing or failing authorization denies the operation.
3. Require tenant-scoped rules with optional site/device/profile narrowing. Use deterministic specificity precedence (device, then profile, then site); unknown flags, cross-tenant contexts, absent rules, and ambiguous matches evaluate disabled. Wildcards and percentage/random rollout are not supported.
4. Support only \`OPTIONAL_UI\`, \`NON_SAFETY_OPERATIONAL\`, and \`FIRMWARE_CAPABILITY\` classes with \`ui.\`, \`ops.\`, and \`firmware.\` ID prefixes. Protected safety/security/privacy/emergency behavior is rejected and remains an invariant outside the flag service.
5. Keep an append-only SQLite change history with before/after state, actor/reason metadata, update/delete triggers, and a SHA-256 hash chain. The chain is tamper-evident application history, not a signature and not protection against full database replacement.
6. Export exact device/profile-scoped firmware snapshots with a canonical SHA-256 digest. Snapshots remain explicitly unsigned and undelivered; existing authenticated configuration rollout and release signing remain responsible for signing, delivery, and activation.

This decision does not add a hosted provider, network control plane, percentage rollout, safety-critical feature toggles, direct device write, firmware flashing, or physical acceptance claim.

## Alternatives considered

| Alternative | Benefits | Costs / risks | Reason not selected |
|---|---|---|---|
| Hosted Unleash/Flagsmith service | Mature dashboards and provider SDKs | Adds external account, network, operational dependency, and third-party data flow | Rejected because local self-hosted operation is required |
| Environment-variable toggles | Minimal implementation and no database | No tenant/site/device/profile targeting, audit, revision, or replay | Rejected because rollout and audit scope are insufficient |
| Mutable JSON file | Human-readable and easy to back up | Concurrent writes, lost updates, and no append-only revision history | Rejected because changes must be transactional and replayable |
| Local SQLite registry with explicit authorization and immutable events | Self-hosted, deterministic, revisioned, auditable, and reversible | Requires callers to provide a correct authorization adapter and manage local database backup | Selected; no external service is required |

## Consequences

- Unknown flags and missing rules remain disabled. No global or wildcard rollout is possible.
- A caller must bind the authorization callback to its existing identity provider; the package does not authenticate tokens itself.
- The audit hash chain detects row changes but is not a digital signature or external trust anchor.
- Firmware snapshots are data artifacts only. They are not deployable until wrapped by authenticated configuration rollout and release-signing controls.
- Safety-critical behavior cannot be enabled, disabled, or altered through this service.
- Local SQLite backup, restore, retention, and access control remain deployment responsibilities.
- The service is reversible: callers can stop evaluating flags and use compiled defaults; historical definitions remain available for audit.

## Requirements and component traceability

| Requirement ID | Component / bounded context | Implementation Issue | Verification evidence |
|---|---|---|---|
| none (not yet normalized) | Local feature-flag registry, evaluator, and firmware snapshot export | #1019 | \`tests/test_feature_flags.py\`; exact-head CI pending |

## Risks and revisit triggers

- A caller that constructs an actor without deriving it from authenticated identity could bypass authorization. Revisit when a concrete Gateway/Dashboard adapter is added; the authorization callback must remain mandatory.
- A local administrator can replace the entire SQLite file and recompute its hash chain. Add external anchoring only if a concrete threat model requires it.
- Revisit the snapshot contract before any firmware consumer is enabled; require authenticated configuration delivery and a trusted signature before application.
- Any request to flag safety, privacy, authentication, encryption, secure boot, watchdog, power protection, emergency response, or retention behavior requires a separate architecture/safety review and is outside this decision.
- Revisit if percentage rollout, cross-tenant global flags, hosted provider interoperability, or a new JSON Schema dialect becomes a requirement.

## Review history

No periodic review has been completed. The machine-readable register records ADR-0035 as \`not_reviewed\`; no completed review date or next review due date is claimed.
