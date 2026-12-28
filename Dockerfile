FROM rust:1.99-bookworm AS resolver-build
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY crates ./crates
RUN cargo build --locked --release -p helmet-py

# Build dependencies with the package manager; keep package-management tools out of production.
FROM cgr.dev/chainguard/wolfi-base AS python-deps
USER root
RUN apk add --no-cache python-3.11 py3.11-pip
WORKDIR /build
COPY requirements-trace.txt ./
RUN python3.11 -m pip install --no-cache-dir --target=/opt/python -r requirements-trace.txt
RUN mkdir -p /data && chown 10001:10001 /data

FROM cgr.dev/chainguard/wolfi-base AS runtime
USER root
RUN apk add --no-cache python-3.11 openssl && ln -sf /usr/bin/python3.11 /usr/bin/python
RUN python3.11 - <<'PY'
from pathlib import Path
target = Path("/usr/share/licenses/third-party")
target.mkdir(parents=True, exist_ok=True)
for root in (Path("/usr/share/licenses"), Path("/usr/share/doc")):
    if root.exists():
        for source in root.rglob("*"):
            if not source.is_file() or target in source.parents:
                continue
            if not any(token in source.name.lower() for token in ("license", "copying", "notice", "copyright")):
                continue
            destination = target / source.relative_to(root.parent)
            if destination != source and not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(source.read_bytes())
PY
ARG HELMET_VERSION=0.1.3
ARG HELMET_REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/mojtaba-arvin/health-monitoring-helmet" org.opencontainers.image.title="Amin-Negar (سامانه ایمن‌نگر) Occupational Safety Monitoring Platform" org.opencontainers.image.version="${HELMET_VERSION}" org.opencontainers.image.revision="${HELMET_REVISION}"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/python:/app HELMET_CONTAINER_MODE=true HELMET_DEMO_MODE=true HELMET_NATIVE_RESOLVER_BIN=/usr/local/bin/helmet-py HELMET_DATA_IMPORT_ROOT=/data/research-imports HELMET_VERSION=${HELMET_VERSION}
WORKDIR /app
COPY --from=python-deps --chown=10001:10001 /opt/python /opt/python
COPY --from=python-deps --chown=10001:10001 /data /data
COPY --from=resolver-build --chown=10001:10001 /src/target/release/helmet-py /usr/local/bin/helmet-py
COPY --chown=10001:10001 LICENSE /usr/share/licenses/health-monitoring-helmet/LICENSE
COPY --chown=10001:10001 LICENSES /usr/share/licenses/health-monitoring-helmet/LICENSES
COPY --chown=10001:10001 api ./api
COPY --chown=10001:10001 dashboard ./dashboard
COPY --chown=10001:10001 sim ./sim
COPY --chown=10001:10001 profiles ./profiles
COPY --chown=10001:10001 central ./central
COPY --chown=10001:10001 gateway ./gateway
COPY --chown=10001:10001 observability ./observability
COPY --chown=10001:10001 tools ./tools
COPY --chown=10001:10001 schemas ./schemas
COPY --chown=10001:10001 docs/hardware/supported-matrix.yaml ./docs/hardware/supported-matrix.yaml
COPY --chown=10001:10001 crates/helmet-py/python ./crates/helmet-py/python
COPY --chown=10001:10001 container/seed_demo.py ./container/seed_demo.py
COPY --chown=10001:10001 container/demo_uplink.py ./container/demo_uplink.py
COPY --chown=10001:10001 container/volume.py ./container/volume.py
COPY --chown=10001:10001 container/entrypoint.py ./container/entrypoint.py
VOLUME ["/data"]
EXPOSE 8765 9443
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=3s --start-period=25s --retries=6 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2).read()"]
ENTRYPOINT ["python", "/app/container/entrypoint.py"]
