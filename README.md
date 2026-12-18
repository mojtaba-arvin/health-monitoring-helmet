# Health Monitoring Helmet

A local-first, Rust-first software platform for exploring occupational health-monitoring workflows. It combines a deterministic processing core, a local Gateway API and Dashboard, synthetic demonstrations, hardware-profile tooling, trace utilities, and firmware build targets.

> **Project status — public preview (0.1.0):** This is a research and engineering software prototype, not a certified product, medical device, diagnostic system, or emergency-response service. It does not establish physiological accuracy, clinical effectiveness, occupational-safety performance, regulatory compliance, or production readiness. The included demonstration uses synthetic software data only.

## Start here: run the product

You need Docker or a compatible OCI runtime. You do not need Rust, Python, a source checkout, a compiler, sensor hardware, or a host-side package manager to run the published image.

### Published release

- Product version: `0.1.0`
- Source tag and GitHub Release: [`v0.1.0`](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/tag/v0.1.0)
- OCI image: `ghcr.io/mojtaba-arvin/health-monitoring-helmet`
- Initial published platform: `linux/amd64`
- Convenience channel: `:stable` (mutable pointer; use a version tag or digest for reproducibility)

The release contains the OCI image, image digest, SBOM/build provenance, and a checksummed release manifest. The release workflow binds the source tag, GitHub Release, and OCI artifact to the same source commit. See the [release policy](docs/release/versioning.md) and [changelog](CHANGELOG.md).

### 1. Authenticate to GHCR when required

The package is private by default. If you have been granted package access, authenticate with a GitHub CLI session that has `read:packages`:

```sh
gh auth refresh --hostname github.com --scopes read:packages
gh auth token --hostname github.com | docker login ghcr.io \
  --username mojtaba-arvin --password-stdin
```

If the package is made public, Docker login is not required for pulling it. Never paste a token into the Dashboard, commit it, or put it directly in shell history.

### 2. Pull and start

The simplest standalone installation is:

```sh
docker pull ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable

docker run -d --name health-monitoring-helmet \
  --restart unless-stopped \
  --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --memory 1g --cpus 2.0 \
  -p 127.0.0.1:8765:8765 \
  -v helmet-data:/data \
  ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
```

The port is published on loopback only. The named `helmet-data` volume holds the local databases, generated secrets, demo seed marker, and trace-import data. Keep this volume when updating.

For a reproducible installation, replace `:stable` with `:0.1.0` or the immutable digest recorded in the [release manifest](https://github.com/mojtaba-arvin/health-monitoring-helmet/releases/download/v0.1.0/release-manifest.json).

### Alternative: Docker Compose

The repository's [compose.yaml](compose.yaml) provides the same local-first deployment defaults. To use it, obtain the repository files and run these commands from the repository root:

```sh
docker compose pull
docker compose up -d
docker compose ps
docker compose logs --tail=100
```

For later updates, run `docker compose pull && docker compose up -d`. This replaces the container while retaining the named data volume. Do not use `docker compose down -v` for an update; `-v` deletes the persistent volume.

### 3. Open the Dashboard

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The Dashboard defaults to English and offers Persian (right-to-left) in the language selector. In the container image, the deterministic synthetic Demo Mode is seeded at first startup and is available without pasting an operator token into the browser.

The container creates a local operator credential file on first run. For authenticated operator functions, read it inside the container:

```sh
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Treat this file as a secret. Store the token securely and remove the file from the volume after saving it safely. The token is not intended for public or remote exposure.

### 4. Check health and logs

```sh
docker ps --filter name=health-monitoring-helmet
docker logs --tail=200 health-monitoring-helmet
curl -fsS http://127.0.0.1:8765/healthz
```

Stop and restart without deleting data:

```sh
docker stop health-monitoring-helmet
docker start health-monitoring-helmet
```

## What is included today

| Area | Implemented capability | Current boundary |
|---|---|---|
| Dashboard | Local operator landing page, synthetic demo, status/event views, replay, diagnostics, maintenance/recovery guidance, localization and accessible navigation | Software demonstration only; no clinical or physiological interpretation |
| Gateway API | Local-first WSGI service, SQLite-backed metadata/event storage, scoped authorization, audit, retention controls and replay | Accepts allow-listed operational metadata, not raw physiological sensor streams or personal/health records |
| Device inventory | Tenant/device-scoped inventory, lifecycle metadata and read-only diagnostics | Does not discover or communicate with physical devices; live communication and self-test are reported as not observed/not run |
| Hardware profile builder | Create and review immutable profile drafts, import/export, declarative compatibility preview and native resolver checks | Draft tooling only; it does not activate hardware or establish physical compatibility |
| Native Rust resolver | Versioned profile/capability resolution included in the container image | A software compatibility result is not a physical-support decision |
| Trace tooling | Local inspection, sealing, validation and deterministic replay of synthetic/non-human bench trace packages | Not for human-subject, patient, worker or wearer data; replay is not scientific or clinical validation |
| Firmware | Renode nRF52840 simulator target and STM32U585 compile-only BSP target | Simulator/compile artifacts only; no selected physical sensor pairing or accepted board assembly |
| OCI delivery | Versioned GHCR image, release manifest, SBOM and provenance | Initial published image supports `linux/amd64` only |

### Hardware support: read this before connecting devices

**No real sensor/board combination is currently plug-and-play supported.** Host-side driver code for candidate sensor families is not the same as a packaged production driver, a selected target pairing, or physical acceptance. The image ships a versioned profile/driver support catalog (`catalog_version: 0.1.0`) at `GET /v1/hardware/catalog`; the same source is maintained in [supported-matrix.yaml](docs/hardware/supported-matrix.yaml). The native resolver contains two version-pinned, HOST_TESTED metadata entries (`adi.max86141.ppg@0.1.0` and `tdk.icm42686.imu@0.1.0`). This is not an executable runtime driver package or a complete target firmware image. No board/pin/optical or mounting configuration, calibration, physical assembly, or HIL acceptance is selected; no physical sensor assembly, HIL, or production hardware support is established. The product must fail closed for unsupported hardware rather than ask an operator to install or write drivers.

The repository tracks these states independently: software implementation, image inclusion, host conformance, target build, and physical acceptance. The fictional, non-deployable example descriptor is `examples/hardware-profile/synthetic-mixed-vendor/profile.json`; it is a schema fixture, not a supported assembly. See the operator-facing [container and hardware support matrix](docs/hardware/container-support-matrix.md), the [candidate hardware matrix](docs/hardware/supported-matrix.md), and the [firmware artifact/provenance record](docs/release/firmware-artifacts.md).

### Network exposure

The shipped Compose configuration publishes the Dashboard on host loopback. The Gateway defaults to local operation. Remote Gateway API deployment is a separate, opt-in TLS configuration requiring explicit host/origin allow-lists and a network-exposure acknowledgement; it is not enabled by the default container setup. See [Remote Gateway deployment](docs/deployment/remote-gateway.md). Remote mode is not a production security certification.

## Updating, backup, restore, and removal

### Update

For Compose, use:

```sh
docker compose pull
docker compose up -d
```

For a standalone `docker run` installation, pull the new image, then recreate the container with the same run options and the same `helmet-data` volume. The old container must be removed to reuse its name; removing the container does not remove the named volume:

```sh
docker pull ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
docker stop health-monitoring-helmet
docker rm health-monitoring-helmet
```

Then repeat the `docker run` command from the installation section. Do not remove the data volume. Pin a version or digest for controlled deployments. The 0.x series does not promise migration compatibility across MINOR versions. Restore now records SQLite schema versions and refuses a backup newer than the running image supports; do not bypass that guard or roll an older image against a newer schema.

### Backup

Create a consistent local backup:

```sh
docker exec health-monitoring-helmet python /app/container/volume.py backup
```

The command prints the archive path under `/data/backups`. Copy the reported file to the host (replace the example filename with the exact path printed):

```sh
docker cp health-monitoring-helmet:/data/backups/helmet-backup-YYYYMMDDTHHMMSSZ.tar.gz ./helmet-backup.tar.gz
```

The backup includes supported local databases and trace-import data, with integrity metadata. It deliberately excludes credentials. Encrypt and access-control backups outside the container; do not commit them or attach them to public Issues/PRs.

### Restore

Restore is an offline operation and must run while the service is stopped. First copy the archive into the volume, then discover the actual Docker volume name (Compose may prefix it with the project name):

```sh
docker exec health-monitoring-helmet mkdir -p /data/backups
docker cp ./helmet-backup.tar.gz health-monitoring-helmet:/data/backups/restore.tar.gz

VOLUME_NAME="$(docker inspect health-monitoring-helmet \
  --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')"
IMAGE="$(docker inspect health-monitoring-helmet --format '{{.Config.Image}}')"

docker stop health-monitoring-helmet
docker run --rm --network none --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --mount "type=volume,src=$VOLUME_NAME,dst=/data" \
  --entrypoint python "$IMAGE" \
  /app/container/volume.py restore /data/backups/restore.tar.gz
docker start health-monitoring-helmet
```

Restore validates archive paths, checksums, SQLite integrity and database schema compatibility before replacing live files. It refuses newer database schemas to prevent downgrade. It invalidates the previous generated secrets and first-run credential file; after restart, retrieve the newly generated credential using the command in the Dashboard section.

### Uninstall and reset

- **Stop but keep data:** `docker stop health-monitoring-helmet`.
- **Remove a standalone container but keep data:** `docker rm -f health-monitoring-helmet`.
- **Remove a Compose deployment but keep data:** `docker compose down` (do not add `-v`).
- **Permanently delete standalone data:** only when intended, run `docker volume rm helmet-data`.
- **Permanently delete Compose data:** identify the project-prefixed volume with `docker volume ls` and remove that exact volume only after confirming it contains no data you need.

Reset/removal of the volume is destructive. The product does not upload local operational metadata or credentials to a hosted service by default.

The Dashboard home page also surfaces the diagnostics, logs, backup, restore, update and reset workflows in English and Persian. See the [complete local operations guide](docs/product/OPERATIONS.md).

## Development

The Rust workspace uses the pinned Rust 1.83 toolchain. Python 3.11 is used for the Dashboard, Gateway, integration tests and support tools. Install Rust via rustup, Python 3, and [just](https://just.systems/).

From the repository root:

```sh
just setup       # report Rust and Python versions
just check       # run the repository's standard software checks
just test core   # Rust workspace and Python unit tests
just sim         # simulator test suite
just             # list available recipes
```

The `just test` recipe runs the Rust workspace tests and Python unit tests; its argument is retained for task-interface compatibility. See [justfile](justfile).

### Local trace package workflow

The trace package tool is a developer/operator utility separate from the container's synthetic Demo Mode. It accepts synthetic fixtures and non-human bench captures only. It rejects packages declared as human data and does not infer sample rates, sensor identity, calibration, physical units, physiological values, thresholds or fall labels.

```sh
python3 -m pip install -r requirements-trace.txt
cargo build -p helmet-py --locked
python3 tools/trace_package.py inspect ./my-trace
python3 tools/trace_package.py seal ./my-trace
python3 tools/trace_package.py validate ./my-trace
python3 tools/trace_package.py replay ./my-trace
```

See the [trace package guide](docs/trace-package/README.md) before creating or importing a package.

## Safety, privacy, and evidence boundaries

- Demo records are synthetic software fixtures, not measurements from a person or a physical helmet.
- The Gateway accepts allow-listed operational status metadata; raw PPG/IMU sample streams and direct personal identifiers are outside its current ingest contract.
- Stale, unavailable, invalid and fault states must remain explicit. Missing data must not be presented as a healthy measurement.
- Device inventory and diagnostics do not probe hardware. Live communication, hardware self-test and calibration are not established by software records.
- Host tests, simulator builds, profile resolution, container smoke tests and trace replay do not establish physical reliability, calibration, HIL, physiological validity, clinical effectiveness, occupational safety or regulatory compliance.
- Do not use human-subject data or conduct participant-facing studies until applicable ethics, consent, data-rights, privacy, legal and safety prerequisites have been addressed.
- Do not commit health data, raw captures, credentials, private keys or restricted research material.

## Documentation map

### Product operation
- [Product pull-and-run contract](docs/product/PULL-AND-RUN.md) — product acceptance objective and remaining readiness requirements.
- [Dashboard accessibility and localization](docs/dashboard/accessibility-and-localization.md).
- [Device diagnostics and maintenance boundary](docs/dashboard/device-diagnostics.md).
- [Remote Gateway deployment](docs/deployment/remote-gateway.md).

### Engineering and hardware
- [Engineering specification](docs/spec/ENGINEERING.md).
- [Engineering contract](docs/spec/ENGINEERING-CONTRACT.md).
- [Requirements](docs/requirements/requirements.yaml) and [hazard register](docs/safety/hazards.yaml).
- [Container and hardware support matrix](docs/hardware/container-support-matrix.md).
- [Hardware profile user guide](docs/hardware/PROFILE-USER-GUIDE.md), [hardware contributor guide](docs/hardware/CONTRIBUTING-HARDWARE.md), and [driver authoring guide](docs/hardware/driver-authoring.md).
- [Calibration record lifecycle](docs/hardware/calibration-records.md).
- [Architecture decision records](docs/adr/).

### Release and contribution
- [Versioning and release policy](docs/release/versioning.md).
- [Container image vulnerability acceptance policy](docs/security/VULNERABILITY-POLICY.md).
- [Changelog](CHANGELOG.md).
- [Contributing guide](CONTRIBUTING.md) and [agent/repository instructions](AGENTS.md).
- [Open Issues](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues) and [Pull Requests](https://github.com/mojtaba-arvin/health-monitoring-helmet/pulls).

## License

The project software is licensed under the [Mozilla Public License 2.0](LICENSE) (`MPL-2.0`). Original project documentation is licensed under [CC BY 4.0](LICENSES/README.md#license-map). Hardware design source uses [CERN-OHL-S-2.0](LICENSES/README.md#applying-the-hardware-license) only where explicitly marked. Third-party components and external assets retain their own licenses. Commercial use is permitted subject to the applicable license conditions.
