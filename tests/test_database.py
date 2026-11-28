import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from app import app


class SQLiteDatabaseTests(unittest.TestCase):
    def test_clearance_routes_handle_sqlite_date_strings(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "hub.sqlite3"
            shutil.copyfile(database.DEFAULT_DATABASE_PATH, path)

            with patch.dict(os.environ, {"SQLITE_DATABASE_PATH": str(path)}):
                with database.get_connection() as conn:
                    student_id = conn.execute(
                        "SELECT student_id FROM clearance_submissions LIMIT 1"
                    ).fetchone()[0]

                client = app.test_client()
                with client.session_transaction() as session:
                    session["user_id"] = 1
                    session["role"] = "admin"

                clearance = client.get("/api/v1/clearance")
                student_clearance = client.get(
                    f"/api/v1/students/{student_id}/clearance"
                )
                self.assertEqual(clearance.status_code, 200)
                self.assertEqual(student_clearance.status_code, 200)
                self.assertIsInstance(
                    student_clearance.get_json()["submission"]["submitted_on"],
                    str,
                )

                with client.session_transaction() as session:
                    session["role"] = "student"
                    session["student_id"] = student_id
                submitted = client.post(
                    f"/api/v1/students/{student_id}/submit-clearance"
                )
                self.assertEqual(submitted.status_code, 200)
                self.assertIsInstance(
                    submitted.get_json()["submitted_on"],
                    str,
                )

    def test_sqlite_adapter_preserves_queries_and_assigns_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "hub.sqlite3"
            shutil.copyfile(database.DEFAULT_DATABASE_PATH, path)

            with patch.dict(os.environ, {"SQLITE_DATABASE_PATH": str(path)}):
                with database.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT COUNT(*) FROM students WHERE student_id ILIKE %s",
                            ("%",),
                        )
                        self.assertGreater(cur.fetchone()[0], 0)

                        cur.execute("SELECT NOW(), %s::jsonb", ('{"ok": true}',))
                        self.assertTrue(cur.fetchone()[0])

                        cur.execute("SELECT MAX(id) FROM audit_logs")
                        last_id = cur.fetchone()[0]
                        cur.execute(
                            "INSERT INTO audit_logs (actor, action) VALUES (%s, %s)",
                            (1, "sqlite_adapter_test"),
                        )
                        cur.execute(
                            "SELECT id FROM audit_logs WHERE action = %s",
                            ("sqlite_adapter_test",),
                        )
                        self.assertEqual(cur.fetchone()[0], last_id + 1)

                        statement = """
                            INSERT INTO clearance_submissions (
                                student_id, submitted_on, deadline_on
                            )
                            VALUES (%s, %s, %s)
                            ON CONFLICT (student_id) DO NOTHING
                            RETURNING submitted_on, deadline_on
                        """
                        params = ("sqlite_adapter_test", "2026-01-01", "2026-01-08")
                        cur.execute(statement, params)
                        self.assertEqual(cur.fetchone(), ("2026-01-01", "2026-01-08"))
                        cur.execute(statement, params)
                        self.assertIsNone(cur.fetchone())


if __name__ == "__main__":
    unittest.main()
