import unittest

from email.message import Message
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import registrar_client


class TestRegistrarClient(unittest.TestCase):

    def setUp(self):
        self.api_key_patcher = patch.object(
            registrar_client,
            "API_KEY",
            "test-key"
        )
        self.api_key_patcher.start()

    def tearDown(self):
        self.api_key_patcher.stop()

    def http_error(self, status, message="test error", headers=None):
        return HTTPError(
            "http://registrar.test/api/v1/students",
            status,
            message,
            headers,
            None
        )

    def test_unauthorized_response_raises_authentication_error(self):
        with patch(
            "registrar_client.urllib.request.urlopen",
            side_effect=self.http_error(401)
        ):
            with self.assertRaises(
                registrar_client.RegistrarAuthenticationError
            ):
                registrar_client.make_request("/api/v1/students")

    def test_server_error_is_reported(self):
        with patch(
            "registrar_client.urllib.request.urlopen",
            side_effect=self.http_error(500)
        ):
            with self.assertRaisesRegex(
                registrar_client.RegistrarAPIError,
                "HTTP 500"
            ):
                registrar_client.make_request("/api/v1/students")

    def test_temporary_503_is_retried(self):
        headers = Message()
        headers["Retry-After"] = "0"
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":[]}'

        with (
            patch(
                "registrar_client.urllib.request.urlopen",
                side_effect=[self.http_error(503, headers=headers), response]
            ) as urlopen,
            patch("registrar_client.time.sleep")
        ):
            result = registrar_client.make_request("/api/v1/students")

        self.assertEqual(result, {"data": []})
        self.assertEqual(urlopen.call_count, 2)

    def test_connection_timeout_is_reported(self):
        with patch(
            "registrar_client.urllib.request.urlopen",
            side_effect=TimeoutError()
        ):
            with self.assertRaises(
                registrar_client.RegistrarConnectionError
            ):
                registrar_client.make_request("/api/v1/students")

    def test_network_failure_is_reported(self):
        with patch(
            "registrar_client.urllib.request.urlopen",
            side_effect=URLError("offline")
        ):
            with self.assertRaises(
                registrar_client.RegistrarConnectionError
            ):
                registrar_client.make_request("/api/v1/students")

    def test_invalid_json_is_reported(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"not-json"

        with patch(
            "registrar_client.urllib.request.urlopen",
            return_value=response
        ):
            with self.assertRaisesRegex(
                registrar_client.RegistrarAPIError,
                "invalid JSON"
            ):
                registrar_client.make_request("/api/v1/students")


if __name__ == "__main__":
    unittest.main(verbosity=2)
