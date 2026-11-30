"""Defensive transport contracts exercised entirely with synthetic responses."""

import unittest
from unittest.mock import MagicMock, patch

import requests
from zoom_api import ZoomClient, ZoomAuthError, ZoomAPIError


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.client = ZoomClient("example", "client", "credential")
        self.client._session.close()
        self.client._session = MagicMock()

    def test_authentication_errors_exclude_upstream_body(self):
        self.client._session.post.return_value.status_code = 400
        self.client._session.post.return_value.text = "synthetic-private-detail"
        with self.assertRaises(ZoomAuthError) as error:
            self.client.authenticate()
        self.assertNotIn("synthetic-private-detail", str(error.exception))
        self.assertIn("400", str(error.exception))

    def test_request_exception_excludes_private_context(self):
        self.client.authenticate = MagicMock(return_value="synthetic")
        self.client._session.request.side_effect = requests.Timeout("synthetic-private-detail")
        with patch("time.sleep"), self.assertRaises(ZoomAPIError) as error:
            self.client._request_with_retry("GET", "https://api.zoom.us/v2/users/secret-id")
        self.assertNotIn("synthetic-private-detail", str(error.exception))
        self.assertNotIn("secret-id", str(error.exception))

    def test_provider_backoff_and_auth_renewal(self):
        token = MagicMock(status_code=200)
        token.json.return_value = {"access_token": "t", "expires_in": 3600}
        limited = MagicMock(status_code=429, headers={"Retry-After": "120"})
        self.client._session.post.return_value = token
        self.client._session.request.side_effect = [
            MagicMock(status_code=401),
            limited,
            MagicMock(status_code=200),
        ]
        with patch("time.sleep") as pause:
            self.client._request_with_retry("GET", "https://api.zoom.us/v2/users")
        self.assertEqual(self.client._session.post.call_count, 2)
        self.assertGreaterEqual(max(call.args[0] for call in pause.call_args_list), 120)

    def test_permission_error_names_expected_scope(self):
        self.client.authenticate = MagicMock(return_value="synthetic")
        self.client._session.request.return_value = MagicMock(status_code=403)
        with self.assertRaisesRegex(
            ZoomAPIError, "cloud_recording:read:list_user_recordings:admin"
        ):
            self.client._request_with_retry(
                "GET",
                "https://api.zoom.us/v2/users/fixture/recordings",
                scope="cloud_recording:read:list_user_recordings:admin",
            )
