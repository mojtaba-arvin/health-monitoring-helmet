# سامانه ایمن‌نگر (Amin-Negar) — Occupational Safety Monitoring Platform

**A local-first occupational safety monitoring platform for industrial worksites.** Run the Operator Dashboard, exercise the Gateway API, inspect device and event state, replay deterministic demonstrations, and work with versioned hardware profiles—without physical sensor hardware.

This repository currently delivers a **software and engineering preview**, not a ready-to-wear monitoring device. The published application lets you explore and test software workflows first. Hardware selection, complete device integration, physical acceptance, physiological validation, and regulatory approval are separate work.

[Latest published release: v0.1.3](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/tag/v0.1.3) · OCI digest: `sha256:51f305c352c2767c4f90542d769f00248c7da5d6ceba69117eb506b8badb1af1` · [Software license](LICENSE) · [Documentation checks](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/workflows/ci-docs.yml)

## What is included today

The repository brings together several parts of the software platform:

| Part | What it is for |
|---|---|
| **Operator Dashboard** | A local browser interface for the interactive demo, device inventory, diagnostics, event history, telemetry inspection, hardware profiles, and trace import. |
| **Gateway API** | A local service for authenticated operational events, device state, ordered replay, and scoped operator actions. |
| **Central multi-site service** | A local TLS service for tenant/site-isolated Gateway ingestion, event replay, live SSE, and role-scoped incident workflows. |
| **Responder application** | An installable local PWA for assigned incidents, acknowledgement, status transitions, and offline conflict-aware actions. |
| **Local data store** | SQLite databases and imported trace data stored in the persistent application volume. |
| **Hardware profile tools** | Versioned profile drafts, declarative compatibility checks, and a native Rust resolver for exact hardware and driver metadata. |
| **Rust core and HAL** | Shared software contracts for sensor samples, device interfaces, timing, faults, and platform capabilities. |
| **Firmware and simulation workspaces** | A software-only firmware target and simulator workflows for testing selected software behavior without a physical board. |

The primary way to try the product is the published Docker image. You do not need Rust, Python, a compiler, sensor hardware, or a firmware toolchain on the host to run that image.

## Quick start

### Requirements

- Docker Engine or Docker Desktop.
- Docker Compose v2 (use the command docker compose, not the legacy docker-compose command).
- Network access to pull the published image from GitHub Container Registry (GHCR).

The published v0.1.3 application image targets **linux/amd64**. Other architectures are not advertised for this release.

### Pull and run without a source checkout

The published image includes the application, runtime, native resolver, static assets and synthetic demo. Run it directly with Docker:

```sh
docker volume create helmet-data
docker run -d --name health-monitoring-helmet --pull=always --restart unless-stopped \
  --publish 127.0.0.1:8765:8765 --publish 127.0.0.1:9443:9443 \
  --volume helmet-data:/data --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL \
  --security-opt no-new-privileges:true --cpus 2 --memory 1g \
  ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
```

Open **http://127.0.0.1:8765**. No source checkout, host compiler, Python installation or sensor hardware is required. See the [complete pull-and-run, backup, restore and update guide](docs/deployment/pull-and-run.md).

### Compose alternative

Clone the repository and start the Compose service:

```sh
git clone https://github.com/mojtaba-arvin/health-monitoring-helmet.git
cd health-monitoring-helmet

docker compose pull
docker compose up -d
docker compose ps
```

Open the Dashboard at:

**http://127.0.0.1:8765**

The Compose file publishes the Dashboard and central HTTPS API on 127.0.0.1 only, so the default installation is reachable from the local machine rather than exposed to your LAN. The container runs as a non-root user, uses a read-only root filesystem, drops Linux capabilities, and stores mutable application data in the named volume **helmet-data**.

The GHCR package is public, so Docker can pull the published image anonymously. No GitHub account, personal access token, or `docker login` is required.

If a pull fails, check network access to `ghcr.io`, the image tag, and the [package page](https://github.com/users/mojtaba-arvin/packages/container/health-monitoring-helmet). Do not add registry credentials to the Dashboard, a repository file, an Issue, or a Pull Request.

### Start the interactive demonstration

The first page is the operator overview. You do not need to create an account, connect a sensor, or enter an operator token to try the synthetic demonstration.

1. Open **http://127.0.0.1:8765**.
2. Select **Start interactive demo**.
3. Review the sample device state and event summary.
4. Select **Show event history** to inspect the ordered events.

The demonstration seeds five deterministic software events for the sample device named **demo-helmet-01**:

| Sequence | State | What it demonstrates |
|---:|---|---|
| 1 | current | A normal operational event. |
| 2 | stale | Data that is no longer fresh. |
| 3 | unavailable | An input or link is unavailable (link_lost). |
| 4 | fault | An explicit device fault (sensor_disconnected). |
| 5 | current | Recovery to a current state. |

These records are generated by the application. They are marked as synthetic and as containing no human data; they are not readings from a person, a sensor, or a physical helmet. The demo exercises the software event path and Dashboard behavior, not a physiological model.

### Verify that the service is running

```sh
docker compose ps
docker compose logs --tail=100 helmet
curl -fsS http://127.0.0.1:8765/healthz
```

The health endpoint is a local liveness and storage-integrity check. A successful response does not test a physical sensor or establish hardware support.

## Explore the Dashboard

The overview is the recommended starting point. The additional tools are available from the **Advanced tools** section of the Dashboard:

| Dashboard tool | What you can do |
|---|---|
| **Device inventory** | Inspect the tenant-scoped inventory and, with the appropriate local permissions, perform supported inventory operations. |
| **Hardware profiles** | Create, import, export, and review immutable profile drafts. Run declarative compatibility previews and the native resolver against a saved profile revision. |
| **Diagnostics** | Inspect software and local service diagnostics. |
| **Event inspection** | Review operational state and event information. |
| **Import and replay files** | Import permitted trace packages or explicitly map supported CSV/XLSX columns before replay. |

The profile builder does not activate a physical device. A compatibility preview describes declared metadata; a native resolver result is software compatibility evidence. Neither creates a production firmware image, changes a profile into a physically accepted configuration, or connects a sensor.

Trace import is intended for synthetic fixtures and non-human bench data with explicit provenance and field mapping. Do not import patient, worker, or other human-subject health data. See the [trace package guide](docs/trace-package/README.md) for the file and validation contract.

Some advanced API and profile operations require a local operator credential. The first-run credential is stored inside the persistent volume. To read it from the running Compose container:

```sh
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Treat every token in this file as a secret. The interactive demo does not require them. The file also provides the central operator token, responder token, site ID, and local CA certificate path.

To use the central live stream or responder PWA, copy the local CA certificate from the container and add it to the host/browser trust store:

```sh
docker cp health-monitoring-helmet:/data/secrets/ca.crt ./helmet-local-ca.crt
```

Open **http://127.0.0.1:8765/telemetry-view** for live central telemetry. Enter the site ID and central operator token from the first-run credentials. Open **http://127.0.0.1:8765/responder/** for the responder PWA and use its responder token. The live stream and incident APIs use the local central service at **https://127.0.0.1:9443**; no cloud account or external notification provider is required. Demo events are synthetic and are clearly marked.

The Dashboard holds entered bearer credentials in page memory; it does not store them in browser local storage, session storage, cookies, or URLs. See the [Dashboard guide](dashboard/README.md), [Gateway guide](gateway/README.md), and [live streaming guide](docs/dashboard/live-streaming.md) for the authentication and permission model.

## How the application is structured

The default deployment is one local WSGI application that serves the Dashboard and Gateway API from the same origin. The synthetic seed exercises the same Gateway service and event store used by the local software workflow.

```mermaid
flowchart TD
    Browser["Browser on the local machine"] <-->|"HTTP on 127.0.0.1:8765"| App["Dashboard + Gateway WSGI application"]
    Seed["Deterministic synthetic demo seed"] --> Service["Gateway service"]
    App --> Service
    Service --> Store["SQLite databases and local trace data in /data"]
    App --> Resolver["Native Rust profile and driver metadata resolver"]
```

The Compose deployment persists the application data in helmet-data. This includes the Gateway store, profile and device data, demo seed marker, and imported trace files. The generated operator secrets are also kept in the volume with restricted file permissions. Removing the container does not remove this volume.

The local application does not send telemetry to a cloud service by default. Remote Gateway deployment is a separate, opt-in configuration; it requires explicit TLS settings, host and HTTPS-origin allow-lists, and—when deployed behind a proxy—the documented mutual-TLS proxy contract. Do not expose the container by changing the port binding alone. Read the [remote deployment guide](docs/deployment/remote-gateway.md) before configuring network access.

## Published image and hardware support

The source repository and the published container image are related, but they are not interchangeable:

- The canonical source version is recorded in [VERSION](VERSION). The latest published release is [v0.1.3](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/tag/v0.1.3), built from source commit `b633b80a9c184594863cb5450e4aedf00e81fafb`.
- The runnable application image is ghcr.io/mojtaba-arvin/health-monitoring-helmet. The checked-in Compose file uses the mutable stable convenience tag.
- For reproducible deployments, pin the exact `0.1.3` release tag or the immutable OCI digest recorded in the [v0.1.3 release manifest](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/download/v0.1.3/release-manifest.json). The stable tag is a convenience pointer, not an immutable version.
- The v0.1.3 image contains metadata-only catalog entries for MAX86141 PPG, BME280 environmental sensing, and ICM-42686-P IMU candidates. BME280 remains host-tested only; target firmware, physical integration and HIL acceptance are not included or implied.

The schema-only [synthetic mixed-vendor hardware profile example](examples/hardware-profile/synthetic-mixed-vendor/README.md) uses fictional components and deliberately unverified values. It is an onboarding fixture only: no physical sensor assembly, HIL, or production hardware support is established.

The built-in Driver Catalog is a **metadata catalog**, not a plugin loader. It resolves exact driver identifiers and versions against declared profile, interface, firmware, toolchain, and capability constraints. It does not install, load, or execute driver code. Driver source crates and host tests do not become runnable device support merely because they exist in this repository.

The version-matched [container and hardware support matrix](docs/hardware/container-support-matrix.md) is the operator-facing reference for what is present in a specific image and what remains unverified. In particular:

| Evidence level | What it establishes | What it does not establish |
|---|---|---|
| Driver source exists | A software implementation is present in the repository. | That the implementation is included in the published image or target firmware. |
| Metadata is in the resolver catalog | The resolver can inspect a versioned declaration. | That it can load or execute the driver. |
| HOST_TESTED | The declared host-side software tests passed. | A complete target device path or physical behavior. |
| Target build or simulator test | The selected software target compiled or behaved in the named simulator. | Electrical compatibility, calibration, or physical acceptance. |
| Physical HIL acceptance | Evidence for the exact identified assembly and test procedure. | Clinical validity, regulatory approval, or certification unless separately established. |

No physical board-and-sensor combination is currently plug-and-play or physically accepted. The repository does not ship a complete production firmware image for a real helmet assembly. A physical design, wiring, calibration, and hardware-in-the-loop result must be established separately before anyone describes a sensor or assembly as physically supported.

## Operate, update, and back up

The basic lifecycle commands are:

```sh
# Follow the container logs
docker compose logs --tail=200 -f helmet

# Pull and start the image selected by the Compose file
docker compose pull
docker compose up -d

# Stop the service but keep its persistent data volume
docker compose down
```

Do not use docker compose down -v as a routine stop or update command; the -v option removes the named data volume. Reset and uninstall are different operations from stopping the service.

The application includes local diagnostics, backup, restore, update, reset, and uninstall procedures. Backups exclude generated secrets and first-run credentials, and restore validates file hashes and database schema compatibility before replacing live data. Follow the [Local product operations guide](docs/product/OPERATIONS.md) before restoring a backup, resetting the volume, or rolling back an image.

## Development

Use the development toolchain only when you are changing or testing repository source code. The versions are defined by the repository:

- Rust **1.88.0**, pinned in [rust-toolchain.toml](rust-toolchain.toml).
- Python **3.11 or newer**, declared in [pyproject.toml](pyproject.toml).
- [just](https://just.systems/) to run the repository's common tasks.

From the repository root:

```sh
# Show detected toolchain versions
just setup

# Run the repository's standard local checks
just check

# Run the Rust workspace tests and Python unit tests
just test core

# List the available tasks
just --list
```

The test task runs the locked Rust workspace tests and Python unittest discovery under tests/. These are software tests; they do not require a physical helmet or sensor and do not establish physical acceptance. The simulator and firmware workflows have their own prerequisites and evidence paths; start with the [firmware simulation guide](firmware/README.md) and [simulation guide](sim/README.md).

For pull-request expectations, source licensing, third-party notices, and the project's contribution process, read [CONTRIBUTING.md](CONTRIBUTING.md).

## Safety, privacy, and evidence boundaries

This repository supports software engineering for an occupational-monitoring concept. It is not a certified medical device, diagnostic tool, emergency-response system, or certified functional-safety product. Do not use the preview to diagnose, monitor, or make medical, employment, or safety decisions about a person.

Keep these distinctions in mind:

- **Synthetic data is not a measurement.** Demo records are generated by software and must never be presented as a person's heart rate, oxygen saturation, movement, temperature, or health status.
- **Operational events are not arbitrary sensor payloads.** The Gateway accepts allow-listed operational status metadata. Its separate sensor-window route accepts only bounded, schema-validated synthetic or non-human bench data with explicit provenance and a false human-data flag; HUMAN and UNKNOWN source classifications are rejected.
- **Software compatibility is not physical suitability.** A profile can be syntactically valid or software-compatible while its board, pins, bus, voltage rails, timing, calibration, and assembly remain unknown or incompatible.
- **Test evidence has a defined scope.** Unit tests, host conformance, profile resolution, simulator runs, and compile checks establish only the software properties they exercise. They do not prove physical HIL, physiological accuracy, clinical effectiveness, workplace-safety performance, regulatory compliance, or certification.
- **Human data does not belong in the demo or repository fixtures.** Do not commit credentials, private keys, direct identifiers, patient or worker records, or raw human-subject sensor data. Use the documented data-lifecycle and rights controls for any future data-bearing workflow.

For the system's data collection, retention, access, and deletion boundaries, see the [data lifecycle guide](docs/privacy/data-lifecycle.md). For security reporting, see the [vulnerability policy](docs/security/VULNERABILITY-POLICY.md).

## Documentation map

| Your question | Start here |
|---|---|
| How do I update the image, inspect logs, diagnose the installation, or back up and restore local data? | [Local product operations](docs/product/OPERATIONS.md) |
| What is included in the released container, and what is not hardware-supported? | [Container and hardware support matrix](docs/hardware/container-support-matrix.md) |
| How do I create, import, export, or review a hardware profile? | [Hardware profile user guide](docs/hardware/PROFILE-USER-GUIDE.md) |
| How does profile-aware transport selection work, and what does its preview prove? | [Transport selection preview contract](docs/architecture/transport-selection-preview.md) |
| How does the Dashboard authenticate users and protect profile and inventory operations? | [Dashboard guide](dashboard/README.md) |
| What does the Gateway accept, store, replay, and reject? | [Gateway API and data contract](gateway/README.md) and [canonical sensor contracts](contracts/sensors/README.md) |
| How are driver metadata and host conformance defined? | [Driver catalog contract](drivers/catalog/README.md), [driver authoring guide](docs/hardware/driver-authoring.md), and [driver conformance](docs/hardware/driver-conformance.md) |
| How is the full software and hardware system organized? | [End-to-end architecture](docs/architecture/end-to-end-system-architecture.md) and [hardware platforms](docs/architecture/hardware-platforms.md) |
| How are privacy, retention, deletion, and data rights handled? | [Data lifecycle](docs/privacy/data-lifecycle.md) and [privacy ADR](docs/adr/0009-privacy-retention.md) |
| How are calibration records created and reviewed? | [Calibration record lifecycle](docs/hardware/calibration-records.md) |
| How do I contribute or extend a hardware profile? | [hardware contributor guide](docs/hardware/CONTRIBUTING-HARDWARE.md) |
| How do firmware, simulation, and physical HIL evidence differ? | [Firmware guide](firmware/README.md), [simulation guide](sim/README.md), and [physical test coverage](docs/hil/physical-test-coverage.md) |
| How are releases versioned and published? | [Versioning and release policy](docs/release/versioning.md) and [changelog](CHANGELOG.md) |
| How can I report a reproducible defect or request a change? | [GitHub Issues](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues) |
| How can I contribute code or documentation? | [Contributing guide](CONTRIBUTING.md) |

## License

The repository uses different licenses for different kinds of material:

- **Software source and software build files:** [Mozilla Public License 2.0](LICENSE) (MPL-2.0).
- **Original project documentation and diagrams:** [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) (CC-BY-4.0).
- **Hardware design source:** [CERN-OHL-S-2.0](https://ohwr.org/cern_ohl_s_v2.txt) only where the relevant design files explicitly carry that license notice. The repository does not apply this license automatically to every hardware-related file.
- **Third-party code, datasets, standards excerpts, media, and other assets:** retain their own licenses and notices.

See the [license map](LICENSES/README.md) for the full scope and attribution rules.
