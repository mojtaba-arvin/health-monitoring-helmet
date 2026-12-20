from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PullAndRunProductContractTests(unittest.TestCase):
    def test_readme_matches_published_v013_release(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Latest published release: v0.1.3", readme)
        self.assertIn("/releases/tag/v0.1.3", readme)
        self.assertIn("pin the exact `0.1.3` release tag", readme)
        self.assertIn("The stable tag is a convenience pointer, not an immutable version.", readme)
        self.assertIn("sha256:51f305c352c2767c4f90542d769f00248c7da5d6ceba69117eb506b8badb1af1", readme)
        self.assertIn("b633b80a9c184594863cb5450e4aedf00e81fafb", readme)
        self.assertIn(
            "sha256:51f305c352c2767c4f90542d769f00248c7da5d6ceba69117eb506b8badb1af1",
            readme,
        )
        self.assertIn(
            "/releases/download/v0.1.3/release-manifest.json",
            readme,
        )
        self.assertIn(
            "The published v0.1.3 application image targets **linux/amd64**",
            readme,
        )
        self.assertIn("The v0.1.3 image contains metadata-only catalog entries", readme)
        self.assertNotIn("release will be published", readme)
        self.assertNotIn("source changes for v0.1.3 are not yet published", readme)
        self.assertNotIn("/releases/download/v0.1.1/release-manifest.json", readme)

    def test_readme_has_source_free_docker_run_and_compose_paths(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docker run -d", readme)
        self.assertIn("ghcr.io/mojtaba-arvin/health-monitoring-helmet:stable", readme)
        self.assertIn("pull-and-run, backup, restore and update guide", readme)
        self.assertIn("docker compose up -d", readme)
        self.assertIn("127.0.0.1:9443:9443", readme)
        self.assertIn("/responder/", readme)

    def test_compose_uses_persistent_hardened_local_service(self):
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        for value in ("helmet-data:/data", "read_only: true", "cap_drop:", "no-new-privileges:true",
                      "127.0.0.1:8765:8765", "127.0.0.1:9443:9443", "https://127.0.0.1:9443/healthz", "restart: unless-stopped", "mem_limit: 1g", "cpus: 2.0", "pids_limit: 256"):
            self.assertIn(value, compose)
        self.assertIn("default:\n    internal: true", compose)

    def test_image_contains_runtime_and_native_resolver(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("COPY --from=resolver-build", dockerfile)
        self.assertIn("COPY --chown=10001:10001 dashboard ./dashboard", dockerfile)
        self.assertIn("COPY --chown=10001:10001 central ./central", dockerfile)
        self.assertIn("COPY --chown=10001:10001 gateway ./gateway", dockerfile)
        self.assertIn("COPY --chown=10001:10001 container/demo_uplink.py", dockerfile)
        self.assertIn("apk add --no-cache python-3.11 openssl", dockerfile)
        self.assertIn("COPY --chown=10001:10001 central ./central", dockerfile)
        self.assertIn("COPY --chown=10001:10001 container/demo_uplink.py", dockerfile)
        self.assertIn("EXPOSE 8765 9443", dockerfile)
        self.assertIn("https://127.0.0.1:9443/healthz", dockerfile)
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertIn("HELMET_DEMO_MODE=true", dockerfile)

    def test_product_startup_runs_local_central_tls_and_synthetic_uplink(self):
        entrypoint = (ROOT / "container/entrypoint.sh").read_text(encoding="utf-8")
        smoke = (ROOT / "container/smoke.sh").read_text(encoding="utf-8")
        self.assertIn("python -m central.server", entrypoint)
        self.assertIn("python /app/container/demo_uplink.py", entrypoint)
        self.assertIn("CENTRAL_BROWSER_ORIGINS=http://127.0.0.1:8765", entrypoint)
        self.assertIn("CENTRAL_API_ORIGIN=https://127.0.0.1:9443", entrypoint)
        self.assertIn("/v1/stream?site_id=local-demo-site", smoke)
        self.assertIn("/v1/incidents", smoke)
        self.assertIn("/responder/", smoke)

    def test_backup_restore_includes_central_state_and_preserves_identity(self):
        volume = (ROOT / "container/volume.py").read_text(encoding="utf-8")
        tests = (ROOT / "tests/test_container_volume.py").read_text(encoding="utf-8")
        self.assertIn('"central.sqlite3"', volume)
        self.assertIn('"central-demo-sequence"', volume)
        self.assertIn("original local identity bundle", volume)
        self.assertIn("test_central_database_and_demo_cursor_restore_with_existing_identity", tests)
    def test_release_workflow_publishes_sbom_provenance_and_immutable_version(self):
        workflow = (ROOT / ".github/workflows/product-release.yml").read_text(encoding="utf-8")
        self.assertIn("--sbom=true", workflow)
        self.assertIn("--provenance=mode=max", workflow)
        self.assertIn("Refuse to overwrite an existing versioned OCI image", workflow)
        self.assertIn("release-manifest.sha256", workflow)

    def test_product_release_runs_after_authorized_merge_gate_main_guard(self):
        workflow = (ROOT / ".github/workflows/product-release.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.workflow_run.event == 'push'", workflow)
        self.assertIn("github.event.workflow_run.event == 'workflow_run'", workflow)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
        self.assertIn("types: [completed]", workflow)
        self.assertIn('if [[ "$MAIN_SHA" != "$EVENT_SHA" ]]', workflow)
        self.assertNotIn("workflow_dispatch:", workflow)
        self.assertIn("manual dispatch stays excluded", workflow)

    def test_responder_browser_e2e_is_path_scoped_and_uses_local_chromium(self):
        workflow = (ROOT / ".github" / "workflows" / "ci-responder-e2e.yml").read_text(encoding="utf-8")
        self.assertIn('"dashboard/responder/**"', workflow)
        self.assertIn("playwright install --with-deps chromium", workflow)
        self.assertIn("tests/e2e", workflow)
        self.assertIn("contents: read", workflow)

    def test_offline_demo_dispatches_only_through_fake_notification_adapter(self):
        demo = (ROOT / "container" / "demo_uplink.py").read_text(encoding="utf-8")
        self.assertIn("FakeNotificationAdapter()", demo)
        self.assertIn("NotificationOutbox(INCIDENT_MANAGER)", demo)
        self.assertIn("dispatch_once", demo)
        self.assertIn("dispatch_notifications()", demo)

    def test_product_version_and_bundled_sensor_metadata_are_consistent(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        package = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        smoke = (ROOT / "container/smoke.sh").read_text(encoding="utf-8")
        matrix = (ROOT / "docs/hardware/supported-matrix.yaml").read_text(encoding="utf-8")
        self.assertEqual(version, "0.1.3")
        self.assertIn('version = "0.1.3"', package)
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
                       "docker volume rm helmet-data", "offline", "0.1.3"):
            self.assertIn(phrase, guide)


if __name__ == "__main__":
    unittest.main()
