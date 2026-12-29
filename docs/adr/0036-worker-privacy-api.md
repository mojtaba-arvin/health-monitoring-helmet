# ADR 0036 — Worker-scoped privacy summary, consent receipts, and data-rights requests

- **Status:** Accepted
- **Date:** 2026-12-29
- **Decision owner:** Repository maintainers under the repository agent-execution policy
- **Scope:** Central Worker API, Gateway worker identity, consent registry, and the Worker app privacy experience
- **Requirements:** None. The repository has not yet registered stable requirement IDs for the Worker privacy API; this ADR defines the software boundary and does not assert legal compliance or grant permission to collect human-health data.
- **Components:** Central Worker API; Gateway IdentityManager; ConsentRegistry and ConsentEnforcer; worker data-lifecycle boundary; Worker app
- **Implementation issues:** #1543 (API) and #970 (Worker app consumer)
- **Verification:** `tests/test_worker_privacy_api.py`, `tests/test_worker_api_auth.py`, `tests/test_consent_framework.py`, and `tests/test_api_contract.py`; exact-head CI verification is pending.

## Context

The Worker API already authenticates a worker against one assigned site and one assigned device. It exposes operational status, assigned-device alerts, support requests, and a legacy privacy-preferences value, but it does not provide a consolidated account of data visibility, versioned consent receipts, or a worker-scoped data-rights request path.

The repository already has an append-only consent framework with pseudonymous subject references and a fail-closed alert-only policy. Gateway ingestion remains operational-only: the current boundary rejects human-data events, and the default policy does not enable optional diagnostics. Actual operational-data deletion is guarded by the separate `privacy_operator` role and the existing data-lifecycle operations.

The Worker app needs a privacy screen that reports the actual scope and policy state, can record and revoke a bounded consent receipt, and can submit a request for review without being given deletion authority.

## Decision

1. **Derive privacy visibility from the authenticated identity.** Add a Worker privacy-summary endpoint that reports the Worker role, one-site/one-device scope, assigned-device alert visibility, absence of responder incident-queue/transition access, current policy flags, and configured recipients. It returns scope descriptions rather than worker, tenant, site, or device identifiers. The current recipients are Gateway and Central; no external recipient is configured.

2. **Use the existing append-only consent framework.** Store a random `subject_ref` mapping in the Gateway identity store and consent receipts in the Central consent ledger. The mapping is not returned to the Worker. The only Worker-grantable purpose is `optional_diagnostics`; the server fixes its scope to `assigned_device_optional_diagnostics`, recipient to `central`, policy version, and text version. Receipts expire after 30 days and can be revoked. Repeated grants return the existing active receipt.

3. **Do not treat consent as authorization to transmit.** A receipt records the Worker’s choice but does not change policy. The current policy remains `alert_only_mode=true` and `human_data_enabled=false`; optional diagnostics transmission remains blocked. Gateway ingestion continues to reject human-data events. Any future diagnostics or human-data path must separately integrate the correct subject mapping, consent enforcement, threat model, and the repository's M5 approval gates before it can transmit.

4. **Make erasure a request, not a Worker deletion operation.** Add an idempotent Worker request endpoint and a Worker-scoped read-back endpoint. The server derives assignment scope from the authenticated principal, stores only the bounded request metadata needed for review, and returns `pending_review`. It never deletes data or claims fulfillment. A privacy operator must review the request and use existing privacy-operator authorization and data-lifecycle operations for any permitted deletion.

5. **Keep privacy audit records pseudonymous.** Consent receipts use the ConsentRegistry audit ledger. Worker data-rights request audit events use a separate `worker_privacy_audit` table containing only `subject_ref`, purpose, resource ID, outcome, timestamp, and retention metadata. Direct worker, tenant, site, and device identifiers and free-form payloads are excluded from privacy audit records.

6. **Grant only request capability to Workers.** Add `request_data_erasure` to the Worker purpose set and device-bound purpose checks. Existing and newly authenticated Worker identities receive this request-only capability. Workers do not receive `delete_operational_metadata` or any privacy-operator authority.

## Alternatives considered

| Alternative | Decision |
|---|---|
| Let a Worker delete operational data directly | Rejected: it would bypass privacy-operator authorization and data-lifecycle controls. |
| Reuse support requests for erasure | Rejected: support requests have different semantics, delivery state, and retention. |
| Let the client submit site/device/recipient scope | Rejected: scope and recipients must be derived or fixed server-side. |
| Treat a consent receipt as permission to transmit diagnostics | Rejected: consent alone cannot override alert-only policy or M5 gates. |
| Put direct worker/site/device identifiers in privacy audit rows | Rejected: privacy audit uses a pseudonymous subject reference. |

## Consequences

- Central gains versioned privacy-summary, consent-list/grant/revoke, and erasure-request/read-back routes.
- Worker identities gain a request-only purpose; the privacy-operator deletion capability remains separate.
- Data-rights requests and privacy audit rows are bounded by Central's configured retention. Consent receipts remain append-only under the ConsentRegistry lifecycle; their 30-day expiry controls whether they are current, not whether the audit receipt is deleted.
- The Worker app can accurately explain who receives operational data and the current no-human-data policy.
- Erasure requests remain pending until an authorized privacy operator processes them. This ADR does not create an operator dashboard or claim automatic erasure.
- A future diagnostics transport must share the correct consent enforcement boundary; the current receipt is not a transport authorization.

## Risks and revisit triggers

Revisit this ADR if a new data recipient is introduced, optional diagnostics or human data is enabled, Worker assignment cardinality changes, privacy-operator processing becomes automated, the consent text/purpose changes, or retention requirements change. The 30-day receipt expiry is a product-level renewal interval, not a legal retention determination.

## Review

- **Review status:** not_reviewed
- **Last reviewed:** none
- **Next review due:** none

No periodic review has been completed for this ADR.
