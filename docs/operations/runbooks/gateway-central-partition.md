# Gateway/Central network partition

## Detection

The Gateway delivery engine reports retry_scheduled, Central health checks fail, or the network path is unavailable. The durable Gateway outbox must retain the original event IDs and ordering. A network acknowledgement is not a durable application commit.

## Triage

Check local service health and recent logs without dumping event payloads:

    docker compose ps
    docker compose logs --tail=100 helmet
    curl -fsS http://127.0.0.1:8765/healthz

Separate DNS/TLS/connectivity failure from Central database failure. Record first-observed and last-success timestamps, retry state, queue/backpressure metrics, and affected site scope. Do not label a device offline solely because a remote socket is unavailable.

## Safe action

Keep the Gateway store-and-forward path running within its configured bounds. Do not delete pending rows, regenerate event IDs, reset sequence counters, or repeatedly restart services to force delivery. Do not claim exactly-once transport; the application uses stable event identity and durable acknowledgement semantics.

## Recovery

Restore the approved network route and Central service health. Allow the existing bounded retry schedule to deliver the original pending events. If retries remain exhausted, follow the documented operator replay/quarantine procedure; never submit a new logical event to replace an unacknowledged one.

## Validation

Require durable-commit acknowledgement, zero unexpected pending items, preserved per-device ordering, and successful replay/read-back at Central. Run:

    python -m unittest discover -s tests -p test_chaos_recovery.py -v

The deterministic partition scenario proves software store-and-forward and recovery only; it is not evidence of production network availability or a delivery-time guarantee.
