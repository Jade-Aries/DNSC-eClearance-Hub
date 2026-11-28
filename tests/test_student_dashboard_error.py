import unittest
from unittest.mock import MagicMock, patch

from app import app


class TestStudentDashboardError(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = 10
            session["role"] = "student"
            session["student_id"] = "2026-00001"
            session["username"] = "test-student"

    @patch("app.HubAPIClient")
    def test_clearance_api_error_shows_retry_page_without_redirect_loop(
        self,
        mock_client_class
    ):
        api_client = mock_client_class.return_value
        api_client.get_student.return_value = {"success": True}
        api_client.get_student_clearance.return_value = {
            "success": False,
            "error": "Unable to retrieve clearance details."
        }

        response = self.client.get("/student/dashboard")

        self.assertEqual(response.status_code, 503)
        self.assertIn(
            b"Unable to retrieve clearance details.",
            response.data
        )
        self.assertIn(b"Try again", response.data)
        self.assertIsNone(response.headers.get("Location"))

    @patch("app.HubAPIClient")
    def test_submit_error_is_shown_after_returning_to_dashboard(
        self,
        mock_client_class
    ):
        submit_client = MagicMock()
        submit_client.submit_clearance.return_value = {
            "success": False,
            "error": "Unable to submit because the holiday service is unavailable."
        }

        dashboard_client = MagicMock()
        dashboard_client.get_student.return_value = {
            "success": True,
            "data": {
                "student_id": "2026-00001",
                "full_name": "Test Student",
                "student_status": "Enrolled"
            }
        }
        dashboard_client.get_student_clearance.return_value = {
            "success": True,
            "data": [],
            "submission": None
        }
        mock_client_class.side_effect = [
            submit_client,
            dashboard_client
        ]

        response = self.client.post(
            "/student/submit-clearance",
            follow_redirects=True
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Unable to submit because the holiday service is unavailable.",
            response.data
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
