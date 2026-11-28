import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
from app import app


class CreateClearanceAPITests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self._temp_dir = tempfile.TemporaryDirectory()
        self._db_path = Path(self._temp_dir.name) / "hub.sqlite3"
        shutil.copyfile(database.DEFAULT_DATABASE_PATH, self._db_path)
        self._env_patch = patch.dict(os.environ, {"SQLITE_DATABASE_PATH": str(self._db_path)})
        self._env_patch.start()

        self.client = app.test_client()
        self.student_id = "2023-00999999"
        self.office_id = 4

        conn = database.get_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO app_users (id, username, password_hash, role, office_id) VALUES (?, ?, ?, ?, ?)",
            (10, "api_staff_10", "pbkdf2:sha256:test", "staff", self.office_id),
        )
        cur.execute(
            "INSERT OR IGNORE INTO students (student_id, full_name, program, year_level, email, student_status) VALUES (?, ?, ?, ?, ?, ?)",
            (self.student_id, "API Test Student", "BSIT", 3, "api.test@dnsc.edu.ph", "ACTIVE"),
        )
        conn.commit()
        cur.close()
        conn.close()

    def tearDown(self):
        self._env_patch.stop()
        self._temp_dir.cleanup()

    def test_create_and_duplicate_prevention(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 4

        first = self.client.post(
            "/api/v1/clearance",
            json={
                "student_id": self.student_id,
                "status": "HOLD",
                "reason": "TEST RECORD - Unreturned organization equipment",
            },
        )
        self.assertEqual(first.status_code, 201)

        dup = self.client.post(
            "/api/v1/clearance",
            json={"student_id": self.student_id, "status": "HOLD", "reason": "Duplicate test"},
        )
        self.assertEqual(dup.status_code, 409)


if __name__ == "__main__":
    unittest.main()
