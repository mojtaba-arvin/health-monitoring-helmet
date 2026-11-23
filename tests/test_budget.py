import unittest
from tools.budget import BudgetError, mode_for, parse_actions_minutes
class BudgetTests(unittest.TestCase):
    def test_mode_thresholds(self):
        self.assertEqual(mode_for(1200,2000),"normal")
        self.assertEqual(mode_for(1201,2000),"lean")
        self.assertEqual(mode_for(1700,2000),"lean")
        self.assertEqual(mode_for(1701,2000),"frozen")
    def test_parse_actions_minutes_only(self):
        self.assertEqual(parse_actions_minutes({"usageItems":[{"product":"Actions","unitType":"minutes","quantity":123},{"product":"Packages","unitType":"gigabytes","quantity":8}]}),123)
    def test_invalid_billing_shape_fails(self):
        with self.assertRaises(BudgetError): parse_actions_minutes({"items":[]})
if __name__=="__main__": unittest.main()
