# Catalog-driven profile simulation wizard

## Purpose

The Dashboard wizard turns a reviewed catalog entry into a deterministic, software-only sensor stream. An operator selects a plain-language component profile; the native resolver binds the exact virtual profile revision to a statically linked mock adapter; the Dashboard renders the resulting frames and provenance.

The wizard does not activate hardware, probe buses, flash firmware, connect to external accounts, or produce physical/HIL acceptance evidence.

## User flow

1. Open `/profile-simulation` and provide the local operator token.
2. The Dashboard loads the reviewed `profiles/catalog.yaml` and displays each component's plain-language description, simulation preset, eligibility, and alternatives.
3. Select an admitted profile and run the simulation.
4. The native resolver checks the exact role, driver ID/version, interface, profile revision, and compatibility report against the built-in catalogs.
5. The simulation engine derives its seed and scenario ID from the exact profile SHA-256 and emits a bounded stream.
6. The result displays the mock binding, scenario, frames, and software-only evidence boundary.

Unsupported catalog entries remain visible. Their Run action is disabled and the UI presents the reason and any compatible alternatives. For example, the generic MAX30102 entry points to MAX86141; MPU6050 points to ICM42686.

## API contract

- `GET /v1/profile-simulation/catalog` returns the catalog version, exact source SHA-256, and component eligibility summaries.
- `GET /v1/profile-simulation/{component_id}/preview?catalog_sha256={sha256}` resolves and runs one selected catalog component.

The preview endpoint requires the exact catalog digest returned by the catalog endpoint. If the catalog changes between selection and execution, it returns `409 CATALOG_REVISION_STALE` with `invalidate_previous_result: true`; clients must discard the previous result and reload the catalog.

The native resolver request carries `profile_revision` separately from the hardware-profile document. The resolved mock binding must match the profile ID, revision, and SHA-256 exactly. The scenario seed and scenario ID are deterministically derived from that revision. The resolver owns the bounded default scenario (64 frames, 10,000 microseconds between frames); callers cannot inject arbitrary code or scenario IDs.

## Admission and evidence boundaries

The current device-bound wizard admits catalog components only when all of the following hold:

- The component has a reviewed, exact built-in driver ID and version.
- The role maps to a statically linked typed mock adapter.
- The catalog links an available simulation-only preset.
- The profile declares a supported I2C or SPI interface.
- The compatibility report permits startup for the exact virtual profile revision.

The admitted examples are MAX86141 PPG (role-level simulation), ICM42686 IMU (role-level simulation), and BME280 environmental samples (device-fixture-only scope). These are not claims of physical support. The BME280 fixture preserves the register-fixture boundary; it does not establish a physical BME280 assembly.

Every result is explicitly software simulation. Mock bindings always carry `physical_hil_eligible: false`; the Dashboard reports `physical_support: NOT_ESTABLISHED` and `hardware_activation: NOT_PERFORMED`. Unsupported drivers, roles, interfaces, or compatibility states fail closed and return alternative guidance rather than falling back to arbitrary code or a guessed adapter.

## Revision and trust model

- The catalog digest is computed from the exact catalog source bytes.
- The virtual profile digest is computed from canonical JSON.
- The native resolver receives the explicit profile revision and digest.
- The mock adapter binding and scenario are tied to that same profile identity.
- A catalog digest mismatch invalidates prior UI results before another preview can run.
- Catalog entrypoints are descriptive metadata only; runtime dispatch is allowlisted and does not dynamically import or execute catalog-provided code.

## Verification

The implementation is covered by:

- Rust native resolver tests for exact revision-bound adapter resolution and fail-closed unsupported roles/drivers.
- Python tests for catalog admission, alternatives, virtual profile construction, stale catalog rejection, and API response provenance.
- Browser E2E coverage for no-code catalog selection, resolved PPG stream rendering, unsupported-profile guidance, and stale-result invalidation.

Run the relevant checks with:

```sh
cargo test -p helmet-py --locked
python -m unittest tests.test_profile_simulation_wizard -v
cargo build -p helmet-py --locked
python -m unittest discover -s tests/e2e -p 'test_profile_simulation_wizard.py' -v
```
