import unittest
from unittest.mock import MagicMock
from hub_api_client import HubAPIClient


class HubAPIClientTests(unittest.TestCase):
    def test_client_methods_parse_responses_without_live_server(self):
        client = HubAPIClient(base_url="http://localhost:5000")
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"Content-Type": "application/json"}
        mock_resp.json.return_value = {"success": True, "data": []}
        client.session.request = MagicMock(return_value=mock_resp)

        res = client.get_students(page=1, size=5)
        self.assertTrue(res.get("success"))


if __name__ == "__main__":
    unittest.main()
