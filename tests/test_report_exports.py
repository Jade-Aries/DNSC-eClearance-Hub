import csv
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET

from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import hold_report
import registrar_export


class TestHoldReport(unittest.TestCase):

    def test_mask_student_id_with_year_prefix(self):
        self.assertEqual(
            hold_report.mask_student_id("2024-12345"),
            "2024-**345"
        )

    def test_mask_student_id_without_year_prefix(self):
        self.assertEqual(
            hold_report.mask_student_id("STUDENT123"),
            "*******123"
        )

    def test_mask_student_id_short_and_empty_values(self):
        self.assertEqual(hold_report.mask_student_id("123"), "123")
        self.assertEqual(hold_report.mask_student_id(""), "")
        self.assertEqual(hold_report.mask_student_id(None), "")

    def test_generate_report_creates_masked_csv(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            hold_report.REPORT_FOLDER = temp_dir

            mock_connection = MagicMock()
            mock_cursor = MagicMock()

            mock_connection.cursor.return_value.__enter__.return_value = (
                mock_cursor
            )

            hold_report.get_connection = MagicMock()
            hold_report.get_connection.return_value.__enter__.return_value = (
                mock_connection
            )

            mock_cursor.fetchall.return_value = [
                (
                    "Library",
                    1,
                    "2024-12345",
                    "Test Student",
                    datetime(2026, 11, 24, 10, 30, 0)
                ),
                (
                    "Accounting",
                    0,
                    None,
                    None,
                    None
                )
            ]

            output = StringIO()

            with redirect_stdout(output):
                report_file = hold_report.generate_report()

            self.assertTrue(Path(report_file).exists())

            with open(report_file, "rb") as file:
                self.assertTrue(file.read().startswith(b"\xef\xbb\xbf"))

            with open(
                report_file,
                "r",
                newline="",
                encoding="utf-8-sig"
            ) as file:
                rows = list(csv.reader(file))

            self.assertEqual(
                rows[0],
                [
                    "Report Date",
                    "Office",
                    "Total Students on HOLD",
                    "Student ID (Masked)",
                    "Student Name",
                    "Last Updated"
                ]
            )

            self.assertEqual(rows[1][3], "2024-**345")
            self.assertEqual(rows[1][4], "Test Student")
            self.assertEqual(rows[2][3], "")
            self.assertEqual(rows[2][4], "")
            self.assertEqual(rows[2][5], "")
            self.assertIn("TOTAL HOLD RECORDS: 1", output.getvalue())


class TestRegistrarExports(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.reports_dir = Path(self.temp_dir.name)

        self.directory_patcher = patch.object(
            registrar_export,
            "REPORTS_DIR",
            self.reports_dir
        )
        self.directory_patcher.start()

        registrar_export.ensure_reports_directory()

        self.students = [
            {
                "student_id": "2024-00001",
                "last_name": "Santos",
                "first_name": "Juan",
                "middle_initial": "D",
                "program_code": "BSIT",
                "program_name": "Information Technology",
                "year_level": 2,
                "email": "juan@example.com",
                "status": "Active"
            },
            {
                "student_id": "2024-00002",
                "last_name": "Reyes",
                "first_name": "Maria",
                "middle_initial": None,
                "program_code": "BSCS",
                "program_name": "Computer Science",
                "year_level": 3,
                "email": "maria@example.com",
                "status": "Active"
            }
        ]

    def tearDown(self):
        self.directory_patcher.stop()
        self.temp_dir.cleanup()

    def test_csv_export_contains_headers_and_student_records(self):
        filepath = registrar_export.export_csv(
            self.students,
            "20261124_120000"
        )

        self.assertTrue(filepath.exists())

        with open(
            filepath,
            "r",
            newline="",
            encoding="utf-8-sig"
        ) as file:
            rows = list(csv.DictReader(file))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["student_id"], "2024-00001")
        self.assertEqual(rows[0]["first_name"], "Juan")
        self.assertEqual(rows[1]["student_id"], "2024-00002")

    def test_json_export_contains_valid_report_data(self):
        filepath = registrar_export.export_json(
            self.students,
            "20261124_120001"
        )

        with open(filepath, "r", encoding="utf-8") as file:
            report = json.load(file)

        self.assertEqual(
            report["report_type"],
            "Registrar Student Export"
        )
        self.assertEqual(report["total_records"], 2)
        self.assertEqual(len(report["students"]), 2)
        self.assertEqual(
            report["students"][0]["student_id"],
            "2024-00001"
        )

    def test_xml_export_contains_student_records(self):
        filepath = registrar_export.export_xml(
            self.students,
            "20261124_120002"
        )

        root = ET.parse(filepath).getroot()

        self.assertEqual(root.tag, "registrar_report")
        self.assertEqual(root.findtext("total_records"), "2")

        records = root.findall("./students/student")

        self.assertEqual(len(records), 2)
        self.assertEqual(
            records[0].findtext("student_id"),
            "2024-00001"
        )
        self.assertEqual(
            records[1].findtext("middle_initial"),
            ""
        )

    @patch("registrar_export.get_all_students")
    def test_export_all_students_generates_three_formats(self, mock_api):
        mock_api.return_value = self.students

        with redirect_stdout(StringIO()):
            result = registrar_export.export_all_students()

        self.assertEqual(result["total_records"], 2)
        self.assertTrue(result["csv"].exists())
        self.assertTrue(result["json"].exists())
        self.assertTrue(result["xml"].exists())

        self.assertEqual(
            result["csv"].suffix,
            ".csv"
        )
        self.assertEqual(
            result["json"].suffix,
            ".json"
        )
        self.assertEqual(
            result["xml"].suffix,
            ".xml"
        )

        mock_api.assert_called_once_with(size=20)

    @patch("registrar_export.get_all_students")
    def test_invalid_api_response_is_rejected(self, mock_api):
        mock_api.return_value = {"students": []}

        with self.assertRaises(ValueError):
            registrar_export.export_all_students()

    @patch("registrar_export.get_all_students")
    def test_invalid_student_record_is_rejected(self, mock_api):
        mock_api.return_value = [
            self.students[0],
            "invalid student record"
        ]

        with self.assertRaises(ValueError):
            registrar_export.export_all_students()


if __name__ == "__main__":
    unittest.main(verbosity=2)
