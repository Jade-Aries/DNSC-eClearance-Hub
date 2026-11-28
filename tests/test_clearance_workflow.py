import unittest
from unittest.mock import MagicMock, patch

from clearance_workflow import evaluate_student_clearance


class TestClearanceWorkflow(unittest.TestCase):

    def setUp(self):
        self.patcher = patch("clearance_workflow.get_connection")
        self.mock_get_connection = self.patcher.start()

        self.mock_connection = MagicMock()
        self.mock_cursor = MagicMock()

        self.mock_get_connection.return_value.__enter__.return_value = (
            self.mock_connection
        )
        self.mock_connection.cursor.return_value.__enter__.return_value = (
            self.mock_cursor
        )

        self.mock_cursor.fetchone.return_value = (
            "TEST-STUDENT-001",
            "Test Student",
            "Active"
        )

    def tearDown(self):
        self.patcher.stop()

    def set_records(self, records):
        self.mock_cursor.fetchall.return_value = records

    def test_student_not_found(self):
        self.mock_cursor.fetchone.return_value = None

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "Student not found.")
        self.mock_cursor.fetchall.assert_not_called()

    def test_both_required_offices_cleared(self):
        self.set_records([
            ("Library", "CLEARED", None, None),
            ("Accounting", "CLEARED", None, None),
            ("Student Affairs", "CLEARED", None, None)
        ])

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertTrue(result["success"])
        self.assertEqual(result["overall_status"], "CLEARED")
        self.assertEqual(result["missing_offices"], [])

    def test_library_hold_results_in_overall_hold(self):
        self.set_records([
            ("Library", "HOLD", "Unreturned book", None),
            ("Accounting", "CLEARED", None, None),
            ("Student Affairs", "CLEARED", None, None)
        ])

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertEqual(result["overall_status"], "HOLD")

    def test_accounting_hold_results_in_overall_hold(self):
        self.set_records([
            ("Library", "CLEARED", None, None),
            ("Accounting", "HOLD", "Outstanding balance", None),
            ("Student Affairs", "CLEARED", None, None)
        ])

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertEqual(result["overall_status"], "HOLD")

    def test_missing_required_office_results_in_pending(self):
        self.set_records([
            ("Library", "CLEARED", None, None)
        ])

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertEqual(result["overall_status"], "PENDING")
        self.assertEqual(
            result["missing_offices"],
            ["Accounting", "Student Affairs"]
        )

    def test_unrelated_office_hold_does_not_affect_clearance(self):
        self.set_records([
            ("Library", "CLEARED", None, None),
            ("Accounting", "CLEARED", None, None),
            ("Student Affairs", "CLEARED", None, None),
            ("Registrar", "HOLD", "Unrelated test record", None)
        ])

        result = evaluate_student_clearance("TEST-STUDENT-001")

        self.assertEqual(result["overall_status"], "CLEARED")
        self.assertEqual(result["missing_offices"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
