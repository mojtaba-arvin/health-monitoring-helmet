# Local synthetic end-to-end probe

Run one bounded local probe:

```sh
python -m observability.synthetic_monitoring --max-samples 1
```

Run a bounded series with a custom interval and timeout:

```sh
python -m observability.synthetic_monitoring \
  --interval-seconds 15 \
  --timeout-seconds 3 \
  --max-samples 4 \
  --seed 19 \
  --output /tmp/helmet-synthetic-probe.json
```

The probe composes the repository's isolated local E2E scenario and checks these stages:

1. Generate a synthetic simulator event with `human_data=false`.
2. Submit it through the real in-process Gateway WSGI contract.
3. Deliver and verify durable Central ingestion and synthetic incident provenance.
4. Verify the loopback Dashboard serves the Responder surface.
5. Assign the synthetic incident to the local Responder principal and exercise only
   the `FakeNotificationAdapter`.

The report contains the exact checked-out Git SHA, bounded run configuration, UTC
timestamps, stage durations, and safe error codes. Event IDs, device identifiers,
access tokens, raw payloads, and exception text are not exported.

## Safety and execution limits

- The CLI is local-only and uses temporary SQLite stores, synthetic identities, and
  loopback HTTP. It does not connect to production services or cloud monitoring.
- Hardware is not required. The scenario must declare no external dependencies.
- The runner rejects non-synthetic events, human-data flags, and any notification
  adapter other than `FakeNotificationAdapter`; no real responder or emergency
  dispatch can be initiated.
- `--interval-seconds` is configurable from 1 to 3600; `--max-samples` is bounded
  from 1 to 100. The default is one sample, not an infinite daemon.
- This probe is software availability evidence only. It does not establish physical,
  clinical, safety, production, or human-subject performance.
