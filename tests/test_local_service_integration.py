from __future__ import annotations

import json
import re
import subprocess
import time
import unittest
import uuid
from pathlib import Path

from integration.compose_harness import ComposeHarness, docker_compose_available

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "tests" / "integration"
COMPOSE_FILE = INTEGRATION / "compose.yaml"
MANIFEST_FILE = INTEGRATION / "container-manifest.json"


class LocalContainerStaticContractTests(unittest.TestCase):
    def test_container_versions_and_healthchecks_are_pinned(self) -> None:
        manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        services = {item["name"]: item for item in manifest["services"]}
        compose = COMPOSE_FILE.read_text(encoding="utf-8")

        self.assertEqual(services["postgres"]["image"], "postgres:17.12-trixie")
        self.assertEqual(services["postgres"]["version"], "17.12")
        self.assertEqual(
            services["mosquitto"]["image"], "eclipse-mosquitto:2.1.4-alpine"
        )
        self.assertEqual(services["mosquitto"]["protocol"], "MQTT 5.0")
        self.assertEqual(
            services["cache"]["image"], "valkey/valkey:9.2.2-alpine3.25"
        )
        self.assertEqual(services["cache"]["protocol"], "Redis Serialization Protocol RESP3")
        self.assertEqual(services["postgres"]["license"], "PostgreSQL License")
        self.assertEqual(services["mosquitto"]["license"], "EPL-2.0 / EDL-1.0")
        self.assertEqual(services["cache"]["license"], "BSD-3-Clause")
        self.assertIn("pg_isready", compose)
        self.assertIn("mosquitto_sub", compose)
        self.assertIn("valkey-cli", compose)
        self.assertIn("internal: true", compose)
        self.assertNotIn("ports:", compose)
        self.assertFalse(manifest["external_service_accounts_required"])
        self.assertFalse(manifest["runtime_dependencies_added"])


class LocalContainerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        if not docker_compose_available():
            raise unittest.SkipTest("Docker Engine and Compose v2 are unavailable")
        cls.compose = ComposeHarness()
        try:
            cls.compose.up("postgres", "mosquitto")
        except Exception:
            cls.compose.down()
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if hasattr(cls, "compose"):
                cls.compose.down()
        finally:
            super().tearDownClass()

    def test_database_integration_runs_without_external_service_account(self) -> None:
        table = f"contract_{uuid.uuid4().hex[:10]}"
        sql = (
            f"CREATE TEMP TABLE {table} (id INTEGER PRIMARY KEY, payload TEXT NOT NULL);"
            f"INSERT INTO {table} (id, payload) VALUES (1, 'alpha'), (2, 'beta');"
            f"SELECT COUNT(*) FROM {table};"
        )
        result = self.compose.run(
            "exec",
            "-T",
            "-e",
            "PGPASSWORD=local-only-test",
            "postgres",
            "psql",
            "-h",
            "127.0.0.1",
            "-U",
            "helmet",
            "-d",
            "helmet_test",
            "-v",
            "ON_ERROR_STOP=1",
            "-At",
            "-c",
            sql,
        )
        self.assertEqual(result.stdout.strip().splitlines()[-1], "2")

    def test_mqtt_broker_integration_covers_connect_publish_replay_and_disconnect(
        self,
    ) -> None:
        topic = f"helmet/integration/{uuid.uuid4().hex}"
        subscriber = self.compose.popen(
            "mosquitto",
            "mosquitto_sub",
            "-h",
            "127.0.0.1",
            "-V",
            "mqttv5",
            "-t",
            topic,
            "-C",
            "1",
            "-W",
            "10",
        )
        try:
            time.sleep(1.0)
            if subscriber.poll() is not None:
                stdout, stderr = subscriber.communicate()
                self.fail(f"MQTT subscriber exited before publish: {stdout} {stderr}")
            self.compose.exec(
                "mosquitto",
                "mosquitto_pub",
                "-h",
                "127.0.0.1",
                "-V",
                "mqttv5",
                "-t",
                topic,
                "-m",
                "live-publish",
                "-q",
                "1",
            )
            stdout, stderr = subscriber.communicate(timeout=12)
            self.assertEqual(subscriber.returncode, 0, stderr)
            self.assertEqual(stdout.strip(), "live-publish")
        finally:
            if subscriber.poll() is None:
                subscriber.terminate()
                subscriber.wait(timeout=3)

        self.compose.exec(
            "mosquitto",
            "mosquitto_pub",
            "-h",
            "127.0.0.1",
            "-V",
            "mqttv5",
            "-t",
            topic,
            "-m",
            "retained-replay",
            "-q",
            "1",
            "-r",
        )
        for _ in range(2):
            replay = self.compose.exec(
                "mosquitto",
                "mosquitto_sub",
                "-h",
                "127.0.0.1",
                "-V",
                "mqttv5",
                "-t",
                topic,
                "-C",
                "1",
                "-W",
                "5",
                timeout=10,
            )
            self.assertEqual(replay.stdout.strip(), "retained-replay")

    def test_optional_redis_adapter_is_contract_tested_without_becoming_mandatory_runtime(
        self,
    ) -> None:
        manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        cache = next(item for item in manifest["services"] if item["name"] == "cache")
        self.assertTrue(cache["optional"])
        self.assertEqual(cache["compose_profile"], "cache")

        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        project_section = re.search(
            r"(?ms)^\[project\]\n(.*?)(?=^\[|\Z)", pyproject
        )
        self.assertIsNotNone(project_section)
        dependencies = re.search(
            r"(?ms)^dependencies\s*=\s*\[(.*?)\]",
            project_section.group(1),
        )
        self.assertIsNotNone(dependencies)
        self.assertNotRegex(dependencies.group(1).lower(), r"\b(redis|valkey)\b")

        self.compose.up("cache", profile="cache")
        adapter = RedisProtocolCacheAdapter(self.compose)
        key = f"helmet:contract:{uuid.uuid4().hex}"
        adapter.set(key, "local-value", 30)
        self.assertEqual(adapter.get(key), "local-value")
        self.assertGreater(adapter.ttl(key), 0)
        self.assertEqual(adapter.delete(key), 1)
        self.assertIsNone(adapter.get(key))

    def test_integration_cleanup_leaves_no_shared_state_between_runs(self) -> None:
        disposable = ComposeHarness()
        try:
            disposable.up("postgres")
        finally:
            disposable.down()

        for resource_kind in ("container", "volume", "network"):
            self.assertEqual(
                disposable.resource_ids(resource_kind),
                [],
                f"leftover {resource_kind} resources for {disposable.project_name}",
            )


class RedisProtocolCacheAdapter:
    """Test-only RESP3 cache adapter; it is not imported by application runtime."""

    def __init__(self, compose: ComposeHarness) -> None:
        self.compose = compose

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self.compose.exec(
            "cache", "valkey-cli", "-3", "SET", key, value, "EX", str(ttl_seconds)
        )

    def get(self, key: str) -> str | None:
        result = self.compose.exec("cache", "valkey-cli", "-3", "GET", key)
        value = result.stdout.strip()
        return value or None

    def ttl(self, key: str) -> int:
        result = self.compose.exec("cache", "valkey-cli", "-3", "TTL", key)
        return int(result.stdout.strip())

    def delete(self, key: str) -> int:
        result = self.compose.exec("cache", "valkey-cli", "-3", "DEL", key)
        return int(result.stdout.strip())
