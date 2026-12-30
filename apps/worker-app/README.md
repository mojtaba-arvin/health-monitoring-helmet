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

The app starts in **Demo mode** with deterministic synthetic data. Pairing is simulated, alerts are acknowledged locally, the SOS action is explicitly **not sent**, and privacy consent/erasure flows are simulated in memory only. No Bluetooth, location, push/SMS provider, health-data source, or external account is contacted.

The worker-specific API routes and worker principal are implemented by #1167. The app does not reuse operator or responder credentials and never calls operator-only endpoints. Live API integration stays disabled in the default `main.dart` composition. A live deployment must explicitly inject the existing worker-authenticated `WorkerApiClient` and worker session provider.

`WorkerApiClient` accepts only same-origin `/v1/` paths, requires an injected worker access-token provider, sends a Bearer token, and never logs or persists the token or request/response payload. `WorkerApiRepository` maps worker status, alerts, support requests, and legacy privacy preferences through the routes defined in #1167; it also consumes the worker-scoped privacy summary, versioned consent/revocation, and data-erasure request/read-back routes from #1543. The Worker app can request privacy-operator review but cannot delete operational data. `WorkerDevicePairingController` obtains the worker ID and single assigned `device_id` from authenticated `/v1/worker/me` and `/v1/worker/device` responses, compares BLE identity with that assignment, and uses the same server-derived context for the authenticated HTTP fallback. API v1 has no worker-scoped WebSocket route, so the app does not substitute an operator/responder stream. The default Demo repository still makes no network requests.

## Features

- **Status:** assigned-device status and freshness wording without physiological or clinical interpretation.
- **Alerts:** synthetic alerts with local acknowledgement only.
- **SOS:** a demo support request action that states clearly that no responder was notified.
- **Pairing:** deterministic simulated BLE, nonsecret assigned-device identity persistence, accessible connection states, and authenticated Worker API HTTP fallback. No native BLE adapter or physical-device acceptance is claimed.
- **Privacy:** server-derived one-site/one-device visibility, explicit Gateway/Central recipients, alert-only and human-data policy state, versioned optional-diagnostics consent with revocation, and a worker-scoped erasure request that remains pending privacy-operator review. A consent receipt does not override alert-only policy or enable raw-data transmission. Demo mode makes no network request and stores simulated choices in memory only.

The worker permission policy is separate from the Responder app and grants only four worker capabilities: view assigned-device status, acknowledge a local status, request support, and manage the worker's own privacy preferences. It does not grant responder assignment, incident closeout, fleet, or operator administration permissions.


## Worker privacy API mapping

The live `WorkerApiRepository` uses only worker-scoped routes:

| Operation | Route | Effect |
|---|---|---|
| Read privacy scope and recipients | `GET /v1/worker/privacy-summary` | Server-derived role, site/device/incident scope, data recipients, and policy flags |
| Read consent receipts | `GET /v1/worker/privacy-consents` | Lists the authenticated worker's consent receipts |
| Record optional diagnostics choice | `POST /v1/worker/privacy-consents` | Creates or reuses a versioned, purpose/scope/recipient-bounded receipt |
| Revoke a receipt | `POST /v1/worker/privacy-consents/{consent_id}/revocation` | Revokes only the worker's own consent |
| Request data erasure review | `POST /v1/worker/data-rights/erasure-requests` | Uses an idempotency key and creates a pending review request |
| Read an erasure request | `GET /v1/worker/data-rights/erasure-requests/{request_id}` | Reads back the worker-scoped request status |

The client never supplies a worker, site, device, or incident identifier to widen its scope. It has no direct deletion route. The erasure endpoint is a request for privacy-operator review, not a deletion command. Alert-only policy is authoritative: a consent receipt cannot enable raw human-data or optional-diagnostics transmission when the server reports that policy as blocked.
