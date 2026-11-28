import unittest

from datetime import date
from unittest.mock import MagicMock, patch

from app import app


class TestHolidayAPI(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()

    def login(self, role):
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["role"] = role
            if role == "staff":
                session["office_id"] = 1
            if role == "student":
                session["student_id"] = "2024-12345"

    def test_holidays_requires_login(self):
        response = self.client.get("/api/v1/holidays/2026")
        self.assertEqual(response.status_code, 401)

    def test_deadline_requires_login(self):
        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "2026-11-23", "working_days": 5}
        )
        self.assertEqual(response.status_code, 401)

    @patch("api.get_public_holidays")
    def test_authenticated_holiday_lookup(self, mock_holidays):
        self.login("student")
        mock_holidays.return_value = {
            date(2026, 1, 1),
            date(2026, 4, 2)
        }

        response = self.client.get("/api/v1/holidays/2026")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 2)
        self.assertIn("2026-01-01", response.get_json()["holidays"])

    def test_invalid_holiday_year(self):
        self.login("student")
        response = self.client.get("/api/v1/holidays/1800")
        self.assertEqual(response.status_code, 400)

    def test_student_cannot_calculate_deadline(self):
        self.login("student")
        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "2026-11-23", "working_days": 5}
        )
        self.assertEqual(response.status_code, 403)

    @patch("api.calculate_deadline")
    def test_staff_can_calculate_deadline(self, mock_deadline):
        self.login("staff")
        mock_deadline.return_value = date(2026, 12, 1)

        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "2026-11-23", "working_days": 5}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["deadline"],
            "2026-12-01"
        )

    def test_invalid_date_rejected(self):
        self.login("staff")
        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "invalid-date", "working_days": 5}
        )
        self.assertEqual(response.status_code, 400)

    def test_negative_working_days_rejected(self):
        self.login("staff")
        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "2026-11-23", "working_days": -5}
        )
        self.assertEqual(response.status_code, 400)

    def test_boolean_working_days_rejected(self):
        self.login("staff")
        response = self.client.post(
            "/api/v1/deadline",
            json={"start_date": "2026-11-23", "working_days": True}
        )
        self.assertEqual(response.status_code, 400)

    def test_unexpected_field_rejected(self):
        self.login("staff")
        response = self.client.post(
            "/api/v1/deadline",
            json={
                "start_date": "2026-11-23",
                "working_days": 5,
                "unexpected": "value"
            }
        )
        self.assertEqual(response.status_code, 400)


    @patch("api.get_public_holidays")
    def test_holiday_api_unavailable_returns_503(self, mock_holidays):
        self.login("student")
        mock_holidays.side_effect = RuntimeError(
            "Holiday API unavailable"
        )

        response = self.client.get("/api/v1/holidays/2026")

        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.get_json()["success"])

    @patch("api.calculate_deadline")
    @patch("api.get_connection")
    def test_student_submission_persists_five_working_day_deadline(
        self,
        mock_connection,
        mock_calculate_deadline
    ):
        self.login("student")
        expected_deadline = date(2026, 12, 2)
        mock_calculate_deadline.return_value = expected_deadline

        lookup_connection = MagicMock()
        lookup_cursor = MagicMock()
        lookup_connection.cursor.return_value = lookup_cursor
        lookup_cursor.fetchone.side_effect = [
            ("2024-12345",),
            None
        ]

        insert_connection = MagicMock()
        insert_cursor = MagicMock()
        insert_connection.cursor.return_value = insert_cursor
        insert_cursor.fetchone.return_value = (
            date(2026, 11, 25),
            expected_deadline
        )
        mock_connection.side_effect = [
            lookup_connection,
            insert_connection
        ]

        response = self.client.post(
            "/api/v1/students/2024-12345/submit-clearance"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["deadline"],
            "2026-12-02"
        )
        self.assertEqual(
            response.get_json()["working_days"],
            5
        )
        mock_calculate_deadline.assert_called_once()
        self.assertEqual(
            mock_calculate_deadline.call_args.args[1],
            5
        )
        insert_cursor.execute.assert_called_once()
        insert_connection.commit.assert_called_once()

    def test_student_cannot_submit_for_another_student(self):
        self.login("student")

        response = self.client.post(
            "/api/v1/students/2024-99999/submit-clearance"
        )

        self.assertEqual(response.status_code, 403)

    @patch("api.calculate_deadline")
    @patch("api.get_connection")
    def test_existing_submission_keeps_original_deadline(
        self,
        mock_connection,
        mock_calculate_deadline
    ):
        self.login("student")
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        cursor.fetchone.side_effect = [
            ("2024-12345",),
            (date(2026, 11, 20), date(2026, 11, 27))
        ]
        mock_connection.return_value = connection

        response = self.client.post(
            "/api/v1/students/2024-12345/submit-clearance"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["already_submitted"])
        self.assertEqual(
            response.get_json()["deadline"],
            "2026-11-27"
        )
        mock_calculate_deadline.assert_not_called()
        connection.commit.assert_not_called()

    def test_submission_rejects_unexpected_request_fields(self):
        self.login("student")

        response = self.client.post(
            "/api/v1/students/2024-12345/submit-clearance?working_days=1"
        )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
