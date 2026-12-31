# Bounded synthetic load and soak validation

The file eval/load/profile.json is the versioned workload source of truth. It fixes the randomization seed, synthetic device population, concurrency, retry bounds, event cap, and maximum run duration. The ci profile is short and deterministic enough for automated tests; the soak profile is bounded to 24 hours and one million events.

## Run locally

Start a local instance using the repository's normal Compose workflow, then provide a local device token without putting it in the command line or repository:

    export DEVICE_TOKEN='[local device token]'
    python3 -m eval.load.runner --profile ci --base-url http://127.0.0.1:8765 --output /tmp/helmet-load-ci.json

For a longer local soak, change the profile to soak. The runner refuses non-loopback endpoints. It retries only transient transport/server responses, reusing the same deterministic event ID, and accepts an event only after the API returns durable-commit.

## Evidence contract

A completed report records the profile digest, exact source SHA, seed, runtime environment, committed-event count, attempts/retries, memory samples, latency samples, and queue depth/wait samples when the API exposes them. A failed or timed-out run does not produce a successful report. A NOT_RUN report has no metrics and cannot support a benchmark or capacity claim.

All generated events are synthetic and explicitly set human_data=false. This harness validates software behavior and local service stability only. It does not establish hardware capacity, production SLOs, physiological accuracy, safety, clinical performance, or certification. The 24-hour profile is a bounded test definition; it is not evidence that a 24-hour run has occurred.
