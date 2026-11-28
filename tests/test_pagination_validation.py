import unittest
from app import app


class PaginationValidationTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 2

    def test_invalid_pagination_parameters_return_400(self):
        for endpoint in (
            "/api/v1/students?page=0&size=20",
            "/api/v1/students?page=1&size=101",
            "/api/v1/students?page=abc&size=20",
        ):
            resp = self.client.get(endpoint)
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {endpoint}")


if __name__ == "__main__":
    unittest.main()
