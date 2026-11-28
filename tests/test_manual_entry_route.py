import unittest
from app import app


class ManualEntryRouteTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True

    def _make_client(self, role=None, office_id=None):
        client = app.test_client()
        if role:
            with client.session_transaction() as sess:
                sess["user_id"] = 10
                sess["role"] = role
                sess["username"] = "test_user"
                if office_id is not None:
                    sess["office_id"] = office_id
        return client

    def test_unauthenticated_and_unauthorized_access_blocked(self):
        for role, office_id in [(None, None), ("student", None), ("staff", 2)]:
            client = self._make_client(role=role, office_id=office_id)
            resp = client.post("/staff/create-manual-clearance", data={}, follow_redirects=False)
            self.assertIn(resp.status_code, (302, 401, 403))

    def test_validation_rejects_missing_or_invalid_inputs(self):
        client = self._make_client(role="staff", office_id=4)
        payloads = [
            {"student_id": "", "category": "", "status": "HOLD", "details": ""},
            {"student_id": "2023-00999999", "category": "Invalid Category", "status": "HOLD", "details": "Test"},
            {"student_id": "2023-00999999", "category": "Organization Membership", "status": "INVALID", "details": "Test"},
        ]
        for payload in payloads:
            resp = client.post("/staff/create-manual-clearance", data=payload, follow_redirects=False)
            self.assertIn(resp.status_code, (302, 400))


if __name__ == "__main__":
    unittest.main()
