import unittest

from tools.ci_paths import classify_paths, has_documentation_changes, is_documentation_only


class CiPathClassificationTests(unittest.TestCase):
    def test_docs_tree_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["docs/STATUS.md", "docs/spec/guide.md"]))
        self.assertEqual(classify_paths(["docs/STATUS.md"])[1], "docs")

    def test_root_markdown_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["README.md"]))

    def test_markdown_in_implementation_tree_requires_full_ci(self):
        self.assertFalse(is_documentation_only(["crates/helmet-core/README.md"]))
        self.assertEqual(classify_paths(["crates/helmet-core/README.md"])[1], "rust")

    def test_protocol_evidence_is_documentation_only(self):
        self.assertTrue(is_documentation_only(["evidence/protocols/m1-baseline.md"]))

    def test_docs_filter_matches_the_separate_ci_docs_workflow(self):
        self.assertTrue(has_documentation_changes(["docs/STATUS.md"]))
        self.assertTrue(has_documentation_changes(["evidence/protocols/m1-baseline.md"]))
        self.assertTrue(has_documentation_changes(["crates/helmet-core/README.md"]))
        self.assertTrue(has_documentation_changes(["README.md"]))
        self.assertFalse(has_documentation_changes(["crates/helmet-core/src/lib.rs"]))
        self.assertFalse(has_documentation_changes(["tools/trace.py"]))

    def test_mixed_code_and_docs_requires_full_ci(self):
        self.assertFalse(is_documentation_only(["docs/STATUS.md", "crates/helmet-core/src/lib.rs"]))
        self.assertEqual(classify_paths(["docs/STATUS.md", "crates/helmet-core/src/lib.rs"])[1], "full")

    def test_python_tool_changes_select_python_suite(self):
        self.assertEqual(classify_paths(["tools/trace.py", "tools/docs_check.py"])[1], "python")

    def test_mixed_implementation_families_fail_closed_to_full(self):
        self.assertEqual(classify_paths(["tools/trace.py", "crates/helmet-core/src/lib.rs"])[1], "full")

    def test_workflow_and_build_changes_require_full_ci(self):
        self.assertFalse(is_documentation_only([".github/workflows/ci-pr.yml"]))
        self.assertFalse(is_documentation_only([".github/README.md"]))
        self.assertFalse(is_documentation_only(["Cargo.toml"]))
        self.assertEqual(classify_paths([".github/workflows/ci-pr.yml"])[1], "full")

    def test_firmware_contract_and_simulation_changes_require_full_ci(self):
        for path in ("firmware/README.md", "contracts/sensors/foo.yaml", "proto/protocol.cddl", "sim/model.py", "hil/README.md"):
            with self.subTest(path=path):
                self.assertFalse(is_documentation_only([path]))
                self.assertEqual(classify_paths([path])[1], "full")

    def test_unknown_paths_fail_closed(self):
        self.assertEqual(classify_paths(["new-area/unknown.bin"])[1], "full")


    def test_task_plan_json_changes_select_python_suite_and_are_not_docs_only(self):
        path = "docs/plan/tasks/m4-requirements.json"
        self.assertFalse(is_documentation_only([path]))
        self.assertEqual(classify_paths([path]), (False, "python"))
        self.assertTrue(has_documentation_changes([path]))

    def test_profile_catalog_changes_select_python_suite(self):
        path = "profiles/catalog.yaml"
        self.assertFalse(is_documentation_only([path]))
        self.assertEqual(classify_paths([path]), (False, "python"))

    def test_plan_and_profile_catalog_changes_select_python_suite_with_docs_check(self):
        paths = ["docs/plan/tasks/m4-requirements.json", "profiles/catalog.yaml"]
        self.assertEqual(classify_paths(paths), (False, "python"))
        self.assertTrue(has_documentation_changes(paths))

    def test_python_test_files_select_python_suite(self):
        self.assertEqual(classify_paths(["tests/test_ci_paths.py"]), (False, "python"))

    def test_empty_change_set_fails_closed(self):
        self.assertFalse(is_documentation_only([]))
        self.assertEqual(classify_paths([]), (False, "full"))


if __name__ == "__main__":
    unittest.main()
