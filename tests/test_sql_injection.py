import unittest
from app import app


class SqlInjectionValidationTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["office_id"] = 2

    def test_search_parameter_is_parameterized(self):
        resp = self.client.get("/api/v1/students", query_string={"page": 1, "size": 50, "search": "' OR '1'='1"})
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body.get("success"))
        records = body.get("data", [])
        if isinstance(records, dict):
            records = records.get("items", [])
        self.assertEqual(len(records), 0)


if __name__ == "__main__":
    unittest.main()
