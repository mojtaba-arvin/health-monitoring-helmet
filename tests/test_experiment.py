import unittest
from tools.experiment import ExperimentError, protocol_tag

class ExperimentGateTests(unittest.TestCase):
    def test_protocol_tag_is_versioned(self):
        self.assertEqual(protocol_tag("baseline-hr"),"protocol/baseline-hr-v1")
    def test_invalid_id_is_rejected(self):
        with self.assertRaises(ExperimentError):
            protocol_tag("../raw-data")
if __name__=="__main__": unittest.main()
