from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PullAndRunProductContractTests(unittest.TestCase):
    def test_readme_has_source_free_docker_run_and_compose_paths(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docker run -d", readme)
        self.assertIn("ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable", readme)
        self.assertIn("pull-and-run, backup, restore and update guide", readme)
        self.assertIn("docker compose up -d", readme)

    def test_compose_uses_persistent_hardened_local_service(self):
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        for value in ("helmet-data:/data", "read_only: true", "cap_drop:", "no-new-privileges:true",
                      "127.0.0.1:8765:8765", "restart: unless-stopped"):
            self.assertIn(value, compose)

    def test_image_contains_runtime_and_native_resolver(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY --from=resolver-build", dockerfile)
        self.assertIn("COPY dashboard ./dashboard", dockerfile)
        self.assertIn("COPY gateway ./gateway", dockerfile)
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertIn("HELMET_DEMO_MODE=true", dockerfile)

    def test_release_workflow_publishes_sbom_provenance_and_immutable_version(self):
        workflow = (ROOT / ".github/workflows/product-release.yml").read_text(encoding="utf-8")
        self.assertIn("--sbom=true", workflow)
        self.assertIn("--provenance=mode=max", workflow)
        self.assertIn("Refuse to overwrite an existing versioned OCI image", workflow)
        self.assertIn("release-manifest.sha256", workflow)

    def test_product_version_and_bundled_sensor_metadata_are_consistent(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        package = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        smoke = (ROOT / "container/smoke.sh").read_text(encoding="utf-8")
        matrix = (ROOT / "docs/hardware/supported-matrix.yaml").read_text(encoding="utf-8")
        self.assertEqual(version, "0.1.2")
        self.assertIn('version = "0.1.2"', package)
        self.assertIn("bosch.bme280.environment", smoke)
        self.assertIn("bosch.bme280.environment", matrix)

    def test_clean_network_smoke_covers_offline_restart_and_backup_restore(self):
        smoke = (ROOT / "container/smoke.sh").read_text(encoding="utf-8")
        self.assertIn("--network none", smoke)
        self.assertIn("docker stop", smoke)
        self.assertIn("docker start", smoke)
        self.assertIn("volume.py backup", smoke)
        self.assertIn("volume.py restore", smoke)
        self.assertIn("first-run-credentials.txt", smoke)

    def test_lifecycle_guide_documents_backup_restore_and_destructive_reset(self):
        guide = (ROOT / "docs/deployment/pull-and-run.md").read_text(encoding="utf-8")
        for phrase in ("## Backup and restore", "## Update", "## Stop, reset and uninstall",
                       "docker volume rm helmet-data", "offline"):
            self.assertIn(phrase, guide)


if __name__ == "__main__":
    unittest.main()
