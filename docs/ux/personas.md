# Stakeholder personas

**Status:** Product-design baseline for software implementation; not evidence of participant research.
**Authority:** Source stakeholder groups in the maintainer-supplied product proposal; role and purpose names are reconciled with `gateway/authorization.py`.
**Research boundary:** These are synthesized role-based design personas. No real participant interviews, observations, SUS scores, or usability outcomes are claimed. These artifacts are not evidence of participant research.

## Worker

- **Primary needs:** Know whether the assigned helmet is paired, reporting, and in a clear healthy/degraded/fault state; understand the next safe action.
- **Fears and failure concerns:** Silent sensor/connection failure, confusing setup, another worker seeing their information, and an alert that appears authoritative when its evidence is uncertain.
- **Critical tasks:** Pair an assigned device; verify readiness; understand local status and alerts; recover from a supported connection interruption; request help.
- **Existing authorization basis:** The `device` principal is limited to `operational_telemetry`. The application must additionally bind access to the authenticated device and its assigned worker context; the role name alone is not a worker-account implementation.
- **Data visibility:** Only the assigned device's operational state and the minimum status needed for the worker's task.
- **Must not see:** Other workers' records, organization-wide fleet views, research datasets, credentials, or unrestricted historical health/telemetry exports.
- **Success indicators:** Pairing and readiness are understandable; faults are visible; recovery instructions are actionable; cross-worker access is denied.

## Responder

- **Primary needs:** Receive an authorized incident assignment, acknowledge it, understand the incident state and permitted response information, and complete a traceable closeout.
- **Fears and failure concerns:** Missing or duplicated assignments, stale information, lost offline actions, ambiguous ownership, and accidental access to incidents outside the responder's scope.
- **Critical tasks:** Review assigned incidents; acknowledge; follow an authorized response workflow; record actions and closeout; reconcile queued actions after connectivity returns.
- **Existing authorization basis:** The current `operator` role is not a responder role and does not itself prove incident-assignment authorization. A dedicated assignment-scoped `responder` authorization profile is planned.
- **Planned permissions:** `view_assigned_incidents`, `acknowledge_assigned_incidents`, `append_response_notes`, and `close_assigned_incidents`, each constrained to active assignments and auditable transitions.
- **Data visibility:** Minimum incident details required for assigned response, with explicit expiry/revocation when assignment ends.
- **Must not see:** Unassigned incidents, unrestricted worker profiles, research data, identity credentials, or global fleet administration.
- **Success indicators:** Assignment scope is enforced; state transitions are attributable; offline actions are visibly pending and safely reconciled.

## Safety Manager

- **Primary needs:** Understand site-scoped fleet readiness, review alerts and incident trends, assign responders where authorized, and produce operational reports.
- **Fears and failure concerns:** Incomplete fleet status presented as healthy, cross-site disclosure, untraceable overrides, and confusion between software status and certified safety evidence.
- **Critical tasks:** Review authorized site status; inspect alert provenance and state; coordinate incident response; review operational trends; export only approved, scoped reports.
- **Existing authorization basis:** The `operator` role provides a base set of operational purposes such as `view_operational_state` and `view_device_inventory`; these are not a substitute for tenant/site scope enforcement.
- **Planned permissions:** Site-scoped `review_alerts`, `assign_responders`, and `view_aggregate_operational_reports`, with sensitive actions audited.
- **Data visibility:** Aggregated site-level operational state by default; identifiable device/worker detail only when necessary and separately authorized.
- **Must not see:** Other tenants' sites, raw research datasets, secrets, or unrestricted personal/health histories.
- **Success indicators:** Scope boundaries are testable; stale and missing data are explicit; every consequential action has an audit reference.

## Researcher

- **Primary needs:** Import an authorized dataset, declare a research purpose, inspect provenance and quality, and reproduce an experiment from a versioned manifest.
- **Fears and failure concerns:** Unclear data rights or consent, accidental production-data access, missing provenance, silent transformations, and simulated data being mistaken for human or physical evidence.
- **Critical tasks:** Review dataset eligibility; import approved de-identified or synthetic data; document transformations; configure reproducible experiments; export derived artifacts under policy.
- **Existing authorization basis:** No current role grants research access. The existing `privacy_operator` role is limited to operational metadata export/deletion and must not be reused as a researcher role.
- **Planned role and permissions:** A distinct `researcher` role with purpose-scoped dataset discovery/import, experiment execution, and derived-result access. Raw human data remains outside Git, CI, and Releases; real participant work requires independently evidenced ethics, consent, data-rights, privacy/legal, and safety prerequisites.
- **Data visibility:** Only datasets explicitly released to the declared purpose and the minimum fields needed for the experiment.
- **Must not see:** Production operational records by default, direct identifiers, secrets, unapproved human data, or another study's restricted inputs.
- **Success indicators:** Dataset eligibility and provenance are machine-verifiable; experiments are reproducible; evidence class and limitations remain explicit.

## Operator / DevOps

- **Primary needs:** Diagnose service and deployment health, correlate failures, follow safe runbooks, and recover services without exposing sensitive data.
- **Fears and failure concerns:** Secret leakage, incomplete diagnostics, unsafe production changes, and observability dependencies affecting critical sensing or alert paths.
- **Critical tasks:** Inspect service health and sanitized diagnostics; correlate events; follow deployment and incident runbooks; verify recovery and record the outcome.
- **Existing authorization basis:** The `operator` role supports bounded inventory/diagnostic/operational-state purposes. The separate `identity_admin` role is bootstrap-only and is not a general DevOps privilege.
- **Planned permissions:** Explicit environment- and service-scoped deployment operations, with approval and audit boundaries defined separately from routine read-only diagnostics.
- **Data visibility:** Sanitized service metadata, health summaries, correlation identifiers, and approved deployment state.
- **Must not see:** Secret values, access tokens, raw worker health payloads, research inputs, or data outside the assigned operational scope.
- **Success indicators:** Runbooks resolve to current procedures; diagnostics are correlated and redacted; recovery is verifiable and does not weaken safety controls.

## Cross-persona design rules

1. Deny by default; bind every read and mutation to tenant, purpose, role, and resource scope.
2. Show data freshness, source, quality/fault state, and simulated-versus-real evidence class where relevant.
3. Do not equate an existing broad role with a future product persona. Planned permissions remain unavailable until implemented and tested.
4. Keep raw human data and secrets out of repository artifacts, logs, CI, and Releases.
5. Provide clear error, recovery, and escalation paths without inventing physiological thresholds or safety claims.
6. Treat accessibility, localization, and RTL as shared requirements across all personas; detailed component standards are tracked in the design-system and accessibility work.
