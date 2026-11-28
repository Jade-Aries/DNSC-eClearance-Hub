import unittest
from unittest.mock import MagicMock, patch

import app as app_module
from app import app


class TestAuditLogs(unittest.TestCase):

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

        self.mock_connection = MagicMock()
        self.mock_cursor = MagicMock()

        self.mock_connection.cursor.return_value.__enter__.return_value = (
            self.mock_cursor
        )

        self.patcher = patch.object(
            app_module,
            "get_connection",
            return_value=self.mock_connection
        )
        self.mock_get_connection = self.patcher.start()

        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["role"] = "admin"
            session["username"] = "test_admin"

    def tearDown(self):
        self.patcher.stop()

    def test_unauthenticated_user_is_redirected(self):
        with self.client.session_transaction() as session:
            session.clear()

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)
        self.mock_get_connection.assert_not_called()

    def test_student_user_is_denied_access(self):
        with self.client.session_transaction() as session:
            session["role"] = "student"

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/dashboard", response.location)
        self.mock_get_connection.assert_not_called()

    def test_admin_can_view_audit_logs(self):
        self.mock_cursor.fetchall.return_value = []

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Audit Logs", response.data)
        self.mock_get_connection.assert_called_once()
        self.mock_connection.close.assert_called_once()

    def test_audit_records_are_retrieved(self):
        self.mock_cursor.fetchall.return_value = [
            (
                1,
                10,
                "CLEARANCE_STATUS_UPDATED",
                "2024-12345",
                2,
                "Status changed from HOLD to CLEARED.",
                None
            )
        ]

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"CLEARANCE_STATUS_UPDATED", response.data)
        self.assertIn(b"2024-****2345", response.data)

        executed_sql = self.mock_cursor.execute.call_args[0][0]

        self.assertIn("FROM audit_logs", executed_sql)
        self.assertIn("LIMIT 200", executed_sql)
        self.assertIn("ORDER BY created_at DESC", executed_sql)

    def test_database_failure_is_handled(self):
        self.mock_cursor.execute.side_effect = Exception(
            "Simulated database failure"
        )

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Audit Logs", response.data)
        self.assertIn(b"No Audit Logs Found", response.data)
        self.mock_connection.close.assert_called_once()

    def test_short_student_id_is_fully_masked(self):
        self.mock_cursor.fetchall.return_value = [
            (
                2,
                10,
                "CLEARANCE_STATUS_UPDATED",
                "12345",
                2,
                "Test masking",
                None
            )
        ]

        response = self.client.get("/admin/audit-logs")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"****", response.data)
        self.assertNotIn(b"12345", response.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
