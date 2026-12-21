# Firmware build artifacts and provenance

## Scope

The firmware matrix produces reproducible, profile-specific compile artifacts for the repository's two currently defined software targets:

| Profile | Manifest | Toolchain | Target | Build result |
|---|---|---:|---|---|
| `renode-nrf52840-dk-simulator` | `firmware/Cargo.toml` | Rust 1.88.0 | `thumbv7em-none-eabihf` | simulator firmware binary |
| `stm32u585ci-compile-only` | `crates/helmet-bsp-second-vendor/Cargo.toml` | Rust 1.88.0 | `thumbv8m.main-none-eabihf` | compile-only BSP library |

The matrix is explicit and fail-closed. It binds each profile source, manifest, Cargo.lock, toolchain, target triple, feature set, and driver selection. Unsupported or incomplete profile combinations fail before compilation. The current profiles declare no installed sensor devices and no selected drivers.

## Running the matrix

The workflow is manually dispatched from the default `main` branch and requires the exact current `main` commit SHA:

1. Open Actions → `firmware-matrix` → Run workflow.
2. Supply the full 40-character SHA of the current `main` commit.
3. The planning job validates that SHA and emits a deterministic profile matrix.
4. Each profile is built with its own pinned toolchain, target and lockfile.
5. The build job emits an SPDX 2.3 Cargo dependency SBOM, a profile-bound build manifest, the compiled artifact, and a THIRD_PARTY_NOTICES bundle. Declared Cargo license_file entries and conventional upstream LICENSE/COPYING/NOTICE files that exist are copied with SHA-256 records; the project MPL license and license map are included.
6. Grype scans each firmware SBOM with a pinned tool version and an issue-backed exception policy. GitHub build-provenance attestations are generated for non-PR bundles; the workflow artifact name includes both profile ID and exact source SHA.

The equivalent local planning command is:

```sh
python3 tools/firmware_matrix.py plan --repo-root . --source-sha "$(git rev-parse HEAD)"
```

A profile build additionally requires its pinned Rust toolchain and target to be installed:

```sh
python3 tools/firmware_matrix.py build --repo-root . \\
  --profile-id renode-nrf52840-dk-simulator \\
  --source-sha "$(git rev-parse HEAD)" \\
  --output-dir dist/renode-nrf52840-dk-simulator
python3 tools/firmware_matrix.py verify --manifest dist/renode-nrf52840-dk-simulator/build-manifest.json
```

## Provenance contract

Every `build-manifest.json` binds:

- repository and exact source commit SHA;
- profile ID, profile source path and source SHA-256;
- canonical build-configuration SHA-256;
- manifest path and Cargo.lock SHA-256;
- exact Rust toolchain, target triple, Cargo features and locked build command;
- SPDX SBOM path and SHA-256;
- every produced artifact's path, byte size and SHA-256;
- workflow run identity when built by GitHub Actions;
- explicit verification boundaries.

The SBOM is generated from locked `cargo metadata` and records package identities, declared licenses, and dependency relationships. Unknown licenses remain `NOASSERTION`; the generator does not infer a license.

## Storage and trust boundaries

GitHub Actions artifacts are temporary transfer objects and expire after the configured 30-day retention period. They are not a permanent archive or an immutable release repository. Their content-addressed names, checksums, and GitHub build-provenance attestations make the retrieved bytes verifiable against the recorded source and build identity. Long-term publication or release retention requires a separately reviewed release decision and is not performed by this workflow.

The manifest deliberately records `physical_status: UNVERIFIED`, no installed devices, no selected drivers, and `physical_acceptance: not_claimed`. A successful simulator or compile-only build does not prove a physical board, installed sensor, electrical compatibility, calibration, HIL, safety, clinical validity, or production readiness. It does not promote a candidate profile to physically supported status.

## Verification

The unit tests cover deterministic matrix generation, exact profile and lockfile binding, SPDX dependency relationships, artifact hashing, manifest tamper detection, and the non-claim of physical support. The repository's exact-head T1 suite remains mandatory for PR integration; this workflow is an explicit build-artifact workflow, not a replacement for T1, HIL, or M5 evidence.
