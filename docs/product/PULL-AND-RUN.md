# Pull-and-run product contract

**Status:** Proposed productization contract, tracked by [Issue #769](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/769).

## Product promise

The distributable product is a versioned OCI image. A user with Docker (or a compatible OCI runtime) pulls the image and starts it. The image is the complete, runnable software product—not a thin wrapper around source code.

After the pull, normal startup and operation MUST NOT install OS or language packages; compile Rust, Python extensions, frontend assets, drivers, or other components; download models, profiles, plugins, firmware, assets, or dependencies; require a source checkout, compiler, package manager, Rust toolchain, Python environment, or just on the host; or ask the operator to write or modify software to connect a supported device.

The only permitted startup mutations are bounded, local, deterministic initialization and versioned data migrations. They must be restart-safe, observable, and must not require network access.

## Runtime composition

The published image MUST contain and start the complete operator-facing software path:
- Gateway API and durable local store;
- Dashboard and all static assets;
- the exact native Rust resolver binary required by profile and driver workflows;
- built-in versioned profile/driver catalog and its signed or digest-pinned metadata;
- database schema and migration runner;
- deterministic synthetic demo source and fixtures;
- health/readiness probes, diagnostics, and lifecycle commands;
- every runtime library and language dependency.

The OCI image must not delegate runtime compilation or dependency installation to an entrypoint. Build-time stages may compile and assemble artifacts; the final image must contain only required runtime artifacts and their runtime libraries.

The container runs as a non-root user, uses an explicit writable data directory and named volume, handles SIGTERM, and exposes documented health/readiness semantics. Secrets are generated/provisioned securely at first run or supplied explicitly; production credentials are never baked into the image. Defaults bind to loopback unless the operator explicitly configures a reviewed network exposure mode.

## First-run experience

The happy path is intentionally short:

1. Pull a pinned release image.
2. Start the container with one documented command (or the equivalent Compose file) and a persistent named volume.
3. Open the local Dashboard.
4. Complete any secure first-run credential bootstrap.
5. Enter Demo Mode and inspect the live synthetic session, events, faults, history, replay, and diagnostics.
6. Stop or restart the container; persisted configuration and accepted records remain available.

The first-run UI must explain its own readiness, initial configuration, and next action. A user should not need the developer README to operate the demo.

Updates use a new immutable image tag/digest while retaining the persistent data volume. The Dashboard now surfaces diagnostics, logs, backup, restore, reset, update and uninstall instructions in English and Persian; the complete command reference is `docs/product/OPERATIONS.md`. The PR image pipeline scans OS and library vulnerabilities with Trivy before smoke acceptance; CRITICAL and fixable HIGH findings block, while unfixed HIGH findings require a short-lived issue-backed exception. The JSON report is retained as a workflow artifact. Backup manifests record SQLite `user_version` values. Restore verifies file hashes and SQLite integrity, rejects any database schema newer than the running image supports, and runs supported migrations against staged copies before replacing live files. An unsupported legacy schema or failed migration leaves the existing volume unchanged. An image rollback must not silently downgrade an incompatible database schema.

## Demo Mode: software product acceptance without hardware

Demo Mode is a first-class product mode, not a mock screenshot or a separate toy implementation. It must traverse the same validated application path as normal software-originated telemetry and exercise:
- nominal synthetic session and device lifecycle;
- stale input, unavailable input, malformed input, and explicit fault states;
- recovery and state transitions;
- dashboard status, event history, replay, and diagnostics;
- deterministic repeatability from a fixed fixture/version/seed.

Every demo record and UI surface must be visibly labelled **SYNTHETIC DEMO DATA**. Do not invent realistic HR, SpO2, fall, or risk values and present them as measurements. The existing raw-count simulator is not a physiological model; until a validated synthetic physiology model is separately designed and tested, demo scenarios must remain operational/software-contract demonstrations, not clinical or sensor-performance demonstrations.

Demo Mode must work after the image has been pulled and the host network is disconnected. It must not depend on external datasets, cloud services, a registry lookup, or an external simulator.

## Hardware connection is configuration, never a development task

The complete software side must be ready before hardware is attached. For each device explicitly marked software-supported, the image includes:
- versioned profile and capability metadata;
- the required production driver/adapter binary or code;
- all runtime libraries and firmware-side protocol support applicable to the host product;
- conformance tests and diagnostics;
- compatibility rules and a precise operator-facing support record.

For a supported device, connection consists only of detection where possible, selecting an included profile, entering installation-specific configuration/calibration data through the product UI, and running built-in diagnostics. It must not trigger installation, compilation, code generation, driver authoring, plugin downloads, or an instruction to ask a developer.

For an unsupported device, the product fails closed and reports the exact missing capability/driver/profile/evidence and whether the device is unsupported, software-supported-but-physically-unverified, or physically accepted. It must never imply that an empty catalog or a host-tested adapter means plug-and-play support.

A software release may be complete and usable in Demo Mode while physical support remains unverified. Physical/electrical compatibility, calibration, target behavior, HIL, safety and regulatory claims remain separate evidence gates. This productization contract does not waive M4 or M5 acceptance.

## Support-state vocabulary

The operator-facing matrix MUST keep these dimensions separate:

| Dimension | Meaning |
|---|---|
| Software implementation | Required protocol, adapter, driver, resolver, and diagnostics exist in source |
| Image inclusion | Exact compatible artifacts and metadata are present in this image digest |
| Host conformance | Software tests pass for the declared host contract |
| Target build | Required firmware/target artifacts build for the declared target |
| Physical acceptance | Exact assembly/profile passed required electrical, calibration, power, and HIL evidence |
| Product status | Available in Demo Mode, software-supported, physically verified, or unsupported |

No state may be inferred from another. In particular, image inclusion and host conformance do not imply physical acceptance.

## OCI publication and supply-chain requirements

- Publish immutable semver tags and a stable channel that points to a tested digest; never use a mutable tag as the only release identifier.
- Generate an SBOM for the final image and publish provenance bound to the source commit and image digest.
- Scan the final image and enforce an explicit vulnerability policy.
- Record architecture/platform support and image digest in release metadata.
- CI must test the actual published image, not merely the Docker build stage.
- A clean-host acceptance job must pull the image, start it with only Docker/OCI runtime available, wait for readiness, exercise Demo Mode, restart with the same volume, and verify recovery.
- A post-pull network-denial test must prove that startup and Demo Mode do not fetch dependencies or assets.
- Verify non-root runtime, read-only root filesystem where practical, bounded writable paths, graceful shutdown, and secret non-disclosure.

## Release gate

A release is not "pull-and-run" until all of the following pass against its exact image digest:
- clean-host pull and startup;
- ready Dashboard and Gateway;
- no runtime package installation, compilation, or outbound dependency fetch;
- offline Demo Mode end-to-end acceptance;
- persistent-volume restart and migration/rollback checks;
- supported/unsupported hardware UX contract tests;
- image security, SBOM, provenance, and architecture metadata.

## Current implementation boundary

The container implementation adds a non-root OCI runtime, first-run local credentials, persistent data, the compiled native resolver, preinstalled trace dependencies, and a deterministic synthetic demo session. The container acceptance workflow must verify the exact image with networking disabled and after a persistent-volume restart.

The built-in production Driver Catalog remains intentionally empty, and the firmware platform descriptor is the Renode simulator profile with zero sensor descriptors. No real sensor/board combination is currently plug-and-play supported. This is a deliberate fail-closed state, not a claim that hardware drivers are complete. Hardware software packages must be selected, implemented, versioned, included in the image, and tested before any device is labelled software-supported. Physical HIL and scientific M4/M5 gates remain independent.
