import importlib
import unittest


REQUIRED_TEST_MODULES = (
    "test_helmet_doc_requirements",
    "test_ux_personas",
    "test_adr_governance",
    "test_ux_journeys",
)


class TestDiscoveryContract(unittest.TestCase):
    def test_required_regression_modules_contribute_unittest_cases(self):
        loader = unittest.defaultTestLoader
        for module_name in REQUIRED_TEST_MODULES:
            with self.subTest(module=module_name):
                module = importlib.import_module(module_name)
                suite = loader.loadTestsFromModule(module)
                self.assertGreater(
                    suite.countTestCases(),
                    0,
                    f"{module_name} has no discoverable unittest.TestCase methods",
                )


if __name__ == "__main__":
    unittest.main()
