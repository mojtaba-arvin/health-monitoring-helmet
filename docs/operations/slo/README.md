# Service-level indicators and error-budget policy

**Status:** software measurement contract implemented; numeric objectives and production SLO claims remain unratified.  
**Tracking:** [Issue #1034](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/1034).  
**Requirements source:** [NFR-01](../../requirements/requirements.yaml) and [Engineering specification](../../spec/ENGINEERING.md).

This policy defines what must be measured and how an error budget is calculated after an objective is ratified. It does not claim that production telemetry, external notification delivery, physical alert output, or a staffed operational service is currently available.

## Objective governance

Every SLO has an indicator, numerator/denominator semantics, UTC measurement-window contract, and named measurement source. The window is a caller-supplied half-open UTC interval [start,end). A fixed rolling duration and all availability percentages remain unset until supported by measurements and an accepted ADR.

The only numeric candidates carried forward from the existing requirements register are:

| Indicator | Existing proposal | Current state |
|---|---:|---|
| Local impact-to-alert latency | 200 ms | Proposed by NFR-01; not approved or enforceable |
| Gateway alert latency | 2 s | Proposed by NFR-01; not approved or enforceable |

No availability percentage, notification-delivery target, stream-loss target, durability target, or rolling-window duration is invented here. Proposed values are displayed as proposals and are never passed to the budget evaluator. The evaluator accepts only a RATIFIED, binding ratio objective with a target strictly between zero and one.

## SLI catalog

The executable catalog is observability.slo.SLO_CATALOG.

| SLI | Good outcome | Eligible population | Measurement source |
|---|---|---|---|
| Local ingest availability | Gateway accepts and commits the ingress event | All eligible local ingress attempts | Gateway admission/commit outcomes |
| Critical-alert availability | Device-local critical alert transition is emitted | All eligible local critical-alert inputs | Device/Worker App local alert transition receipts |
| Notification delivery | Provider confirms delivery | Eligible notification intents for a configured provider | Central outbox plus provider delivery receipts |
| Streaming availability | Intended client receives the published frame | Eligible published stream frames | Central publish plus client receipt counters |
| Data durability | Acknowledged write is durable and passes read-back/recovery verification | Eligible acknowledged writes | Gateway/Central commit and recovery receipts |
| Central service availability | Central health probe succeeds | All scheduled Central probes | Timestamped Central API readiness probes |
| Dashboard availability | Dashboard health probe succeeds | All scheduled Dashboard probes | Timestamped Dashboard route/asset smoke probes |
| Local alert latency | Local input-to-alert transition elapsed time | One eligible local alert transition | Monotonic device/local-alert timestamps |
| Gateway alert latency | Gateway receipt-to-publication elapsed time | One eligible Gateway alert publication | Gateway/Central stage timestamps |

Critical-alert availability and Dashboard availability are separate SLOs with separate numerators, denominators, and measurement sources. Remote notification delivery is also separate: adapter acceptance is not provider delivery, and provider delivery is not responder acknowledgement.

## Measurement and evidence contract

Each observation contains only aggregate counts and:
- window_start_utc and window_end_utc, defining a positive UTC interval;
- source_class (synthetic, non_human_bench, or live);
- the exact measurement source;
- an evidence maturity state and optional sanitized evidence reference.

Do not mix source classes in one observation. Synthetic and non-human benchmark results remain software evidence; they cannot be promoted to live, physical, clinical, safety, or field evidence. Do not include event IDs, device/tenant/site/user identifiers, raw sensor samples, health values, credentials, or provider exception payloads.

Current instrumentation has known limits:
- MetricsRegistry.record_ingest counts accepted ingests but does not yet expose the complete eligible-attempt denominator.
- Stage-latency histograms represent observed successful trace stages; they do not prove stream availability or count missing deliveries.
- Outbox depth is a queue gauge, not a durable-write denominator or provider-delivery receipt.
- Alert feedback is not proof of local alert output or human acknowledgement.
- The bundled fake notification adapter is a deterministic fixture; no external delivery provider is configured.
- The local synthetic monitor is tracked separately; until probe results are attached, Central and Dashboard availability remain unverified. Dedicated health endpoints are not currently exposed.

Missing denominators or evidence are reported as UNVERIFIED, not as zero failures or 100% availability.

## Error-budget arithmetic

For a ratified availability objective:
- eligible = good + bad
- allowed_bad = eligible × (1 − target)
- observed_error_rate = bad / eligible
- budget_burn_ratio = observed_error_rate / (1 − target)
- remaining_budget_ratio = max(0, 1 − budget_burn_ratio)

A burn ratio at or above 1 means the declared budget is exhausted for that supplied window. The calculation is deterministic for the same recorded counts and ratified target. It is not run for proposed/unratified objectives, missing denominators, unverified live evidence, or synthetic data presented as live.

## Local error-budget dashboard

observability.slo.render_error_budget_dashboard() renders an aggregate Markdown report. Each row displays the indicator, objective state, observation window, recorded counts, budget result, evidence reference, and an explicit UNVERIFIED or PROPOSED — NOT BINDING state where applicable.

The report is an operator-facing local summary, not an external monitoring service. It does not page responders, change alert thresholds, enforce CI gates, or claim production SLO attainment.

## Acceptance boundary

Passing the software tests establishes the catalog, arithmetic, evidence-state handling, and privacy boundary. It does not establish live service availability, physical alarm performance, notification-provider delivery, RPO/RTO, regulatory compliance, or safety effectiveness. Numeric objectives require a measurement-backed ADR before they can become binding.
