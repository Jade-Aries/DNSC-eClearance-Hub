import unittest
from app import app


class InvalidJsonValidationTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 4

    def test_invalid_json_body_returns_400(self):
        resp = self.client.post(
            "/api/v1/clearance",
            data="{invalid json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_invalid_clearance_status_returns_400(self):
        resp = self.client.post(
            "/api/v1/clearance",
            json={
                "student_id": "2023-00999999",
                "status": "INVALID_STATUS",
                "reason": "Validation test",
            },
        )
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
