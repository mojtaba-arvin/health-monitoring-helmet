FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY api/ ./api/
COPY central/ ./central/
COPY gateway/ ./gateway/
COPY observability/ ./observability/
COPY tools/dr/ ./tools/dr/
RUN useradd --uid 10001 --create-home central && mkdir -p /data && chown -R central:central /app /data
USER 10001:10001
ENV CENTRAL_DB_PATH=/data/central.sqlite3
EXPOSE 9443
CMD ["python", "-m", "central.server"]
