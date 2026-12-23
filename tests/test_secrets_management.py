from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / "deploy" / "secrets"
INSTALL_TOOLS = SECRETS / "install-tools.sh"
DECRYPT_HELPER = SECRETS / "decrypt-secrets.sh"


def tracked_text_files() -> list[tuple[str, str]]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    files: list[tuple[str, str]] = []
    for raw_path in result.stdout.split(b"\0"):
        if not raw_path:
            continue
        path = raw_path.decode("utf-8")
        content = (ROOT / path).read_bytes()
        if b"\0" in content or len(content) > 4_000_000:
            continue
        files.append((path, content.decode("utf-8", errors="replace")))
    return files


def secret_findings(files: list[tuple[str, str]]) -> list[str]:
    private_key = "-----BEGIN " + r"(?:(?:RSA|EC|OPENSSH|DSA) )?" + "PRIVATE KEY-----"
    age_identity = r"\bAGE" + r"-SECRET-KEY-[A-Z0-9-]{20,}\b"
    patterns = [
        re.compile(private_key),
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        re.compile(
            r"(?i)\b(?:authorization\s*:\s*bearer|api[_-]?key|access[_-]?token|client[_-]?secret|password(?!_sha256))\b"
            r"\s*[:=]\s*['\"]?(?!\$\{|development-only|local-dev-only|placeholder|local-test)"
            r"[A-Za-z0-9/+=._-]{12,}"
        ),
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        re.compile(age_identity),
    ]
    findings = []
    for path, content in files:
        if path == "tests/test_evidence_release.py":
            dummy_api_key = '{"api' + '_key":"supersecretcredentialvalue123"}'
            dummy_private_key = (
                "-----BEGIN " + "PRIVATE KEY-----" + r"\\nsecret-material\\n"
                + "-----END " + "PRIVATE KEY-----"
            )
            if dummy_api_key not in content or dummy_private_key not in content:
                findings.append(f"{path}: expected negative-test dummy fixtures changed")
            content = content.replace(dummy_api_key, "").replace(dummy_private_key, "")
        if path == "tests/test_worker_api_auth.py":
            dummy_worker_password = 'password="' + "worker-" + "password-123!" + '"'
            dummy_worker_password_variable = "password=" + "admin_" + "password"
            if (
                dummy_worker_password not in content
                or dummy_worker_password_variable not in content
            ):
                findings.append(f"{path}: expected local worker auth fixtures changed")
            content = content.replace(dummy_worker_password, 'password="local-test"')
            content = content.replace(dummy_worker_password_variable, "password=local-test")
        for pattern in patterns:
            if pattern.search(content):
                findings.append(f"{path}: matched {pattern.pattern}")
    return findings


class SecretsManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tool_temp = tempfile.TemporaryDirectory(prefix="helmet-secret-tools-")
        cls.tool_dir = Path(cls.tool_temp.name) / "bin"
        cls.tool_dir.mkdir()
        cls.sops = shutil.which("sops")
        cls.age_keygen = shutil.which("age-keygen")
        if cls.sops and cls.age_keygen:
            return

        if not shutil.which("go"):
            raise RuntimeError("Go is required in CI to install the pinned SOPS/age test tools")
        env = os.environ.copy()
        env["GOBIN"] = str(cls.tool_dir)
        install_result = subprocess.run(
            ["bash", str(INSTALL_TOOLS)],
            cwd=ROOT,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if install_result.returncode:
            raise RuntimeError(
                "Pinned SOPS/age tool installation failed "
                f"(exit {install_result.returncode}).\n"
                f"stdout:\n{install_result.stdout}\n"
                f"stderr:\n{install_result.stderr}"
            )
        cls.sops = str(cls.tool_dir / "sops")
        cls.age_keygen = str(cls.tool_dir / "age-keygen")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tool_temp.cleanup()

    def test_error_taxonomy_redaction_fixture_does_not_match_secret_scanner(self) -> None:
        relative_path = "crates/helmet-core/src/error_taxonomy.rs"
        content = (ROOT / relative_path).read_text(encoding="utf-8")
        self.assertIn('["db-password", "=", "secret-value"].concat()', content)
        self.assertEqual(secret_findings([(relative_path, content)]), [])

    def test_no_plaintext_secrets_in_repo_compose_or_build_artifacts(self) -> None:
        files = tracked_text_files()
        self.assertEqual(secret_findings(files), [])
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertNotRegex(compose, r"(?im)^\s*(?:password|api_token|secret)\s*:")
        self.assertNotIn("deploy/secrets", dockerfile)
        self.assertNotIn("runtime-secrets", dockerfile)

    def test_sops_encrypted_example_decrypts_only_with_external_key_material(self) -> None:
        with tempfile.TemporaryDirectory(prefix="helmet-sops-test-") as temporary:
            work = Path(temporary)
            home = work / "home"
            xdg = work / "xdg"
            home.mkdir()
            xdg.mkdir()
            key_file = work / "operator-age-identity.txt"
            generated = subprocess.run(
                [self.age_keygen, "-o", str(key_file)],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            key_file.chmod(0o600)
            recipient_match = re.search(r"Public key: (age1\S+)", generated.stdout + generated.stderr)
            self.assertIsNotNone(recipient_match, "age-keygen must emit a public recipient")
            recipient = recipient_match.group(1)

            dummy_token = "local-test-token-not-a-credential"
            dummy_password = "local-test-password-not-a-credential"
            template = (SECRETS / "app.secrets.yaml.example").read_text(encoding="utf-8")
            plaintext = template.replace("${HELMET_API_TOKEN}", dummy_token).replace(
                "${HELMET_DATABASE_PASSWORD}", dummy_password
            )
            source = work / "app.secrets.yaml"
            encrypted = work / "app.secrets.enc.yaml"
            source.write_text(plaintext, encoding="utf-8")

            base_env = os.environ.copy()
            base_env["PATH"] = str(self.tool_dir) + os.pathsep + base_env.get("PATH", "")
            base_env["HOME"] = str(home)
            base_env["XDG_CONFIG_HOME"] = str(xdg)
            for name in ("SOPS_AGE_KEY_FILE", "SOPS_AGE_KEY", "SOPS_AGE_KEY_CMD", "SOPS_AGE_RECIPIENTS"):
                base_env.pop(name, None)

            encrypted_result = subprocess.run(
                [self.sops, "--encrypt", "--age", recipient, "--input-type", "yaml", str(source)],
                check=True,
                capture_output=True,
                text=True,
                env=base_env,
                timeout=60,
            )
            encrypted.write_text(encrypted_result.stdout, encoding="utf-8")
            ciphertext = encrypted.read_text(encoding="utf-8")
            self.assertIn("sops:", ciphertext)
            self.assertIn("ENC[AES256_GCM", ciphertext)
            self.assertNotIn(dummy_token, ciphertext)
            self.assertNotIn(dummy_password, ciphertext)

            no_key = subprocess.run(
                [self.sops, "--decrypt", str(encrypted)],
                capture_output=True,
                text=True,
                env=base_env,
                timeout=60,
            )
            self.assertNotEqual(no_key.returncode, 0)
            self.assertNotIn(dummy_token, no_key.stdout + no_key.stderr)

            key_env = base_env.copy()
            key_env["SOPS_AGE_KEY_FILE"] = str(key_file)
            decrypted = subprocess.run(
                [self.sops, "--decrypt", str(encrypted)],
                check=True,
                capture_output=True,
                text=True,
                env=key_env,
                timeout=60,
            )
            self.assertIn(dummy_token, decrypted.stdout)
            self.assertIn(dummy_password, decrypted.stdout)

            output_dir = work / "runtime-secrets"
            subprocess.run(
                ["bash", str(DECRYPT_HELPER), str(encrypted), str(output_dir)],
                cwd=ROOT,
                env=key_env,
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            output_file = output_dir / "app.secrets.yaml"
            self.assertTrue(output_file.is_file())
            self.assertEqual(output_file.stat().st_mode & 0o777, 0o600)
            self.assertIn(dummy_token, output_file.read_text(encoding="utf-8"))

            inside_repo = ROOT / "deploy" / "secrets" / "runtime-secrets"
            refused = subprocess.run(
                ["bash", str(DECRYPT_HELPER), str(encrypted), str(inside_repo)],
                cwd=ROOT,
                env=key_env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotEqual(refused.returncode, 0)
            self.assertFalse(inside_repo.exists())

            with tempfile.TemporaryDirectory(prefix="in-repo-key-", dir=SECRETS) as key_directory:
                in_repo_key = Path(key_directory) / "operator-identity.txt"
                in_repo_key.write_text("not-a-real-key", encoding="utf-8")
                in_repo_key.chmod(0o600)
                in_repo_key_env = key_env.copy()
                in_repo_key_env["SOPS_AGE_KEY_FILE"] = str(in_repo_key)
                refused_key_output = work / "key-refusal-output"
                refused_key = subprocess.run(
                    ["bash", str(DECRYPT_HELPER), str(encrypted), str(refused_key_output)],
                    cwd=ROOT,
                    env=in_repo_key_env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertNotEqual(refused_key.returncode, 0)
                self.assertIn("Refusing to read private key material", refused_key.stderr)
                self.assertFalse(refused_key_output.exists())

    def test_local_development_uses_nonproduction_dummy_secrets(self) -> None:
        values = {}
        for line in (SECRETS / "dev.env.example").read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key] = value
        self.assertEqual(values["HELMET_ENV"], "development")
        for key in ("HELMET_API_TOKEN", "HELMET_DATABASE_PASSWORD"):
            self.assertIn("development-only-placeholder", values[key])
            self.assertNotIn("production", values[key].lower())

    def test_rotation_and_revocation_runbook_is_actionable(self) -> None:
        guide = (ROOT / "docs" / "security" / "secrets-management.md").read_text(encoding="utf-8")
        for required in (
            "age-keygen",
            "SOPS_AGE_KEY_FILE",
            "sops updatekeys --yes",
            "vault kv put",
            "vault kv destroy",
            "vault token revoke",
            "umask 077",
            "mode 0600",
            "audit",
            "old private key",
        ):
            self.assertIn(required, guide)

    def test_secret_scan_covers_all_tracked_files_and_container_context(self) -> None:
        files = tracked_text_files()
        paths = {path for path, _ in files}
        self.assertGreater(len(paths), 100)
        for required in (
            "Dockerfile",
            "compose.yaml",
            ".dockerignore",
            "container/entrypoint.py",
            "deploy/secrets/dev.env.example",
            "deploy/secrets/compose.secrets.yaml.example",
        ):
            self.assertIn(required, paths)

        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        for pattern in ("deploy/secrets/", "runtime-secrets/", "*.env", "*.key", "*.pem"):
            self.assertIn(pattern, dockerignore)
        local_gitignore = (SECRETS / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("runtime-secrets/", "*.yaml", "!*.yaml.example", "!*.enc.yaml", "*.key", "*.pem"):
            self.assertIn(pattern, local_gitignore)

        plan = json.loads((ROOT / "docs" / "plan" / "tasks" / "m4-requirements.json").read_text(encoding="utf-8"))
        secrets_task = next(task for task in plan["tasks"] if task["issue"] == 976)
        self.assertNotIn("docs/plan/tasks/m4-requirements.json", secrets_task["paths"])
        findings = secret_findings(files)
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
