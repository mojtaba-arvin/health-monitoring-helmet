# Central resilience primitives

These classes are reusable service-layer controls for Central-owned work. They do not replace the durable Central outbox or change its event contract.

## Composition

- Construct a `CircuitBreaker` per downstream dependency and workload class. Supply explicit failure threshold, reset timeout, half-open success threshold, and probe concurrency.
- Use one `Bulkhead` for the service, with separate critical and non-critical limits. Construct a `ResilienceExecutor` per workload class and give each executor its own breaker.
- Configure `RetryPolicy` explicitly. `max_attempts` includes the first call; only exceptions accepted by the caller's `retryable` predicate are retried. Inject the jitter source and sleeper so production policy and tests remain deterministic and auditable.
- Persist an event in the durable Central outbox before adding it to `BoundedPriorityQueue`. Acknowledge the durable row only after successful processing; on transient failure, retry the claimed item without releasing its source order.

## Queue contract

- `max_items` bounds pending plus in-flight work. `critical_reserve` is unavailable to non-critical admission.
- Critical source-head items are selected before non-critical source heads across different sources. An earlier item from the same source is never bypassed, even if a later item is critical.
- Event IDs are idempotent while active and within the bounded recent-completion cache. Conflicting reuse is rejected. The durable outbox remains authoritative for indefinite event-ID deduplication and source-sequence high-water marks across process restarts.
- `restore` atomically rebuilds an empty scheduling view from durable pending/leased rows. It is not a persistence mechanism.

No production capacities, retry delays, breaker thresholds, SLOs, or safety guarantees are supplied by these primitives. Callers must provide approved configuration; tests use synthetic values only.
