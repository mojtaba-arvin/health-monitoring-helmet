# Local feature-flag contract

**Status:** Implemented local contract; deployment and device activation remain separate.
**Implementation:** Issue #1019.
**Schemas:** JSON Schema Draft 2020-12, schema version 1.

## Purpose and boundary

The \`feature_flags\` package provides a self-hosted, in-process API backed by SQLite. Dashboard, application, and service code can use the same evaluator without a hosted Unleash/Flagsmith account, SDK, or network dependency.

Flags are limited to optional UI behavior, non-safety operational behavior, and explicitly allow-listed firmware capabilities. Safety-critical behavior is not configurable through this service. Fall detection, alert generation, watchdogs, power/brownout protection, privacy, authentication, authorization, encryption, secure boot, firmware verification, emergency response, and retention remain invariants outside the flag service.

The package does not authenticate bearer tokens. Every operation requires a caller-supplied actor and explicit authorization callback. The integrating service must derive the actor from its existing authenticated identity and enforce role, purpose, tenant, site, device, and profile permissions before allowing the operation. Missing or failing authorization callbacks deny the operation.

## Public API construction

Use `FeatureFlagService.open(path, authorizer=...)` as the supported package entry point. The package does not export the raw SQLite registry: registry methods are persistence internals and must not be used to bypass the service's mandatory authorization callback. The service owns and closes its registry; use it as a context manager or call `close()`.

```python
from feature_flags import FeatureFlagActor, FeatureFlagScope, FeatureFlagService

with FeatureFlagService.open(
    "var/helmet-feature-flags.sqlite3",
    authorizer=existing_authorization_adapter,
) as service:
    decision = service.evaluate(actor, "ui.new_dashboard", FeatureFlagScope("tenant-a"))
```

## Definition and scope

A definition has schema version 1, a tenant owner, a class, a description, a monotonically increasing revision, and zero or more rules. New definitions contain no rules and therefore evaluate disabled.

Flag IDs are class-prefixed:

- \`ui.*\` — \`OPTIONAL_UI\`
- \`ops.*\` — \`NON_SAFETY_OPERATIONAL\`
- \`firmware.*\` — \`FIRMWARE_CAPABILITY\`

Protected safety/security/privacy/emergency tokens are rejected after normalizing dot, underscore, and hyphen separators, even when placed below an otherwise valid prefix. There is no global tenant, wildcard scope, percentage rollout, random sampling, or implicit enablement.

Every rule requires \`tenant_id\` and may narrow to \`site_id\`, \`device_id\`, and/or \`profile_id\`. All identifiers are bounded opaque values. A rule only matches when every dimension it declares equals the evaluation context. The flag owner, rule, actor, and evaluation context must belong to the same tenant.

## Deterministic precedence

When multiple rules match, the most specific rule wins. Specificity is ordered by the presence of \`device_id\`, then \`profile_id\`, then \`site_id\`; a more specific rule overrides a tenant-wide rule. Duplicate scopes are rejected. A defensive equal-priority conflict returns disabled rather than selecting arbitrarily.

Unknown flags, missing or invalid tenant context, tenant mismatches, missing matching rules, ambiguous matches, and invalid snapshots fail closed. No rule means disabled.

## Mutations, audit, and replay

Creating a flag and replacing its rules are revisioned transactions. Each mutation requires an actor identity, a reason, and a successful authorization callback. The registry stores the current definition and an audit event in one SQLite transaction.

Change rows contain only bounded identity, scope/revision, reason, and before/after definition metadata; they do not contain telemetry or participant payloads. SQLite triggers reject update/delete operations on history rows. A SHA-256 hash chain detects row modification when verified. This is tamper-evident application history, not a digital signature or protection against an administrator who can replace the entire database and chain.

Historical state can be replayed only at an exact, existing flag revision; a missing revision is never substituted with an earlier state. Revision conflicts require a reload and retry; changes are not silently overwritten.

## Firmware snapshot export

A firmware snapshot requires exact tenant, site, device, and profile scope. It includes only \`FIRMWARE_CAPABILITY\` flags, each with an explicit enabled value, source flag revision, and decision reason. The canonical JSON payload is bound to the exact target and has a SHA-256 digest. `registry_revision` is the latest global append-only audit sequence across all flag changes; each included flag also carries its own exact revision. Snapshot verification checks digest syntax, revision bounds, and enabled/reason consistency.

Snapshots are deliberately marked \`signature_status=UNSIGNED\` and \`delivery_status=NOT_ATTEMPTED\`. The digest detects payload changes; it does not authenticate the producer. The package does not write to devices, flash firmware, or activate flags. A consumer must pass the snapshot through the existing authenticated configuration-rollout and release-signing controls before device delivery or application. Firmware must retain its compiled safety/security defaults when no trusted snapshot is available.

## Local operation and failure behavior

- SQLite is the local source of truth; WAL, full synchronous writes, foreign keys, and immediate write transactions are used.
- No external provider SDK, hosted account, or remote API is required.
- The package does not implement percentage rollouts or cross-tenant/global flags.
- Authorization callback errors, database errors, revision conflicts, and audit-chain failures are surfaced; they never become an enabled decision.
- Operators must not put secrets, participant identifiers, or sensitive payloads in flag descriptions or change reasons.
