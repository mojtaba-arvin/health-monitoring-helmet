# M3 end-to-end software verification

The M3 integration test consumes the accepted M2 Renode implementation-verification report as a pinned source fixture, validates its boot/vector/PC/counter assertions, then sends only bounded synthetic operational-state events through the gateway HTTP API and reads them through the dashboard's same-origin WSGI application.

The test covers current, stale, fault, replayed, unavailable-on-failure UI semantics, and rejection of raw physiological payload fields. It does not launch a new Renode instance, use physical hardware, process human data, or establish physiological, clinical, safety, or production performance.

## Simulated worker incident to Responder PWA

Run the deterministic Stage 7 flow with:

```bash
python -m unittest discover -s tests/e2e -p 'test_simulated_worker_incident.py' -v
```

The scenario composes the real Gateway, Central and Dashboard WSGI applications locally. A synthetic, non-human worker event enters through Gateway `POST /v1/events`, traverses the delivery outbox, and is committed through Central `POST /v1/events` before the incident is assigned and acknowledged in the Responder PWA.

The E2E transport calls the Central WSGI contract in-process with the registered test Gateway certificate fingerprint. TLS/mTLS transport behavior remains independently covered by `tests/test_gateway_https_transport.py`; the browser surface still uses a local HTTPS Central server and the local Dashboard server. No physical helmet, external provider, cloud service, or production credential is required.

Synthetic provenance is preserved as `source_class=synthetic` and `human_data=false` in Gateway/Central records and the Central incident history. The Responder PWA displays an explicit **SIMULATED** source label. A synthetic event without location data remains locationless; the test must not manufacture coordinates or a floor-zone.
