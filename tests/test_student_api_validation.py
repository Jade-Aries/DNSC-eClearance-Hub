import unittest
from unittest.mock import MagicMock, patch

from app import app


class TestStudentAPIValidation(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()
        self.patcher = patch("api.get_connection")
        self.mock_connection = self.patcher.start()

        self.mock_cursor = MagicMock()
        self.mock_connection.return_value.cursor.return_value = self.mock_cursor
        self.mock_cursor.fetchall.return_value = []

        with self.client.session_transaction() as session:
            session["user_id"] = 10
            session["role"] = "staff"
            session["office_id"] = 4

    def tearDown(self):
        self.patcher.stop()

    def test_page_zero_rejected(self):
        response = self.client.get("/api/v1/students?page=0")
        self.assertEqual(response.status_code, 400)
        self.mock_connection.assert_not_called()

    def test_excessive_page_size_rejected(self):
        response = self.client.get("/api/v1/students?page=1&size=101")
        self.assertEqual(response.status_code, 400)
        self.mock_connection.assert_not_called()

    def test_non_numeric_page_rejected(self):
        response = self.client.get("/api/v1/students?page=abc")
        self.assertEqual(response.status_code, 400)
        self.mock_connection.assert_not_called()

    def test_unknown_query_parameter_rejected(self):
        response = self.client.get("/api/v1/students?unexpected=value")

        self.assertEqual(response.status_code, 400)
        self.mock_connection.assert_not_called()

    def test_duplicate_query_parameter_rejected(self):
        response = self.client.get(
            "/api/v1/students?page=1&page=2"
        )

        self.assertEqual(response.status_code, 400)
        self.mock_connection.assert_not_called()

    def test_valid_pagination_accepted(self):
        response = self.client.get("/api/v1/students?page=2&size=5")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        self.assertEqual(response.get_json()["page"], 2)
        self.assertEqual(response.get_json()["size"], 5)

        sql, params = self.mock_cursor.execute.call_args[0]
        self.assertIn("LIMIT %s OFFSET %s", sql)
        self.assertEqual(params, (5, 5))

    def test_sql_injection_payload_is_parameterized(self):
        payload = "' OR '1'='1"

        response = self.client.get(
            "/api/v1/students",
            query_string={"search": payload}
        )

        self.assertEqual(response.status_code, 200)

        sql, params = self.mock_cursor.execute.call_args[0]

        self.assertIn("ILIKE %s", sql)
        self.assertNotIn(payload, sql)
        self.assertEqual(params[0], f"%{payload}%")
        self.assertEqual(params[1], f"%{payload}%")
        self.assertEqual(params[2], f"%{payload}%")

    def test_student_cannot_access_student_list(self):
        with self.client.session_transaction() as session:
            session["role"] = "student"

        response = self.client.get("/api/v1/students")

        self.assertEqual(response.status_code, 403)
        self.mock_connection.assert_not_called()

    def test_clearance_for_unknown_student_returns_404(self):
        self.mock_cursor.fetchone.return_value = None

        response = self.client.get(
            "/api/v1/students/2026-00000/clearance"
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.get_json()["error"],
            "Student not found."
        )
        self.mock_cursor.execute.assert_called_once()

    def test_clearance_database_error_is_logged_and_returns_500(self):
        self.mock_cursor.fetchone.side_effect = RuntimeError(
            "simulated database failure"
        )

        with self.assertLogs(app.logger, level="ERROR") as logs:
            response = self.client.get(
                "/api/v1/students/2026-00001/clearance"
            )

        self.assertEqual(response.status_code, 500)
        self.assertTrue(
            any(
                "Failed to retrieve student clearance details."
                in message
                for message in logs.output
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
