from __future__ import annotations

import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ContainerProductContractTests(unittest.TestCase):
    def test_image_builds_native_resolver_and_pins_runtime_dependencies(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("cargo build --locked --release -p helmet-py", dockerfile)
        self.assertIn("requirements-trace.txt", dockerfile)
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertIn("HELMET_NATIVE_RESOLVER_BIN=/usr/local/bin/helmet-py", dockerfile)

    def test_runtime_entrypoint_does_not_install_or_compile(self):
        entrypoint = (ROOT / "container" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("python /app/container/seed_demo.py", entrypoint)
        self.assertIn("first-run-credentials.txt", entrypoint)
        self.assertNotIn("pip install", entrypoint)
        self.assertNotIn("cargo build", entrypoint)
        self.assertNotIn("apt-get", entrypoint)

    def test_runtime_entrypoint_sanitizes_glibc_locale_environment(self):
        shell_entrypoint = (ROOT / "container" / "entrypoint.sh").read_text(encoding="utf-8")
        python_entrypoint = (ROOT / "container" / "entrypoint.py").read_text(encoding="utf-8")
        self.assertIn("export LANG=C LC_ALL=C", shell_entrypoint)
        self.assertIn('"LANG": "C"', python_entrypoint)
        self.assertIn('"LC_ALL": "C"', python_entrypoint)

    def test_compose_is_loopback_only_and_persistent(self):
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:8765:8765", compose)
        self.assertIn("helmet-data:/data", compose)
        self.assertIn("read_only: true", compose)
        self.assertIn("no-new-privileges:true", compose)

    def test_demo_seed_contains_only_synthetic_non_human_records(self):
        seed = (ROOT / "container" / "seed_demo.py").read_text(encoding="utf-8")
        self.assertIn('"source_class": "synthetic"', seed)
        self.assertIn('"human_data": False', seed)
        self.assertIn('"unavailable"', seed)
        self.assertIn('"fault"', seed)
        self.assertIn('"stale"', seed)

    def test_volume_lifecycle_uses_sqlite_snapshots_and_stopped_restore(self):
        volume = (ROOT / "container" / "volume.py").read_text(encoding="utf-8")
        self.assertIn("source_db.backup(target_db)", volume)
        self.assertIn("os.getpid() != 1", volume)
        self.assertIn("manifest.json", volume)
        self.assertIn("first-run-credentials.txt", volume)

    def test_versioned_hardware_catalog_is_bundled_and_exposed(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        dashboard = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        matrix = json.loads((ROOT / "docs" / "hardware" / "supported-matrix.yaml").read_text(encoding="utf-8"))
        self.assertIn("COPY --chown=10001:10001 docs/hardware/supported-matrix.yaml ./docs/hardware/supported-matrix.yaml", dockerfile)
        self.assertIn('HARDWARE_CATALOG = ROOT.parent / "docs" / "hardware" / "supported-matrix.yaml"', server)
        self.assertIn('path == "/v1/hardware/catalog"', server)
        self.assertIn('href="/v1/hardware/catalog"', dashboard)
        self.assertEqual(matrix["catalog_version"], "0.1.0")
        self.assertEqual(len(matrix["profiles"]), 4)
        self.assertIn("nrf52840-dongle-compile-only", {profile["profile_id"] for profile in matrix["profiles"]})
        self.assertEqual(len(matrix["bundled_driver_catalog"]["entries"]), 4)

    def test_runtime_and_dependency_stages_use_wolfi_python_311_base(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(dockerfile.count("FROM cgr.dev/chainguard/wolfi-base"), 2)
        self.assertIn("apk add --no-cache python-3.11 py3.11-pip", dockerfile)
        self.assertIn("apk add --no-cache python-3.11 openssl", dockerfile)
        self.assertNotIn("python:3.11-slim-", dockerfile)

    def test_sigterm_shutdown_is_checked_by_container_smoke(self):
        server = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        smoke = (ROOT / "container" / "smoke.sh").read_text(encoding="utf-8")
        self.assertIn("signal.signal(signal.SIGTERM, terminate)", server)
        self.assertIn("raise SystemExit(0)", server)
        self.assertIn('docker stop --time 10 "$NAME"', smoke)
        self.assertIn("{{.State.ExitCode}}", smoke)
        self.assertIn('[ "$EXIT_CODE" = "0" ]', smoke)

    def test_operator_dashboard_surfaces_lifecycle_workflows_in_both_locales(self):
        dashboard = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        english = (ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8")
        persian = (ROOT / "dashboard" / "i18n" / "fa.json").read_text(encoding="utf-8")
        guide = (ROOT / "docs" / "product" / "OPERATIONS.md").read_text(encoding="utf-8")
        for token in ("maintenance-title", "volume.py diagnose", "volume.py backup",
                      "volume.py restore", "docker compose logs", "docker volume rm"):
            self.assertIn(token, dashboard)
        for token in ("volume.py diagnose", "volume.py backup", "volume.py restore",
                      "docker compose logs", "docker volume rm"):
            self.assertIn(token, guide)
        self.assertIn("maintenance.title", english)
        self.assertIn("maintenance.title", persian)

    def test_offline_smoke_checks_replay_after_restart(self):
        smoke = (ROOT / "container" / "smoke.sh").read_text(encoding="utf-8")
        self.assertIn("--network none", smoke)
        self.assertIn("docker stop", smoke)
        self.assertIn("docker start", smoke)
        self.assertIn("assert len(events) == 5", smoke)


if __name__ == "__main__":
    unittest.main()
