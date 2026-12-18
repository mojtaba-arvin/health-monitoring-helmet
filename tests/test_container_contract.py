from __future__ import annotations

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

    def test_offline_smoke_checks_replay_after_restart(self):
        smoke = (ROOT / "container" / "smoke.sh").read_text(encoding="utf-8")
        self.assertIn("--network none", smoke)
        self.assertIn("docker stop", smoke)
        self.assertIn("docker start", smoke)
        self.assertIn("assert len(events) == 5", smoke)


if __name__ == "__main__":
    unittest.main()
