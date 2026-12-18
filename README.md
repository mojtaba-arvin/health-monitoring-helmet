# Health Monitoring Helmet

Health Monitoring Helmet is a local-first software platform for developing and evaluating occupational helmet-monitoring workflows. It provides a local Dashboard and API, deterministic synthetic demonstrations, hardware-profile and driver-development tools, trace utilities, and firmware test targets. You can explore and test the software without owning or connecting a physical helmet or sensor.

> **Project status: public software preview — [version 0.1.1](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/tag/v0.1.1).**
> This project is not a certified medical device, diagnostic tool, or emergency-response system. Demo Mode uses synthetic data, not measurements from a person. No physical sensor-and-board combination is currently plug-and-play or physically accepted.

## What is included today

- **Explore the application:** run the local Dashboard and Gateway and inspect the synthetic demonstration.
- **Exercise software workflows:** review device states, events, diagnostics, history, and deterministic replay without connecting a sensor.
- **Work with hardware descriptions:** create and validate declarative hardware profiles and inspect versioned driver metadata.
- **Develop and test software:** run the Rust and Python test suites and use the repository's firmware and simulator tooling.

The hardware catalog is a metadata and compatibility aid. A host-tested driver crate or a profile entry does not mean that an executable device driver is included in the container, that a board is configured, or that a physical device has been verified. See the [hardware support matrix](docs/hardware/container-support-matrix.md) for the current evidence and limitations.

## Run the application

The simplest way to try the published application is Docker Compose. This runs the prebuilt OCI image; you do not need to install Rust or Python on the host.

### Requirements

- Docker Engine or Docker Desktop with Docker Compose v2.
- Access to the project's GitHub Container Registry (GHCR) package. If the package is private for your account, the maintainer must grant you package read access.

### Start

Clone the repository and start the application:

```sh
git clone https://github.com/mojtaba-arvin/health-monitoring-helmet.git
cd health-monitoring-helmet

docker compose pull
docker compose up -d
docker compose ps
```

The Compose configuration publishes the Dashboard on your own machine at [http://127.0.0.1:8765](http://127.0.0.1:8765). It binds to loopback rather than exposing the service to your network. The persistent Docker volume is named `helmet-data`.

If `docker compose pull` reports that access is denied and you already have permission to read the package, authenticate to GHCR:

```sh
gh auth refresh --hostname github.com --scopes read:packages
gh auth token --hostname github.com | docker login ghcr.io \
  --username mojtaba-arvin --password-stdin
```

If you do not have package access, request it from the repository maintainer. Do not put an access token in the Dashboard, a repository file, or an issue.

### Open the Dashboard

1. Visit [http://127.0.0.1:8765](http://127.0.0.1:8765).
2. Open the synthetic Demo Mode from the Dashboard.
3. Explore the session, device status, events, history, replay, and diagnostics.

The synthetic demonstration is available without entering an operator token. Authenticated operator actions use a local first-run credential stored in the persistent volume. To read it from the running container:

```sh
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Treat this file as a secret. Save the credential securely and do not share it in screenshots, logs, Issues, or Pull Requests.

### Check the service

```sh
docker compose ps
docker compose logs --tail=100 helmet
curl -fsS http://127.0.0.1:8765/healthz
```

To stop the application while keeping its data:

```sh
docker compose down
```

Do not add `-v` when stopping or updating the application: that option removes the persistent volume. For updates, backups, restore, reset, and uninstall instructions, see the [operations guide](docs/product/OPERATIONS.md).

### Release and image identity

The current source version is recorded in [`VERSION`](VERSION). The published source release is [`v0.1.1`](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/tag/v0.1.1), and the application image is published at `ghcr.io/mojtaba-arvin/health-monitoring-helmet`.

The Compose file uses the mutable `stable` convenience tag. For reproducible deployments, pin an exact version tag (currently `0.1.1`) or the immutable image digest recorded in the [release manifest](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/download/v0.1.1/release-manifest.json). The initial published image targets `linux/amd64`.

## Development

You only need the development toolchain when changing or testing the source code. The repository uses Rust 1.83 and Python 3.11, together with [just](https://just.systems/) for common tasks.

From the repository root:

```sh
just setup       # report the detected Rust and Python versions
just check       # run the repository's standard checks
just test core   # run the Rust workspace and Python unit tests
just sim         # run the simulator test suite
just             # list available tasks
```

These commands run software checks; they do not require a physical helmet or sensor. A passing host test, a simulator result, or a firmware compile does not prove that a physical assembly works. See the [contributing guide](CONTRIBUTING.md) for pull-request expectations and evidence requirements.

## Safety, privacy, and evidence boundaries

Keep these distinctions in mind when evaluating the project:

- **Synthetic data is not a measurement.** Demo records are generated by software and must not be interpreted as a person's heart rate, oxygen saturation, movement, temperature, or health status.
- **A driver candidate is not plug-and-play support.** The shipped catalog contains versioned metadata; the image does not bundle executable sensor-driver plugins or a complete firmware image for a physical assembly.
- **Software evidence is not physical evidence.** Unit tests, host conformance, profile resolution, simulator runs, and compile checks do not establish electrical compatibility, calibration, hardware-in-the-loop acceptance, physiological validity, clinical effectiveness, occupational-safety performance, or regulatory compliance.
- **Do not use this preview for medical or safety decisions.** Do not use it to diagnose, monitor, or make decisions about a real person. Do not import patient, worker, or other personal health data into the demonstration or development fixtures.

The default deployment is local and stores its application data in the Docker volume. Remote Gateway deployment is a separate, opt-in configuration; it is not enabled by the default Compose setup. See the [remote deployment guide](docs/deployment/remote-gateway.md) before changing network exposure.

## Documentation map

| I want to… | Read |
|---|---|
| Operate the installed application, inspect logs, update it, or back up and restore data | [Product operations guide](docs/product/OPERATIONS.md) |
| Understand what works in the container and what remains unverified on hardware | [Container and hardware support matrix](docs/hardware/container-support-matrix.md) |
| Create, import, export, or review a hardware profile | [Hardware profile user guide](docs/hardware/PROFILE-USER-GUIDE.md) |
| Understand the system requirements and engineering contracts | [Engineering specification](docs/spec/ENGINEERING.md) and [engineering contract](docs/spec/ENGINEERING-CONTRACT.md) |
| Understand release versions and publication rules | [Versioning and release policy](docs/release/versioning.md) and [changelog](CHANGELOG.md) |
| Contribute code or documentation | [Contributing guide](CONTRIBUTING.md) |

For questions or reproducible bug reports, use [GitHub Issues](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues). Include the software version and sanitized diagnostic details. Never attach credentials, private keys, personal information, health records, or raw human-subject sensor data.

## License

Software source is licensed under the [Mozilla Public License 2.0](LICENSE) (`MPL-2.0`). Original project documentation is licensed under [CC BY 4.0](LICENSES/README.md#license-map). Hardware design source is licensed under [CERN-OHL-S-2.0](LICENSES/README.md#applying-the-hardware-license) only where the relevant files explicitly say so. Third-party components and assets retain their own licenses.
