import unittest

from tools.orchestrate import paths_overlap


class OrchestratorTests(unittest.TestCase):
    def test_disjoint_paths_can_run_in_parallel(self):
        self.assertFalse(paths_overlap(["crates/helmet-core/"], ["sim/"]))

    def test_equal_paths_conflict(self):
        self.assertTrue(paths_overlap(["proto/"], ["proto/"]))

    def test_parent_child_paths_conflict(self):
        self.assertTrue(paths_overlap(["docs/"], ["docs/plan/"]))


if __name__ == "__main__":
    unittest.main()
