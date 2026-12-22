# Helmet Worker app

A separate Flutter application for the worker/helmet user. It is intentionally not the Responder operations app: it has no mission queue, responder assignment, incident dispatch, or fleet-wide navigation.

## Run locally

Requires Flutter **3.44.0** (pinned in `pubspec.yaml`).

```sh
cd apps/worker-app
flutter create --platforms=android,ios --org com.mojtabaarvin --project-name workerapp .
flutter pub get
flutter test
flutter run
```

The first `flutter create` command generates the native Android and iOS runner projects. Android builds can run from Linux, Windows, or macOS. An iOS simulator/device build requires macOS and Xcode; CI verifies the iOS simulator target on a macOS runner. The Android CI job publishes a seven-day debug APK artifact for review.

## Current execution mode and security boundary

The app starts in **Demo mode** with deterministic synthetic data. Pairing is simulated, alerts are acknowledged locally, the SOS action is explicitly **not sent**, and privacy preferences are held in memory only. No Bluetooth, location, push/SMS provider, health-data source, or external account is contacted.

The current Gateway authorization and Central incident contracts define device, operator, privacy-operator, identity-admin, and responder scopes; they do **not** yet define a worker principal or worker-specific API routes. The app therefore does not reuse operator or responder credentials and does not call operator-only endpoints. Live API integration stays disabled until a worker-scoped server contract is available (tracked by #1167).

`WorkerApiClient` is the versioned authenticated transport boundary for that future integration. `WorkerApiRepository` maps worker status, alerts, support requests, and privacy preferences through injected route definitions; no worker route is assumed to exist before #1167 defines the server contract. It accepts only same-origin `/v1/` paths, requires an injected worker access-token provider, sends a Bearer token, and never logs or persists the token or request/response payload. The default Demo repository does not instantiate a token provider or make network requests.

## Features

- **Status:** assigned-device status and freshness wording without physiological or clinical interpretation.
- **Alerts:** synthetic alerts with local acknowledgement only.
- **SOS:** a demo support request action that states clearly that no responder was notified.
- **Pairing:** a simulated pairing path; no BLE permission or hardware operation is requested.
- **Privacy:** optional diagnostics sharing defaults off; the demo preference is in-memory only.

The worker permission policy is separate from the Responder app and grants only the planned worker capabilities: view assigned-device status, acknowledge a local status, and request support. It does not grant responder assignment, incident closeout, fleet, or operator administration permissions.
