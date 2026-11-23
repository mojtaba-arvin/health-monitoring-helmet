import unittest
import eval
import gateway
import sim

class PackageSmokeTests(unittest.TestCase):
    def test_packages_import(self) -> None:
        self.assertTrue(sim.__doc__)
        self.assertTrue(eval.__doc__)
        self.assertTrue(gateway.__doc__)

if __name__ == "__main__":
    unittest.main()
