# Stakeholder journeys and failure paths

**Status:** Software journey contract for synthetic-user and local-mock verification.
**Source:** M4 UX Stage 5.2; personas and authorization boundaries in [personas](../personas.md) and [role/needs matrix](../role-needs-matrix.yaml).
**Machine-readable source:** [journey-matrix.json](journey-matrix.json).

## Scope and evidence boundary

These journeys connect first helmet setup and operational alerts to incident response, reporting, and research import/experiment workflows. They are product contracts, not claims that a production device, emergency response service, or real participant study has been validated.

Automated acceptance uses synthetic role-scoped identities and local mock data. It must not collect participant information, expose credentials, or imply that a notification was delivered remotely until an acknowledgement exists. Real participant sessions, physical device acceptance, scientific validation, and regulatory authorization remain separate gates.

## Worker — setup, status, local alert, and SOS

1. The worker receives an assigned helmet and the approved onboarding route. The app identifies the device and presents only the assigned-device context.
2. The worker selects or confirms the supported device profile. The app validates profile compatibility before offering the next step; it must not silently flash an incompatible image.
3. The worker pairs through a supported transport and sees explicit progress, connection state, and actionable recovery when pairing fails.
4. The app checks available readiness signals (device identity, firmware/profile compatibility, sensor availability, battery and time state) and presents healthy, degraded, or unavailable states with freshness.
5. The worker views local status and alerts. An alert is presented with its source and uncertainty; acknowledgement does not imply that a responder has received it.
6. If help is needed, the worker creates an SOS request. The app shows whether it is queued locally, sent, and acknowledged. Offline SOS remains visibly pending until delivery is confirmed.

**Failure and recovery:** Wrong profile or firmware compatibility failure blocks the unsafe next step and offers profile correction; pairing/connection failure preserves progress and offers retry; missing sensor/battery/time readiness is shown as degraded rather than healthy; network loss queues SOS and reports pending delivery. The worker can retry or request support without seeing another worker's records.

## Responder — assignment, acknowledgement, route, and closeout

1. A responder receives an assignment through the authorized incident queue and opens the minimum incident summary needed to act.
2. The responder acknowledges or declines the assignment; the transition is attributed and the current assignment version is visible.
3. The responder reviews the permitted location/context and chooses an available route. Unavailable location or routing data is clearly identified rather than fabricated.
4. The responder records arrival and response progress, adding only necessary operational notes.
5. The responder closes the assigned incident with a structured outcome. The app shows whether the closeout is synchronized and accepted by the service.

**Failure and recovery:** Duplicate or stale assignments are identified by their version and status; offline actions are queued with local timestamps and reconciled against the server version; route/location unavailability is surfaced with a safe fallback; a conflicting closeout is not silently overwritten. A responder cannot browse unassigned incidents or research datasets.

## Safety Manager — live view, alert review, and reporting

1. The manager selects an authorized site/team scope and opens the live operational view.
2. The dashboard displays device state, alert state, and data freshness separately; stale or missing telemetry is never represented as healthy.
3. The manager opens an alert, reviews its source, timeline, acknowledgement state, and known uncertainty.
4. The manager coordinates an assignment using the existing authorized workflow and can see whether the assignment was acknowledged.
5. The manager generates a scoped operational report with provenance, time range, and export authorization recorded.

**Failure and recovery:** Stale telemetry receives an explicit stale indicator and is excluded from current-health claims; false/duplicate alerts can be annotated and reviewed without erasing history; site-scope mismatch or export denial fails closed with a useful message; incomplete data is called out in reports rather than silently omitted.

## Researcher — import, experiment, and provenance

1. The researcher creates or selects a research workspace and verifies dataset rights, permitted purpose, and provenance before import.
2. The researcher imports a dataset through the supported local/mock pipeline. Schema, timestamps, units, and required metadata are validated before the dataset is admitted.
3. Invalid or incomplete records are reported with row/field-level reasons and quarantined; original input and its digest remain traceable.
4. The researcher creates an experiment using a versioned dataset and records parameters, code/config revision, and evaluation protocol.
5. The researcher runs the experiment and receives a reproducible result record that links outputs to the exact input and configuration revisions.
6. The researcher exports only the approved, privacy-minimized result package with its provenance and rights boundary.

**Failure and recovery:** Missing rights blocks import; schema or timestamp errors are reported without silently coercing data; interrupted imports can resume idempotently; provenance mismatch blocks experiment publication; missing direct-identifier removal or unapproved human-subject data blocks export. A researcher has no device-control or responder-assignment capability.

## Cross-journey contracts

- **Fail closed:** Authorization, scope, data-rights, and compatibility checks deny access or unsafe transitions when evidence is missing.
- **Visible state:** Distinguish local, queued, sent, acknowledged, synchronized, stale, degraded, and unavailable states.
- **Recovery:** Preserve user progress and audit history; never claim delivery, synchronization, or closeout without a confirming acknowledgement.
- **Least privilege:** Each persona sees only the minimum data for its task. Planned roles and permissions remain explicitly planned until implemented and tested.
- **Privacy:** Synthetic test data only; minimize identifiers and avoid credentials, secrets, and unrestricted health/research histories.
- **Evidence:** Passing these tests validates journey contracts and software fixtures only. It does not validate real users, physical sensors, clinical thresholds, emergency response performance, or regulatory compliance.

## Traceability

| Journey | Primary implementation Issue | Related consumer |
|---|---:|---:|
| Worker setup/status/alerts/SOS | #965 | #950 |
| Responder assignment/response/closeout | #949 | #950 |
| Safety Manager live view/alerts/reporting | #957 | #950 |
| Researcher import/experiment/provenance | #1002 | #950 |

The canonical acceptance data is in `journey-matrix.json`; tests enforce the required journey coverage and the privacy/permission/failure-recovery fields.
