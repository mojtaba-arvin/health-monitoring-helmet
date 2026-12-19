FROM rust:1.83-bookworm AS resolver-build
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY crates ./crates
RUN cargo build --locked --release -p helmet-py

FROM python:3.11-slim-bookworm AS python-deps
WORKDIR /build
COPY requirements-trace.txt .
RUN python -m pip install --no-cache-dir --prefix=/opt/python -r requirements-trace.txt

FROM python:3.11-slim-bookworm AS runtime
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends openssl \
    && rm -rf /var/lib/apt/lists/*
ARG HELMET_VERSION=0.1.3
ARG HELMET_REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/mojtaba-arvin/health-monitoring-helmet" org.opencontainers.image.title="Health Monitoring Helmet" org.opencontainers.image.version="${HELMET_VERSION}" org.opencontainers.image.revision="${HELMET_REVISION}"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app HELMET_CONTAINER_MODE=true HELMET_DEMO_MODE=true HELMET_NATIVE_RESOLVER_BIN=/usr/local/bin/helmet-py HELMET_VERSION=${HELMET_VERSION}
WORKDIR /app
COPY --from=python-deps /opt/python /usr/local
RUN rm -rf /usr/local/lib/python3.11/site-packages/pip /usr/local/lib/python3.11/site-packages/pip-*.dist-info /usr/local/lib/python3.11/site-packages/setuptools /usr/local/lib/python3.11/site-packages/setuptools-*.dist-info /usr/local/lib/python3.11/site-packages/wheel /usr/local/lib/python3.11/site-packages/wheel-*.dist-info /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.11
COPY --from=resolver-build /src/target/release/helmet-py /usr/local/bin/helmet-py
COPY dashboard ./dashboard
COPY central ./central
COPY gateway ./gateway
COPY tools ./tools
COPY schemas ./schemas
COPY docs/hardware/supported-matrix.yaml ./docs/hardware/supported-matrix.yaml
COPY crates/helmet-py/python ./crates/helmet-py/python
COPY container/seed_demo.py ./container/seed_demo.py
COPY container/demo_uplink.py ./container/demo_uplink.py
COPY container/volume.py ./container/volume.py
COPY container/entrypoint.sh /usr/local/bin/helmet-entrypoint
RUN groupadd --gid 10001 helmet && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin helmet && mkdir -p /data && chown -R 10001:10001 /data && chmod 0755 /usr/local/bin/helmet-entrypoint /usr/local/bin/helmet-py
VOLUME ["/data"]
EXPOSE 8765 9443
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=3s --start-period=25s --retries=6 CMD ["python", "-c", "import ssl,urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2).read(); context=ssl.create_default_context(cafile='/data/secrets/ca.crt'); urllib.request.urlopen('https://127.0.0.1:9443/healthz', context=context, timeout=2).read()"]
ENTRYPOINT ["/usr/local/bin/helmet-entrypoint"]
