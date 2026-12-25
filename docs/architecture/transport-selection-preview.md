# Profile transport selection preview

## Decision authority

The native Rust implementation in `helmet-transport::selector::select_transport` is the only selection authority. The dashboard does not rank providers in JavaScript or Python. `helmet-py select-transport-json` is a bounded JSON adapter around that function.

A saved profile is the source of compatibility truth. The top-level profile extension key is:

`org.health-monitoring-helmet.transport.v1`

Its version-1 shape is:

```json
{
  "schema_version": 1,
  "supported_transports": ["ble", "wifi"],
  "policy": {
    "version": 1,
    "priority": ["ble", "wifi", "lte", "lora"],
    "preference": "configured_order",
    "allow_degraded": true,
    "minimum_quality_percent": null,
    "minimum_confidence_percent": null,
    "minimum_bandwidth_kbps": null,
    "maximum_latency_ms": null,
    "required_payload_bytes": 32,
    "cost_scores": [4, 3, 2, 1],
    "power_scores": [1, 2, 3, 4]
  }
}
```

The supported list is authoritative. Missing, malformed, duplicate, or unknown values fail closed. An empty list produces store-and-forward; it does not imply support for any provider.

## Native JSON contract

The CLI reads one UTF-8 JSON object from standard input and writes one JSON object to standard output. Requests are limited to 64 KiB and responses to 32 KiB. Unknown fields, unsupported schema versions, duplicate priority entries, non-finite numbers, invalid bounds, and unknown transport identifiers are rejected.

The request contains:

- `schema_version: 1`
- `scope: "simulation"` (required; no physical scope is accepted)
- `mode: "auto" | "manual"`
- `requested_transport: null` for auto mode, or one explicit provider for manual mode
- `profile_compatibility`: copied from the saved profile extension
- `policy`: the exact versioned policy from that extension

Manual mode constrains the Rust policy to the requested provider. If that provider is unsupported or fails policy, the result is store-and-forward; another provider is never silently selected.

The response includes the selected provider (or null), stable reason code, quality and confidence estimates, latency and bandwidth estimates, rejected alternatives with stable reason codes, provider fixture status, policy version, and profile ID/revision/SHA-256 added by the server adapter.

## Authenticated preview API

`POST /v1/profiles/{profile_id}/transport-selection-preview`

The request body is exactly:

```json
{ "mode": "auto", "requested_transport": null }
```

or, for manual mode:

```json
{ "mode": "manual", "requested_transport": "ble" }
```

The endpoint requires the profile-view authorization scope and the normal session CSRF protections. It loads the immutable saved profile revision, extracts its transport extension, invokes the native selector, validates the response contract, and binds the result to the exact profile revision and digest.

The same reusable component lives under `dashboard/transport_setup/` and is available in Profile Builder and Advanced Device Diagnostics. Its auto-detect change notice is a polite live-region message localized in English and Persian. Diagnostics requires a separate profile-view token; the device-diagnostics token is not implicitly promoted to profile access.

## Evidence boundary

The current providers are deterministic software fixtures. Every provider status is labelled `SOFTWARE_SIMULATION_ONLY`. Results explicitly report:

- `physical_support: NOT_ESTABLISHED`
- `hardware_activation: NOT_PERFORMED`

No radio probe, device command, hardware activation, medical inference, or physical HIL acceptance is performed by this preview. Fixture metrics are arbitrary software-test inputs, not measured performance or transport specifications. They must never be presented as real radio measurements.
