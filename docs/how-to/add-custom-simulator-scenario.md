# Add a custom simulator scenario

The current scenario catalog is a closed, versioned contract. The five version-1 IDs are normal_shift, fall_event, low_spo2, gnss_loss, and gas_leak. The CLI does not accept an arbitrary JSON file or an unreviewed profile path.

## Run an existing profile with a custom replay seed

From the repository root:

    python -m sim.scenarios --profile normal_shift --version 1 --seed 42 > normal-shift.json
    python -m sim.scenarios --profile gnss_loss --version 1 --seed 314159 > gnss-loss.json

The seed changes the deterministic fixture stream. It does not change the scenario definition or turn synthetic output into physical evidence.

## Propose a new profile version

Do not edit sim/scenarios/profiles/v1.json in place. A versioned profile is immutable once consumed by tests or downstream evidence.

For a repository change:

1. Propose a new catalog version file, for example sim/scenarios/profiles/v2.json, with a new profile ID and version 2.
2. Preserve the fixed 600-second duration and declare each of ppg, imu, environment, gnss, and gas exactly once.
3. Define independent fixture clocks and bounded sensor parameters. Keep generator-only labels in ground_truth, never in observable sample payloads.
4. Set evidence_scope to SOFTWARE_SIMULATION_ONLY and activation_allowed to false.
5. Update the scenario JSON Schema, catalog loader/version selection, deterministic runner tests, and scenario documentation in the same change.
6. Validate the catalog, run the new profile twice with the same seed, and compare canonical output bytes. Also run the existing version-1 profiles to prove they did not change.
7. Open a scoped Issue and Pull Request that list every code, schema, fixture and test path owned by the change.

The current loader explicitly pins the version-1 file and its five expected IDs. The authoritative JSON Schema is `sim/scenarios/profile.schema.json`, and versioned catalog loading is implemented in `sim/scenarios/catalog.py`. Adding a v2 JSON file alone will not make it executable; the loader and tests must be updated deliberately.

## Review checklist

- IDs are stable, lowercase, and unique within a catalog version.
- Every sequence range is contiguous, bounded, and consistent with its fixture clock.
- Missing, stale, saturated, invalid and transport-fault states are preserved where applicable.
- Ground truth is separate from sensor observations.
- Seeds are stable and each sensor stream has an independent derived seed.
- Output is marked SIMULATED / synthetic and SOFTWARE_SIMULATION_ONLY.
- No profile can authorize activation or claim physical, clinical, safety, or calibration acceptance.

The authoritative schema, loader and runner are linked from the [scenario reference](../reference/simulator-scenarios.md).