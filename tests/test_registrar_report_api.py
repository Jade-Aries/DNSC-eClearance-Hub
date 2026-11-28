import csv
import io
import json
import unittest
import xml.etree.ElementTree as ET

from unittest.mock import MagicMock, patch

from app import app


REPORT_ROWS = [
    (
        "2024-12345",
        "Sample Student",
        "BSIT",
        3,
        "student@example.test",
        "Active",
        "Library",
        "HOLD",
        "Unreturned books"
    ),
    (
        "2024-12345",
        "Sample Student",
        "BSIT",
        3,
        "student@example.test",
        "Active",
        "Accounting",
        "CLEARED",
        "No balance"
    ),
    (
        "2024-54321",
        "Second Student",
        "BSIS",
        2,
        "second@example.test",
        "Active",
        None,
        None,
        None
    )
]


class TestRegistrarReportAPI(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()

    def login(self, role, office_id=None):
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["role"] = role
            if office_id is not None:
                session["office_id"] = office_id

    def mock_report_connection(self, office=None):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        cursor.fetchall.return_value = REPORT_ROWS
        cursor.fetchone.return_value = (office,) if office else None
        return connection, cursor

    def test_requires_staff_or_admin(self):
        self.login("student")

        response = self.client.get(
            "/api/v1/reports/registrar?format=csv"
        )

        self.assertEqual(response.status_code, 403)

    def test_registrar_staff_can_export_report(self):
        self.login("staff", office_id=1)
        connection, cursor = self.mock_report_connection("Registrar")

        with patch("api.get_connection", return_value=connection):
            response = self.client.get(
                "/api/v1/reports/registrar?format=csv"
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment;", response.headers["Content-Disposition"])
        self.assertIn("student_id", response.get_data(as_text=True))
        self.assertTrue(
            any(
                "SELECT office_name" in call.args[0]
                for call in cursor.execute.call_args_list
            )
        )

    def test_non_registrar_staff_is_denied(self):
        self.login("staff", office_id=2)
        connection, _ = self.mock_report_connection("Library")

        with patch("api.get_connection", return_value=connection):
            response = self.client.get(
                "/api/v1/reports/registrar?format=csv"
            )

        self.assertEqual(response.status_code, 403)

    def test_admin_can_download_csv_json_and_xml(self):
        self.login("admin")

        for report_format in ("csv", "json", "xml"):
            connection, _ = self.mock_report_connection()
            with self.subTest(format=report_format), patch(
                "api.get_connection",
                return_value=connection
            ):
                response = self.client.get(
                    f"/api/v1/reports/registrar?format={report_format}"
                )

            self.assertEqual(response.status_code, 200)
            self.assertIn(
                f"registrar-clearance-report.{report_format}",
                response.headers["Content-Disposition"]
            )

            if report_format == "csv":
                rows = list(csv.DictReader(io.StringIO(
                    response.get_data(as_text=True).lstrip("\ufeff")
                )))
                self.assertEqual(rows[0]["overall_status"], "HOLD")
                self.assertEqual(rows[1]["overall_status"], "PENDING")
            elif report_format == "json":
                report = json.loads(response.get_data(as_text=True))
                self.assertEqual(report["total_records"], 2)
                self.assertEqual(
                    report["students"][0]["library_reason"],
                    "Unreturned books"
                )
            else:
                root = ET.fromstring(response.get_data(as_text=True))
                self.assertEqual(
                    root.findtext("total_records"),
                    "2"
                )
                self.assertEqual(
                    root.findtext(
                        "./students/student/overall_status"
                    ),
                    "HOLD"
                )

    def test_rejects_unknown_export_format_and_query_fields(self):
        self.login("admin")

        invalid_format = self.client.get(
            "/api/v1/reports/registrar?format=pdf"
        )
        unexpected_parameter = self.client.get(
            "/api/v1/reports/registrar?format=csv&public=true"
        )

        self.assertEqual(invalid_format.status_code, 400)
        self.assertEqual(unexpected_parameter.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
