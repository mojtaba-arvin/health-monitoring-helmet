# Occupational Health-Monitoring Helmet

A modular, Rust-first platform for exploring helmet-based occupational health monitoring. The project brings together deterministic signal-processing foundations, sensor interfaces, embedded firmware, telemetry, simulation, and evaluation in one engineering workspace.

> **Project status:** This repository is an evolving research and engineering prototype. It is not a finished or certified product, medical device, diagnostic system, or emergency-response service. No clinical accuracy, physiological validity, regulatory compliance, or real-world safety performance is claimed. no physical sensor assembly, HIL, or production hardware support is established.

## Start here: run the latest version

This is the easiest way to try the software. You do **not** need Rust, Python, a source checkout, or sensor hardware. You need Docker on your computer.

### 1. Check whether an image is published

There is currently **no GitHub Release** for this project. The runnable application is distributed as a Docker/OCI image in GitHub Container Registry (GHCR). The image is published from the default branch after the required merge checks pass; pull requests only build and test an image and do not publish it.

The GHCR package is currently private by default. If you have package access, sign in once with a GitHub token that has only `read:packages` permission:

```sh
echo "YOUR_READ_PACKAGES_TOKEN" | docker login ghcr.io --username YOUR_GITHUB_USERNAME --password-stdin
```

If the package owner later makes the image public, this login step is not needed. Do not paste a token into the dashboard or commit it to a file.

### 2. Install or update

For a first installation, run:

```sh
docker pull ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
docker compose up -d
```

For an existing installation, run these two commands from the directory containing this repository's `compose.yaml`:

```sh
docker compose pull
docker compose up -d
```

The Compose configuration keeps application data in the named `helmet-data` volume. Updating the image does not intentionally delete that volume. Do not run `docker compose down -v` unless you explicitly want to delete the stored data.

### 3. Open the dashboard

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The dashboard starts in **English** and the Docker demo is designed to start with synthetic sample data. Use the language selector if you prefer Persian.

The demo is software-only and synthetic. It does not connect to a real helmet or sensor and must not be used for medical, emergency, or workplace-safety decisions. Real hardware is not currently plug-and-play supported.

### 4. If something does not start

Check the container and its recent logs:

```sh
docker compose ps
docker compose logs --tail=200 helmet
```

To stop the application without deleting its data:

```sh
docker compose down
```

For backups, restore, diagnostics, and manual Docker operation, see [Operator lifecycle](#operator-lifecycle-update-backup-restore-diagnostics-reset) below.

---

## What the project is building

The intended system is designed to:
- Ingest physiological and motion-related measurements through explicit, typed interfaces.
- Process samples in a deterministic, platform-independent Rust core.
- Support local alert-state logic that does not depend on network availability.
- Carry versioned telemetry through embedded and gateway interfaces.
- Support repeatable simulation, replay, and software evaluation.
- Make faults, stale data, and uncertainty explicit rather than presenting unreliable measurements as valid.

## Architecture

| Area | Responsibility | Current boundary |
|---|---|---|
| Rust processing core — `crates/helmet-core` | Deterministic, platform-independent processing primitives and alert-state logic | Software foundation; no validated physiological thresholds or diagnostic claims |
| HAL and sensor contracts — `crates/helmet-hal`, `contracts/sensors/`, `drivers/` | Typed sensor ports, sample semantics, driver metadata, capability resolution, and conformance | Host-tested reference adapters exist for MAX86141, MAX30102, ICM-42686-P, BMI270, and LSM6DSOX. The native resolver's built-in catalog currently ships exact metadata pins for MAX86141 and ICM-42686-P; the OCI image includes that catalog, not executable hardware firmware. Standalone target compilation is not integrated firmware or physical support. See the [built-in driver catalog](drivers/catalog/README.md) and [hardware compatibility matrix](docs/hardware/supported-matrix.md). |
| Telemetry — `crates/helmet-proto`, `proto/` | Versioned message and protocol boundaries | Protocol design and implementation evolve through documented decisions |
| Firmware — `firmware/`, `crates/helmet-bsp-second-vendor/` | Profile-driven acquisition, scheduling, supervision, power lifecycle, local outputs, identity, and signed update lifecycle | The software build matrix contains an nRF52840 Renode simulator profile and an STM32U585 compile-only BSP target. Neither currently declares installed physical sensors or selected production drivers; physical target acceptance remains separate. See [firmware artifact provenance](docs/release/firmware-artifacts.md). |
| Simulation — `sim/` | Seeded synthetic fixtures and repeatable fault scenarios | Software fixtures only; not a physiological or hardware-accuracy model |
| Python integration — `crates/helmet-py` | Python access to the shared Rust core | Batch/offline integration, not a per-sample real-time path |
| Evaluation — `eval/` | Reproducible software metrics and evaluation harnesses | Synthetic results are not scientific or clinical validation |
| Gateway and dashboard — `gateway/`, `dashboard/` | Multi-device enrollment/inventory, scoped telemetry and trace inspection, diagnostics, maintenance, configuration rollout/rollback, fleet events/reporting, privacy-aware export/retention, and accessible localized operator workflows | The software includes a local-first default and an opt-in TLS remote deployment profile. No production deployment, clinical/physiological validity, safety acceptance, or fleet operation in a real environment is claimed. See the [remote Gateway deployment contract](docs/deployment/remote-gateway.md). |
| Hardware-in-the-loop — `hil/` | Physical-board integration and conformance testing | Requires real hardware evidence; simulator results are not HIL results |

The architecture is intended to keep hardware, transport, storage, and user-interface concerns outside the deterministic processing core. Hardware profiles can describe mixed-vendor configurations, but profile description or successful host builds do not confer plug-and-play or physical-support status. Each profile must pass its declared capability, driver, electrical, calibration, and evidence requirements. Detailed requirements, interfaces, safety constraints, and design decisions are maintained in [the engineering specification](docs/spec/ENGINEERING.md), [hardware profile guide](docs/hardware/PROFILE-USER-GUIDE.md), and [architecture decision records](docs/adr/).

## Development

The Rust workspace targets **Rust 1.83**. Python 3 is used for integration tests and supporting tools. Install the project prerequisites (`rustup`, the Rust toolchain, Python 3, and [just](https://just.systems/)) using your preferred package manager.

Useful commands from the repository root:

```bash
just setup       # report the available Rust and Python versions
just check       # run the repository's standard software checks
just test core   # run the Rust workspace and Python tests
just sim         # run the simulator test suite
```

The `just test` recipe currently runs the Rust workspace tests and Python unit tests; its argument is retained for task-interface compatibility. See [justfile](justfile) for the available development commands.

## Safety, privacy, and evidence

This project handles a safety-sensitive application domain. The following boundaries are intentional:
- Software tests and simulation do not establish physiological accuracy, clinical effectiveness, or physical-device reliability.
- No numeric physiological or fall-detection thresholds, diagnostic behavior, or emergency-dispatch guarantee is authorized without validated requirements and appropriate evidence.
- Do not use human-subject data or conduct participant-facing studies until applicable ethics, consent, data-rights, privacy, legal, and safety prerequisites have been addressed.
- Do not commit personal or health data, recordings, credentials, private keys, or restricted research material.
- Keep fault states and uncertainty visible; never convert missing or invalid sensor data into a plausible-looking healthy measurement.

## License

The project software is licensed under the [Mozilla Public License 2.0](LICENSE) (`MPL-2.0`). Original project documentation is licensed under [CC BY 4.0](LICENSES/README.md#license-map). Hardware design source will use [CERN-OHL-S-2.0](LICENSES/README.md#applying-the-hardware-license) only when explicitly marked in its design directory. Third-party components and external assets retain their own licenses. Commercial use is permitted subject to the applicable license conditions. MPL-2.0 permits commercial use, while requiring recipients of distributed covered source to retain the license rights and notices; it does not prohibit commercial products or services. The CLA separately preserves the maintainer's option to offer alternative commercial terms for contributions covered by that agreement.

## Project documentation

- [Local non-human trace packages](docs/trace-package/README.md) — offline Parquet inspection, integrity validation, and deterministic software replay.
- [Engineering specification](docs/spec/ENGINEERING.md) — system scope, requirements, architecture, safety, and verification.
- [Engineering contract](docs/spec/ENGINEERING-CONTRACT.md) — implementation invariants.
- [Requirements](docs/requirements/requirements.yaml) and [hazard register](docs/safety/hazards.yaml).
- [Architecture decisions](docs/adr/) — recorded technical decisions and their rationale.
- [Hardware profile user guide](docs/hardware/PROFILE-USER-GUIDE.md), [hardware contributor guide](docs/hardware/CONTRIBUTING-HARDWARE.md), and [driver authoring guide](docs/hardware/driver-authoring.md) — local profile onboarding, adding mixed-vendor hardware, driver conformance, and evidence boundaries.
- [Synthetic mixed-vendor hardware profile](examples/hardware-profile/synthetic-mixed-vendor/) — schema-validated example; all component identities and physical values are explicitly fictional.
- [Calibration record lifecycle](docs/hardware/calibration-records.md) — exact profile/device/driver binding, metrology traceability, fixed-point values, independent review, expiry, revocation and algorithm-tuning separation.
- [Issues](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues) — planned and active work.
- [Pull requests](https://github.com/mojtaba-arvin/health-monitoring-helmet/pulls) — proposed changes and review history.

## Operator lifecycle: update, backup, restore, diagnostics, reset

The product is distributed as a self-contained OCI image. The host needs Docker only; no source checkout, Python/Rust installation, package manager, resolver build, or dependency installation is required after the image is pulled.

The GHCR package is private by default. Authenticate once with a GitHub token that has only `read:packages` permission (or skip this step if the package owner has explicitly made the image public):

```sh
export GHCR_READ_TOKEN="YOUR_READ_PACKAGES_TOKEN"
echo "$GHCR_READ_TOKEN" | docker login ghcr.io --username YOUR_GITHUB_USERNAME --password-stdin
unset GHCR_READ_TOKEN
```

After the image publication workflow has completed, run:

```sh
docker pull ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
docker run -d --name health-monitoring-helmet --restart unless-stopped \
  -p 127.0.0.1:8765:8765 \
  -v helmet-data:/data \
  ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765), enter the displayed device ID and operator token, and load the synthetic demonstration. The credential file is mode 0600 inside the persistent volume; keep the token private and delete the first-run file after saving it securely. The operator token remains in browser memory only. Do not publish the port beyond loopback or use demo credentials for remote access.

Compose users can run `docker compose up -d` from `compose.yaml`, then retrieve the first-run credential with `docker compose exec helmet cat /data/first-run-credentials.txt`.

The demo exercises current, stale, unavailable, fault, and recovery states through the real Gateway store and replay API. All records are marked synthetic and non-human. It is an operational software demonstration, not a physiological model or medical monitor.

The image starts offline after pull, runs as UID 10001, uses a persistent `/data` volume, and includes the native resolver and all pinned trace-import dependencies. Container CI builds with SBOM/provenance attestations, verifies authenticated GHCR pulls, scans the exact image for CRITICAL/HIGH OS and library vulnerabilities, and runs it with networking disabled. It checks health, exercises replay, tests backup/restore, restarts it, and verifies persisted state.

The current publication workflow targets `linux/amd64`; other architectures are not advertised until separately built and smoke-tested.

Hardware support remains deliberately fail-closed. The production Driver Catalog is currently empty and the firmware platform profile is a simulator profile; therefore no real sensor/board combination is currently plug-and-play supported. See [container and hardware support matrix](docs/hardware/container-support-matrix.md). A device must not be called supported until its software package is included in the image and its own evidence gates are met.

## Operator lifecycle: update, backup, restore, diagnostics, reset

- **Update:** `docker compose pull && docker compose up -d`. The named `helmet-data` volume is retained. Use immutable `sha-<commit>` image tags for controlled rollouts; do not roll a database back to an older schema.
- **Logs:** `docker logs --tail=200 -f health-monitoring-helmet`.
- **Diagnostics:** `docker exec health-monitoring-helmet python /app/container/volume.py diagnose`.
- **Backup:** `docker exec health-monitoring-helmet python /app/container/volume.py backup`. The utility takes SQLite online snapshots, validates their integrity, includes trace-import data, and writes a mode-0600 archive under `/data/backups`. Credentials are deliberately excluded.
- **Copy backup out:** `docker cp health-monitoring-helmet:/data/backups/helmet-backup-YYYYMMDDTHHMMSSZ.tar.gz ./helmet-backup.tar.gz` (replace the timestamp with the filename reported by the backup command).
- **Restore:** copy the archive to `/data/backups/restore.tar.gz`, stop the service, then run the same image as a one-off offline container to restore the mounted volume. Example:

```sh
docker exec health-monitoring-helmet mkdir -p /data/backups
docker cp ./helmet-backup.tar.gz health-monitoring-helmet:/data/backups/restore.tar.gz
IMAGE="$(docker inspect --format '{{.Config.Image}}' health-monitoring-helmet)"
docker stop health-monitoring-helmet
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --mount type=volume,src=helmet-data,dst=/data \
  --entrypoint python "$IMAGE" /app/container/volume.py restore /data/backups/restore.tar.gz
docker start health-monitoring-helmet
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Restore validates archive paths, checksums and SQLite integrity, and must run while the service is stopped. Local secrets are not restored: new credentials are generated on restart, so retrieve the new operator token. Keep backups encrypted and access-controlled outside the container.
- **Reset all local data:** `docker rm -f health-monitoring-helmet && docker volume rm helmet-data`. This is destructive.
- **Uninstall but keep data:** `docker rm -f health-monitoring-helmet && docker image rm ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable`. Remove `helmet-data` separately only when permanent data deletion is intended.

## Contributions

Changes should be scoped to a tracked Issue and submitted through a pull request. No separate CLA acceptance or PR-comment attestation is required; see [CONTRIBUTING.md](CONTRIBUTING.md) for contribution and licensing expectations. Use branch names in the form `<type>/issue-<number>-<slug>`; do not create `agent/*` branches or push directly to `main`. Follow [AGENTS.md](AGENTS.md) and the repository's engineering contracts before making changes.


## Data enablement roadmap

This repository's BYOD, self-hosted data intake, qualification, provenance, and evaluation decisions are recorded in the [data enablement adoption roadmap](docs/data-enablement-roadmap.md). The shared architecture principles are maintained in [commands](https://github.com/mojtaba-arvin/commands/blob/main/docs/data-enablement-architecture.md); implementation remains repository-owned.
