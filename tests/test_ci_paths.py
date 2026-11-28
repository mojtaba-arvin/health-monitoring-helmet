import unittest

from tools.ci_paths import is_documentation_only


class CiPathClassificationTests(unittest.TestCase):
    def test_docs_tree_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["docs/STATUS.md", "docs/spec/guide.md"]))

    def test_root_markdown_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["README.md"]))

    def test_markdown_in_implementation_tree_requires_full_ci(self):
        self.assertFalse(is_documentation_only(["crates/helmet-core/README.md"]))

    def test_protocol_evidence_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["evidence/protocols/m1-baseline.md"]))

    def test_mixed_code_and_docs_requires_full_ci(self):
        self.assertFalse(is_documentation_only(["docs/STATUS.md", "crates/helmet-core/src/lib.rs"]))

    def test_workflow_and_build_changes_require_full_ci(self):
        self.assertFalse(is_documentation_only([".github/workflows/ci-pr.yml"]))
        self.assertFalse(is_documentation_only([".github/README.md"]))
        self.assertFalse(is_documentation_only(["Cargo.toml"]))

    def test_firmware_contract_and_simulation_changes_require_full_ci(self):
        for path in ("firmware/README.md", "contracts/sensors/foo.yaml", "proto/protocol.cddl", "sim/model.py", "hil/README.md"):
            with self.subTest(path=path):
                self.assertFalse(is_documentation_only([path]))

    def test_empty_change_set_fails_closed(self):
        self.assertFalse(is_documentation_only([]))


if __name__ == "__main__":
    unittest.main()
