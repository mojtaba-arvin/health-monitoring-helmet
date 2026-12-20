from __future__ import annotations
import json, tempfile, unittest
from datetime import date
from pathlib import Path
from tools.supply_chain.check_grype_report import validate_report as validate_grype_report
from tools.supply_chain.check_sbom import validate_sbom
from tools.supply_chain.evidence import create_manifest, verify_manifest
from tools.supply_chain.notices import collect_cargo_notices, verify_notice_bundle

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 20)


class SupplyChainSecurityTests(unittest.TestCase):
    def policy(self):
        return {"schema_version": 1, "allowed_spdx_ids": ["Apache-2.0", "MIT", "MPL-2.0"], "allowed_spdx_exceptions": ["LLVM-exception"], "exceptions": []}

    def sbom(self, license_id="MIT"):
        return {"spdxVersion": "SPDX-2.3", "SPDXID": "SPDXRef-DOCUMENT", "documentNamespace": "https://spdx.org/spdxdocs/test-0000000000000000000000000000000000000000000000000000000000000000", "packages": [{"name": "example", "versionInfo": "1.2.3", "SPDXID": "SPDXRef-example", "licenseDeclared": license_id}]}

    def grype_report(self, severity="Low", vulnerability_id="GHSA-0000-0000-0000", package="example", fixed=()):
        return {"matches": [{"vulnerability": {"id": vulnerability_id, "severity": severity, "fix": {"versions": list(fixed)}}, "artifact": {"name": package, "version": "1.2.3"}}]}

    def exceptions(self, *items): return {"schema_version": 1, "exceptions": list(items)}

    def test_sbom_requires_spdx_23_and_allowlisted_license_expressions(self):
        self.assertEqual(validate_sbom(self.sbom("MIT OR Apache-2.0"), self.policy(), today=TODAY), [])
        self.assertTrue(any("not allowlisted" in e for e in validate_sbom(self.sbom("GPL-3.0-only"), self.policy(), today=TODAY)))
        invalid = self.sbom(); invalid["spdxVersion"] = "SPDX-2.2"
        self.assertTrue(any("SPDX-2.3" in e for e in validate_sbom(invalid, self.policy(), today=TODAY)))

    def test_license_exceptions_are_exact_and_time_bounded(self):
        policy = self.policy()
        policy["exceptions"] = [{
            "package": "example",
            "version": "1.2.3",
            "license": "GPL-3.0-only",
            "expires_on": "2027-01-10",
            "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/975",
            "rationale": "Upstream license metadata needs verification before the next release.",
        }]
        self.assertEqual(validate_sbom(self.sbom("GPL-3.0-only"), policy, today=TODAY), [])
        policy["exceptions"][0]["expires_on"] = "2027-01-20"
        self.assertTrue(any("within 30 days" in error for error in validate_sbom(self.sbom("GPL-3.0-only"), policy, today=TODAY)))

    def test_scoped_license_exception_only_applies_to_matching_sbom_scope(self):
        policy = self.policy()
        policy["exceptions"] = [{
            "package": "example",
            "version": "1.2.3",
            "license": "LicenseRef-scancode-ietf",
            "scope": "container-image",
            "expires_on": "2027-01-10",
            "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/975",
            "rationale": "The exact runtime metadata source is under review and time bounded.",
        }]
        sbom = self.sbom("LicenseRef-scancode-ietf")
        self.assertTrue(any("not allowlisted" in error for error in validate_sbom(sbom, policy, today=TODAY, scope="source-cargo")))
        self.assertEqual(validate_sbom(sbom, policy, today=TODAY, scope="container-image"), [])

    def test_file_only_spdx_inventory_is_not_accepted_as_dependency_sbom(self):
        sbom = self.sbom()
        sbom["packages"] = [{
            "name": "source-file",
            "SPDXID": "SPDXRef-file",
            "primaryPackagePurpose": "FILE",
        }]
        self.assertTrue(any("file-only inventories" in error for error in validate_sbom(sbom, self.policy(), today=TODAY)))

    def test_container_aggregate_package_is_excluded_but_components_are_checked(self):
        sbom = self.sbom()
        sbom["packages"] = [
            {"name": "helmet-local", "versionInfo": "scan", "SPDXID": "SPDXRef-container", "primaryPackagePurpose": "CONTAINER", "licenseDeclared": "NOASSERTION"},
            {"name": "runtime-library", "versionInfo": "1.2.3", "SPDXID": "SPDXRef-runtime", "licenseDeclared": "MIT"},
        ]
        self.assertEqual(validate_sbom(sbom, self.policy(), today=TODAY), [])
        sbom["packages"][1]["licenseDeclared"] = "GPL-3.0-only"
        self.assertTrue(any("not allowlisted" in error for error in validate_sbom(sbom, self.policy(), today=TODAY)))

    def test_syft_image_sbom_namespace_is_bound_to_exact_image_digest(self):
        from tools.supply_chain.normalize_syft_sbom import normalize_document
        sbom = self.sbom()
        sbom["documentNamespace"] = "https://anchore.com/syft/image/random-id"
        digest = "sha256:" + "a" * 64
        normalized = normalize_document(sbom, digest)
        self.assertEqual(normalized["documentNamespace"], "https://spdx.org/spdxdocs/health-monitoring-helmet-image-" + "a" * 64)
        self.assertIn("Tool: helmet-syft-spdx-normalizer", normalized["creationInfo"]["creators"])

    def test_container_image_retains_upstream_runtime_license_notices(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("/usr/share/licenses/third-party", dockerfile)
        self.assertIn("/usr/share/doc", dockerfile)
        self.assertIn("COPY --chown=10001:10001 LICENSES", dockerfile)

    def test_source_file_inventory_and_cargo_dependency_sbom_are_separate(self):
        source = (ROOT / ".github" / "workflows" / "supply-chain.yml").read_text(encoding="utf-8")
        self.assertIn("output-file: source-files.sbom.spdx.json", source)
        self.assertIn("--output source-cargo.sbom.spdx.json", source)
        self.assertIn("check_sbom.py source-cargo.sbom.spdx.json --policy security/license-policy.json --scope source-cargo", source)
        self.assertIn("sbom: source-cargo.sbom.spdx.json", source)
        self.assertIn("source-files.sbom.spdx.json", source)


    def test_cargo_spdx_packages_include_purls_for_vulnerability_matching(self):
        from tools.firmware_matrix import build_spdx
        metadata = {
            "packages": [{
                "id": "demo-crate 1.2.3 (registry+https://github.com/rust-lang/crates.io-index)",
                "name": "demo-crate",
                "version": "1.2.3",
                "source": "registry+https://github.com/rust-lang/crates.io-index",
                "license": "MIT OR Apache-2.0",
                "targets": [{"kind": ["lib"]}],
            }],
            "resolve": {"root": None, "nodes": []},
        }
        sbom = build_spdx(metadata, "2026-12-20T00:00:00Z")
        references = sbom["packages"][0]["externalRefs"]
        self.assertIn("pkg:cargo/demo-crate@1.2.3", [item["referenceLocator"] for item in references])

    def test_nist_public_domain_alias_is_mapped_to_exact_packages_and_official_sources(self):
        policy = self.policy()
        policy["allowed_non_spdx_license_tokens"] = {
            "NIST-PD": {
                "policy_url": "https://www.nist.gov/nist-research-library/library-faqs",
                "rationale": "NIST publications are generally public domain in the United States.",
                "packages": [{"name": "PQC-MLDSA", "version": "1-r0", "source_url": "https://csrc.nist.gov/pubs/fips/204/final"}],
            }
        }
        sbom = self.sbom("NIST-PD")
        sbom["packages"][0]["name"] = "PQC-MLDSA"
        sbom["packages"][0]["versionInfo"] = "1-r0"
        self.assertEqual(validate_sbom(sbom, policy, today=TODAY), [])
        sbom["packages"][0]["name"] = "unreviewed-package"
        self.assertTrue(any("exact package and authoritative source mapping" in e for e in validate_sbom(sbom, policy, today=TODAY)))

    def test_non_spdx_ietf_license_ref_requires_exact_time_bounded_exception(self):
        policy = self.policy()
        policy["exceptions"] = [{
            "package": "PQC-RFC-10024",
            "version": "1-r0",
            "license": "LicenseRef-scancode-ietf",
            "expires_on": "2027-01-19",
            "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/975",
            "rationale": "Verify the exact bundled RFC and IETF Trust notice before accepting this custom license reference.",
        }]
        sbom = self.sbom("LicenseRef-scancode-ietf")
        sbom["packages"][0]["name"] = "PQC-RFC-10024"
        sbom["packages"][0]["versionInfo"] = "1-r0"
        self.assertEqual(validate_sbom(sbom, policy, today=TODAY), [])
        sbom["packages"][0]["name"] = "different-package"
        self.assertTrue(any("not allowlisted" in e for e in validate_sbom(sbom, policy, today=TODAY)))

    def test_sbom_rejects_unresolved_license_without_exact_exception(self):
        self.assertTrue(any("unresolved" in e for e in validate_sbom(self.sbom("NOASSERTION"), self.policy(), today=TODAY)))

    def test_high_critical_findings_fail_or_require_a_documented_scoped_exception(self):
        self.assertTrue(any("CRITICAL" in e for e in validate_grype_report(self.grype_report("Critical"), self.exceptions(), today=TODAY)))
        self.assertTrue(any("has a fix" in e for e in validate_grype_report(self.grype_report("High", fixed=("1.2.4",)), self.exceptions(), today=TODAY)))

    def test_unfixed_high_requires_exact_time_bounded_issue_backed_exception(self):
        report = self.grype_report("High", "CVE-2026-1234", "example")
        self.assertTrue(any("requires a time-bounded" in e for e in validate_grype_report(report, self.exceptions(), today=TODAY)))
        exception = {"vulnerability_id": "CVE-2026-1234", "package": "example", "severity": "HIGH", "expires_on": "2027-01-10", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/975", "rationale": "No vendor fix is available; isolate the affected optional component."}
        self.assertEqual(validate_grype_report(report, self.exceptions(exception), today=TODAY), [])

    def test_grype_rejects_unused_exceptions(self):
        exception = {"vulnerability_id": "CVE-2026-1234", "package": "example", "severity": "HIGH", "expires_on": "2026-12-19", "issue": "https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/975", "rationale": "No vendor fix is available; isolate the affected optional component."}
        self.assertTrue(any("unused" in e for e in validate_grype_report(self.grype_report(), self.exceptions(exception), today=TODAY)))

    def test_scan_artifacts_bind_exact_source_and_package_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); sbom = root / "sbom.spdx.json"; scan = root / "grype.json"; manifest = root / "evidence.json"
            sbom.write_text(json.dumps(self.sbom()), encoding="utf-8"); scan.write_text(json.dumps(self.grype_report()), encoding="utf-8")
            source_sha, package_digest = "a" * 40, "sha256:" + "b" * 64
            create_manifest(source_sha=source_sha, package_kind="container-image-config", package_digest=package_digest, sbom_path=sbom, scan_path=scan, scanner_version="v0.124.0", output_path=manifest)
            self.assertEqual(verify_manifest(manifest, expected_source_sha=source_sha, expected_package_digest=package_digest), [])
            scan.write_text("tampered", encoding="utf-8")
            self.assertTrue(any("scan SHA-256" in e for e in verify_manifest(manifest)))

    def test_license_policy_preserves_file_level_third_party_notices(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); (root / "LICENSE").write_text("Project license text", encoding="utf-8")
            (root / "LICENSES").mkdir(); (root / "LICENSES" / "README.md").write_text("License map", encoding="utf-8")
            package_root = root / "registry" / "example-1.2.3"; package_root.mkdir(parents=True)
            manifest = package_root / "Cargo.toml"; manifest.write_text("[package]\nname='example'\n", encoding="utf-8")
            (package_root / "LICENSE-MIT").write_text("Upstream MIT notice", encoding="utf-8")
            metadata = {"packages": [{"name": "example", "version": "1.2.3", "manifest_path": str(manifest), "license": "MIT", "license_file": None, "source": "registry+https://example.invalid"}]}
            output = root / "dist"; manifest_path, markdown_path = collect_cargo_notices(metadata, output, root)
            self.assertTrue(manifest_path.is_file()); self.assertTrue(markdown_path.is_file())
            self.assertEqual(verify_notice_bundle(manifest_path), [])
            bundle = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(bundle["project_notice_files"]), 2)
            copied = bundle["packages"][0]["notice_files"]; self.assertEqual(len(copied), 1)
            self.assertIn("LICENSE-MIT", copied[0]["path"])
            (output / copied[0]["path"]).write_text("changed", encoding="utf-8")
            self.assertTrue(any("SHA-256" in e for e in verify_notice_bundle(manifest_path)))

    def test_declared_but_missing_license_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); (root / "LICENSE").write_text("Project license", encoding="utf-8")
            (root / "LICENSES").mkdir(); (root / "LICENSES" / "README.md").write_text("Map", encoding="utf-8")
            package_root = root / "registry" / "example"; package_root.mkdir(parents=True)
            manifest = package_root / "Cargo.toml"; manifest.write_text("[package]\n", encoding="utf-8")
            metadata = {"packages": [{"name": "example", "version": "1.0.0", "manifest_path": str(manifest), "license": "MIT", "license_file": "MISSING-LICENSE"}]}
            with self.assertRaisesRegex(ValueError, "declares a missing license_file"): collect_cargo_notices(metadata, root / "dist", root)

    def test_dependency_update_configuration_covers_supported_manifests_and_actions(self):
        dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        for ecosystem in ("cargo", "pip", "docker", "github-actions"): self.assertIn(f"package-ecosystem: {ecosystem}", dependabot)
        self.assertIn("applies-to: version-updates", dependabot); self.assertNotIn("auto-merge", dependabot.lower())
        container = (ROOT / ".github" / "workflows" / "container-image.yml").read_text(encoding="utf-8")
        firmware = (ROOT / ".github" / "workflows" / "firmware-matrix.yml").read_text(encoding="utf-8")
        source = (ROOT / ".github" / "workflows" / "supply-chain.yml").read_text(encoding="utf-8")
        self.assertIn("anchore/sbom-action@dfcb83b97731532d72be422cbc51ee64adb6fd56", container)
        for workflow in (container, firmware, source): self.assertIn("anchore/scan-action@11983a512817154c80a9db660c1a184be7513ed6", workflow)
        self.assertIn("v1.58.0", container); self.assertIn("v0.124.0", firmware)
        self.assertIn("pull_request:", firmware); self.assertIn("pull_request:", source)



    def test_sbom_is_generated_for_each_declared_release_artifact(self):
        container = (ROOT / ".github" / "workflows" / "container-image.yml").read_text(encoding="utf-8")
        firmware = (ROOT / ".github" / "workflows" / "firmware-matrix.yml").read_text(encoding="utf-8")
        release = (ROOT / ".github" / "workflows" / "product-release.yml").read_text(encoding="utf-8")
        matrix = (ROOT / "tools" / "firmware_matrix.py").read_text(encoding="utf-8")
        self.assertIn("output-file: image.sbom.spdx.json", container)
        source = (ROOT / ".github" / "workflows" / "supply-chain.yml").read_text(encoding="utf-8")
        self.assertIn("create_cargo_sbom.py", source)
        self.assertIn("sbom.spdx.json", firmware)
        self.assertIn('sbom_path.write_text', matrix)
        self.assertIn("notices_manifest_path", matrix)
        self.assertIn("--sbom=true", release)
        self.assertIn("--provenance=mode=max", release)

    def test_container_and_firmware_scans_are_pinned_and_reproducible(self):
        container = (ROOT / ".github" / "workflows" / "container-image.yml").read_text(encoding="utf-8")
        firmware = (ROOT / ".github" / "workflows" / "firmware-matrix.yml").read_text(encoding="utf-8")
        self.assertIn("anchore/sbom-action@dfcb83b97731532d72be422cbc51ee64adb6fd56", container)
        for workflow in (container, firmware):
            self.assertIn("anchore/scan-action@11983a512817154c80a9db660c1a184be7513ed6", workflow)
            self.assertIn("grype-version: v0.124.0", workflow)
        self.assertIn("aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25", container)
        self.assertIn("version: v0.77.0", container)

    def test_dependency_update_pull_requests_run_required_security_and_compatibility_gates(self):
        paths = {
            "ci": ROOT / ".github" / "workflows" / "ci-pr.yml",
            "container": ROOT / ".github" / "workflows" / "container-image.yml",
            "firmware": ROOT / ".github" / "workflows" / "firmware-matrix.yml",
            "source": ROOT / ".github" / "workflows" / "supply-chain.yml",
        }
        for workflow in paths.values():
            self.assertIn("pull_request:", workflow.read_text(encoding="utf-8"))
        self.assertIn('"Cargo.lock"', paths["firmware"].read_text(encoding="utf-8"))
        self.assertIn('"requirements-trace.txt"', paths["source"].read_text(encoding="utf-8"))
        self.assertIn('"Dockerfile"', paths["container"].read_text(encoding="utf-8"))

    def test_dependency_update_policy_documents_grouping_review_and_safe_merge_boundaries(self):
        policy = (ROOT / "docs" / "security" / "SUPPLY-CHAIN-POLICY.md").read_text(encoding="utf-8")
        self.assertIn("weekly", policy.lower())
        self.assertIn("patch/minor", policy.lower())
        self.assertIn("No dependency update is auto-merged", policy)
        self.assertIn("human review", policy)

if __name__ == "__main__": unittest.main()
