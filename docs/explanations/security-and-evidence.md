# Security and evidence boundaries

The default product is local-first. The published container binds the Dashboard and central HTTPS service to loopback, uses a persistent data volume, generates local credentials and a local CA on first start, and does not require a cloud account for the synthetic demo.

## Credentials and transport

- Treat the first-run credentials file and every bearer token as secrets. Do not commit them or paste tokens into source, profiles, URLs, Issues, Pull Requests, logs, or documentation.
- The Dashboard keeps entered bearer credentials in page memory rather than browser storage.
- Central live streaming uses the local HTTPS service and its generated CA. Trust the CA only on the intended local host/browser.
- Same-origin policy, CSRF checks for session operators, security headers, and the responder Content Security Policy limit browser access.
- Do not expose loopback-bound ports on a public interface without a separate reviewed deployment design.

See the [pull-and-run guide](../deployment/pull-and-run.md), [threat model](../security/threat-model.md), [hardware profile threat model](../security/hardware-profile-threat-model.md), and [data lifecycle](../privacy/data-lifecycle.md).

## Evidence ladder

The repository deliberately distinguishes:

1. Schema validation — the payload has the declared shape.
2. Host tests and conformance — software behavior passes the exercised test contract.
3. Target build — the exact declared firmware target compiles.
4. Simulator — a bounded synthetic model executes for its declared subset.
5. physical HIL — an identified physical assembly passes a reviewed procedure with recorded instruments and artifacts.
6. Calibration, safety, clinical and regulatory evidence — separate claims with their own methods and acceptance authorities.

A higher-sounding label must never be inferred from a lower level. A profile marked TARGET_BUILD_VERIFIED is not physically supported. A Renode model is not a physical board. A synthetic fall, PPG, GNSS, environmental or gas event is not a real measurement, detector result, clinical outcome, or exposure assessment. Simulator runs declare SOFTWARE_SIMULATION_ONLY and activation_allowed false.

## Activation and human data

The Dashboard activation route is intentionally unavailable. Profile creation, compatibility preview, target compilation, and simulator execution cannot flash firmware or activate a physical device.

The synthetic demo and simulator fixtures are non-human. Do not add patient, worker, personal-identifying, credential, or raw human-subject sensor data to repository fixtures. Follow the documented data-lifecycle, retention, access, and deletion controls for any future data-bearing workflow.

These boundaries are product constraints, not optional disclaimers. See the [system architecture](system-architecture.md), [hardware support reference](../reference/hardware-profiles.md), and [board support catalog](../firmware/board-catalog.md).