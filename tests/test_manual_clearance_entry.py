import unittest
from unittest.mock import patch

import app as app_module
from app import app


class TestManualClearanceEntry(unittest.TestCase):

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

        self.patcher = patch.object(app_module, "HubAPIClient")
        self.mock_client_class = self.patcher.start()
        self.mock_api = self.mock_client_class.return_value

        self.mock_api.create_clearance.return_value = {
            "success": True,
            "data": {"id": 999}
        }

        with self.client.session_transaction() as session:
            session["user_id"] = 10
            session["role"] = "staff"
            session["username"] = "student_affairs_test"
            session["office_id"] = 4

    def tearDown(self):
        self.patcher.stop()

    def valid_data(self):
        return {
            "student_id": "TEST-STUDENT-001",
            "category": "Organization Membership",
            "status": "HOLD",
            "details": "Test manual clearance entry"
        }

    def test_unauthenticated_user_is_redirected(self):
        with self.client.session_transaction() as session:
            session.clear()

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=self.valid_data()
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)
        self.mock_api.create_clearance.assert_not_called()

    def test_non_staff_user_is_rejected(self):
        with self.client.session_transaction() as session:
            session["role"] = "student"

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=self.valid_data()
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_staff_from_other_office_is_rejected(self):
        with self.client.session_transaction() as session:
            session["office_id"] = 2

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=self.valid_data()
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_missing_required_fields_are_rejected(self):
        data = self.valid_data()
        data["details"] = ""

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=data
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_invalid_category_is_rejected(self):
        data = self.valid_data()
        data["category"] = "Invalid Category"

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=data
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_invalid_status_is_rejected(self):
        data = self.valid_data()
        data["status"] = "PENDING"

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=data
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_details_over_900_characters_are_rejected(self):
        data = self.valid_data()
        data["details"] = "A" * 901

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=data
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_not_called()

    def test_valid_manual_clearance_is_created(self):
        data = self.valid_data()
        data["student_id"] = " TEST-STUDENT-001 "
        data["details"] = "  Outstanding membership requirement  "
        data["status"] = "hold"

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=data
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_called_once_with(
            student_id="TEST-STUDENT-001",
            status="HOLD",
            reason="Organization Membership: Outstanding membership requirement"
        )

    def test_api_failure_is_handled(self):
        self.mock_api.create_clearance.return_value = {
            "success": False,
            "error": "Test API failure"
        }

        response = self.client.post(
            "/staff/create-manual-clearance",
            data=self.valid_data()
        )

        self.assertEqual(response.status_code, 302)
        self.mock_api.create_clearance.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
