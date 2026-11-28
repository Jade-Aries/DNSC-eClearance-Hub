import unittest
from app import app
from database import get_connection


class CreateAuditTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.student_id = "2023-00999999"
        self.office_id = 4
        self.marker = "AUDIT_TEST_20261123"
        self.reason = f"Organization Membership: {self.marker}"
        self._cleanup()
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO app_users (id, username, password_hash, role, office_id) VALUES (?, ?, ?, ?, ?)",
            (10, "audit_staff_10", "pbkdf2:sha256:test", "staff", self.office_id),
        )
        cur.execute(
            "INSERT OR IGNORE INTO students (student_id, full_name, program, year_level, email, student_status) VALUES (?, ?, ?, ?, ?, ?)",
            (self.student_id, "Audit Test Student", "BSIT", 3, "audit.test@dnsc.edu.ph", "ACTIVE"),
        )
        conn.commit()
        cur.close()
        conn.close()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM audit_logs WHERE actor = %s AND action = %s AND student_id = %s AND office_id = %s AND reason LIKE %s",
            (10, "CLEARANCE_RECORD_CREATED", self.student_id, self.office_id, f"%{self.marker}%"),
        )
        cur.execute(
            "DELETE FROM clearance_records WHERE student_id = %s AND office_id = %s",
            (self.student_id, self.office_id),
        )
        cur.execute("DELETE FROM students WHERE student_id = %s", (self.student_id,))
        cur.execute("DELETE FROM app_users WHERE id = 10 AND username = 'audit_staff_10'")
        conn.commit()
        cur.close()
        conn.close()

    def test_create_clearance_writes_audit_log(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 4

        resp = self.client.post(
            "/api/v1/clearance",
            json={"student_id": self.student_id, "status": "HOLD", "reason": self.reason},
        )
        self.assertEqual(resp.status_code, 201)

        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM clearance_records WHERE student_id = %s AND office_id = %s AND reason = %s",
            (self.student_id, self.office_id, self.reason),
        )
        self.assertIsNotNone(cur.fetchone())

        cur.execute(
            "SELECT actor FROM audit_logs WHERE actor = %s AND action = %s AND student_id = %s AND office_id = %s AND reason LIKE %s",
            (10, "CLEARANCE_RECORD_CREATED", self.student_id, self.office_id, f"%{self.marker}%"),
        )
        self.assertIsNotNone(cur.fetchone())
        cur.close()
        conn.close()


if __name__ == "__main__":
    unittest.main()
