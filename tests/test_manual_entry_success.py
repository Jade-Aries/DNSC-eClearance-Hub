import unittest
import app as app_module
from app import app


class ManualEntrySuccessTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self._orig_client = getattr(app_module, "HubAPIClient", None)

    def tearDown(self):
        if self._orig_client is not None:
            app_module.HubAPIClient = self._orig_client

    def test_manual_entry_submission_succeeds(self):
        captured = {}

        class MockHubAPIClient:
            def __init__(self, **kwargs):
                pass

            def create_clearance(self, student_id, status, reason="", office_id=None):
                captured.update({"student_id": student_id, "status": status, "reason": reason})
                return {"success": True, "data": {"id": 999, "student_id": student_id, "status": status}}

            def get_offices(self):
                return {
                    "success": True,
                    "data": [
                        {"id": 1, "office_name": "Registrar"},
                        {"id": 2, "office_name": "Library"},
                        {"id": 3, "office_name": "Accounting"},
                        {"id": 4, "office_name": "Student Affairs"},
                    ],
                }

            def get_clearance_records(self, office_id=None):
                return {"success": True, "data": []}

            def get_students(self, page=1, size=20, search=None):
                return {"success": True, "data": []}

        app_module.HubAPIClient = MockHubAPIClient
        client = app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = 10
            sess["role"] = "staff"
            sess["username"] = "student_affairs_test"
            sess["office_id"] = 4

        resp = client.post(
            "/staff/create-manual-clearance",
            data={
                "student_id": "2023-00999999",
                "category": "Organization Membership",
                "status": "HOLD",
                "details": "TEST - Outstanding organization membership requirement",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(captured["student_id"], "2023-00999999")
        self.assertIn(b"created successfully", resp.data)


if __name__ == "__main__":
    unittest.main()
