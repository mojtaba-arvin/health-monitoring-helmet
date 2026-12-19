# Pull-and-run product guide

This guide is for the published local software product. It requires Docker only on the host. The image contains the Dashboard, Gateway, central TLS service, responder PWA, native Rust resolver, runtime dependencies, static assets and deterministic synthetic demo fixtures.

The current GHCR package is public by owner choice. No GitHub login or registry token is required for the public image. If package visibility is changed to private, authenticate once with a read-only **read:packages** token using **docker login ghcr.io**; do not put registry credentials in repository files or the application volume.

## Pull and run without a source checkout

```sh
docker volume create helmet-data

docker run -d \
  --name health-monitoring-helmet \
  --pull=always \
  --restart unless-stopped \
  --publish 127.0.0.1:8765:8765 \
  --publish 127.0.0.1:9443:9443 \
  --volume helmet-data:/data \
  --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --cpus 2 \
  --memory 1g \
  ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
```

Open **http://127.0.0.1:8765** and select **Start interactive demo**. The first-run credentials (Dashboard operator, central operator and responder) are stored inside the named volume:

```sh
docker exec health-monitoring-helmet cat /data/first-run-credentials.txt
```

Treat every token in this file as a secret. The synthetic demo runs without entering them.

The central service uses a local CA generated in the persistent volume. Copy the CA certificate and trust it on the host/browser before opening the central live stream or responder app:

```sh
docker cp health-monitoring-helmet:/data/secrets/ca.crt ./helmet-local-ca.crt
```

Open **http://127.0.0.1:8765/telemetry-view** and enter the central site ID and central operator token from the credentials file. Open **http://127.0.0.1:8765/responder/** and enter the responder token. The central HTTPS API is **https://127.0.0.1:9443** and is bound to host loopback only. The local demo uplink publishes synthetic, non-human events over mTLS; it does not require a sensor, cloud account or external notification provider. The responder shell's Content-Security-Policy permits connections only to same-origin assets and the configured central API origin; it does not allow wildcard or arbitrary external connection targets.

## Compose alternative

From a source checkout, use the repository's compose.yaml:

```sh
docker compose pull
docker compose up -d
docker compose ps
```

The Compose service binds both Dashboard and central API ports to loopback, uses the same named persistent volume and applies the same non-root/read-only/capability restrictions.
The Compose default network is internal with external egress disabled; the local demo, Dashboard and central service communicate only inside this product network. The optional OpenStreetMap link requires a separate network connection and is not needed for offline operation.

## Health, logs and diagnostics

```sh
docker compose ps
docker compose logs --tail=100 helmet
curl -fsS http://127.0.0.1:8765/healthz
```

For the direct docker run installation:

```sh
docker logs --tail=100 health-monitoring-helmet
docker exec health-monitoring-helmet python /app/container/volume.py diagnose
```

The Dashboard health endpoint verifies local service readiness; the diagnostics command also checks central HTTPS health and all local databases. These checks are not physical sensor or clinical validation.

## Backup and restore

Create a consistent backup while the product is running:

```sh
docker exec health-monitoring-helmet python /app/container/volume.py backup
```

The command prints the archive path under /data/backups/. Copy that archive to protected backup storage before replacing or deleting the volume.

Restore only while the application is stopped:

```sh
docker stop health-monitoring-helmet
docker run --rm \
  --volume helmet-data:/data \
  --entrypoint python \
  ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable \
  /app/container/volume.py restore /data/backups/REPLACE_WITH_ARCHIVE.tar.gz
docker start health-monitoring-helmet
```

Replace the archive name with the exact path printed by the backup command. Restore validates the archive inventory, SHA-256 digests, database integrity and migration preflight before replacing local state. Restore preserves the existing credentials and local TLS identity in the target volume; archives deliberately exclude the secrets directory. When the archive contains central.sqlite3, restore it into the original data volume so its Gateway certificate identity still matches. A restore into a fresh volume is rejected until the original identity bundle is restored. Keep archives encrypted and access-controlled because they contain operational event and incident state.

## Update

For Compose:

```sh
docker compose pull
docker compose up -d
```

For direct Docker:

```sh
docker pull ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable
docker stop health-monitoring-helmet
docker rm health-monitoring-helmet
```

Then re-run the original docker run command with the same helmet-data volume. The stable channel may advance; production installations should pin an immutable version tag such as **0.1.2** and verify the corresponding release manifest and OCI digest before upgrading.

## Stop, reset and uninstall

Stop without deleting data:

```sh
docker stop health-monitoring-helmet
```

Start again with the same data:

```sh
docker start health-monitoring-helmet
```

Remove the container but preserve data:

```sh
docker rm -f health-monitoring-helmet
```

Permanently erase the local installation and its data only when that is intended:

```sh
docker rm -f health-monitoring-helmet
docker volume rm helmet-data
```

For Compose, docker compose down preserves the named volume. docker compose down -v deletes it and is destructive.

## Offline operation and product boundaries

After the image has been pulled, the application starts and its synthetic demo runs without network access. The runtime does not compile software, install packages, download a model, fetch a driver or contact a cloud account. The image includes the native resolver, packaged software catalog, central multi-site service and responder workflow. The local CA and bearer credentials are generated on first start and are not baked into the image.

Demo data is deterministic, synthetic and explicitly non-human. It is not a physiological measurement or clinical result. Software driver availability, image inclusion, target-build status and physical/HIL acceptance remain separate support-matrix fields. A software-ready profile does not imply electrical, calibration, physical, safety, regulatory or scientific acceptance.

### Local notification demo

Demo Mode runs a deterministic fake notification adapter against the persistent central outbox. The adapter records an explicit simulated outcome for the software workflow; it does not send SMS, push notifications, email, radio traffic or emergency dispatch. The responder PWA shows adapter receipt separately from the responder's own acknowledgement and assignment state.
