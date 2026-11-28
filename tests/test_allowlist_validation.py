import unittest
from app import app


class AllowlistValidationTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 4

    def test_post_unexpected_field_rejected(self):
        resp = self.client.post(
            "/api/v1/clearance",
            json={
                "student_id": "2023-00999999",
                "status": "HOLD",
                "reason": "Validation test",
                "unexpected_field": "not allowed",
            },
        )
        self.assertEqual(resp.status_code, 400)

    def test_put_unexpected_field_rejected(self):
        resp = self.client.put(
            "/api/v1/clearance/999999",
            json={"status": "HOLD", "unexpected_field": "not allowed"},
        )
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
