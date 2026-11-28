import sqlite3
import unittest
from datetime import date
from unittest.mock import patch

import requests

from app import app
from database import get_connection
from holiday_service import calculate_deadline, get_public_holidays
from normalization import (
    normalize_clearance_status,
    normalize_program,
    normalize_student_id,
    normalize_student_status,
)
from registrar_sync import map_student_status


class ArchitectureHardeningTests(unittest.TestCase):
    def tearDown(self):
        app.config["CSRF_ENABLED"] = False
        app.config["ENFORCE_DB_RBAC"] = False

    def test_cross_module_normalization_and_foreign_keys(self):
        self.assertEqual(
            normalize_program("Bachelor of Science in Information Technology"),
            "BSIT",
        )
        self.assertEqual(normalize_program("bsed-math"), "BSED-MATH")
        self.assertEqual(map_student_status("ENROLLED"), "ACTIVE")
        self.assertEqual(normalize_student_status("enrolled"), "ACTIVE")
        self.assertEqual(normalize_clearance_status("hold"), "HOLD")
        self.assertEqual(normalize_student_id(" 2023-00123 "), "2023-00123")

        with get_connection() as conn:
            fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_enabled, 1)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO clearance_records (student_id, office_id, status, reason)
                    VALUES (?, ?, ?, ?)
                    """,
                    ("NON-EXISTENT-STUDENT-99999", 1, "HOLD", "Orphan test"),
                )

    @patch("holiday_service.requests.get", side_effect=requests.Timeout("Upstream timeout"))
    def test_holiday_deadline_survives_upstream_outage_via_statutory_fallback(self, _mock_get):
        get_public_holidays.cache_clear()
        # Dec 24, 2031 (Wed) + 5 working days:
        # Dec 26 (1), Dec 29 (2), Jan 2 (3), Jan 5 (4), Jan 6 (5) -> 2032-01-06
        deadline = calculate_deadline(date(2031, 12, 24), 5)
        self.assertEqual(deadline, date(2032, 1, 6))

    def test_db_backed_rbac_blocks_tampered_session_role(self):
        app.config["TESTING"] = True
        app.config["ENFORCE_DB_RBAC"] = True
        client = app.test_client()

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO app_users (id, username, password_hash, role)
                    VALUES (?, ?, ?, ?)
                    """,
                    (99991, "rbac_student_probe", "pbkdf2:sha256:test", "student"),
                )
            conn.commit()

        try:
            with client.session_transaction() as sess:
                sess["user_id"] = 99991
                sess["role"] = "admin"

            resp = client.get("/admin/dashboard")
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/dashboard", resp.location)
        finally:
            with get_connection() as conn:
                conn.execute("DELETE FROM app_users WHERE id = 99991")
                conn.commit()

    def test_csrf_protection_blocks_missing_token_and_accepts_valid_token(self):
        app.config["TESTING"] = True
        app.config["CSRF_ENABLED"] = True
        client = app.test_client()

        token = "test-csrf-token-dnsc-2026"
        with client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 4
            sess["_csrf_token"] = token

        blocked = client.post(
            "/staff/create-manual-clearance",
            data={
                "student_id": "2023-00123",
                "category": "Organization Membership",
                "status": "HOLD",
                "details": "Missing CSRF token test",
            },
        )
        self.assertEqual(blocked.status_code, 403)

        allowed = client.post(
            "/staff/create-manual-clearance",
            data={
                "csrf_token": token,
                "student_id": "2023-00123",
                "category": "Organization Membership",
                "status": "HOLD",
                "details": "Valid CSRF token test",
            },
        )
        self.assertEqual(allowed.status_code, 302)

    @patch("hub_api_client.requests.Session.request", side_effect=AssertionError("Self-HTTP loopback must not occur"))
    def test_dashboards_run_in_process_without_http_loopback(self, _mock_http):
        app.config["TESTING"] = True
        client = app.test_client()

        with client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["role"] = "admin"
            sess["username"] = "admin"

        resp = client.get("/admin/dashboard")
        self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
