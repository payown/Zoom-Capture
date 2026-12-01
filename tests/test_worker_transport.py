"""Defensive transport contracts exercised entirely with synthetic responses."""

import unittest
from io import BytesIO
from pathlib import Path
import tempfile
import time
from unittest.mock import MagicMock, patch

import requests
from dropbox_api import DropboxClient, DropboxError
from zoom_api import ZoomClient, ZoomAuthError, ZoomAPIError


class ProviderRedirectTests(unittest.TestCase):
    def test_redirect_bodies_are_closed_unread_and_targets_stay_private(self):
        zoom = ZoomClient("fixture", "fixture", "fixture")
        dropbox = DropboxClient("fixture", "fixture")
        authorized_dropbox = DropboxClient("fixture", "fixture")
        authorized_dropbox.token = "fixture"
        authorized_dropbox.expires = time.monotonic() + 60
        self.addCleanup(zoom.close)
        self.addCleanup(dropbox.close)
        self.addCleanup(authorized_dropbox.close)
        stage = Path(self.enterContext(tempfile.TemporaryDirectory())) / (".zc-" + "0"*20 + "-" + "1"*32 + ".part")
        obtain_zoom_token = zoom.authenticate
        self.enterContext(patch.object(zoom, "authenticate", return_value="fixture"))
        requests_to_check = (
            (obtain_zoom_token, ZoomAuthError),
            (lambda: zoom._request_with_retry("GET", "https://api.zoom.us/v2/users"), ZoomAPIError),
            (lambda: zoom.download_recording("https://zoom.us/recording", stage), ZoomAPIError),
            (dropbox.account, DropboxError),
            (authorized_dropbox.account, DropboxError),
        )
        for invoke, error in requests_to_check:
            with self.subTest(invoke=invoke):
                reply = requests.Response()
                reply.status_code = 302
                reply.headers["Location"] = "https://cdn.example.test/fixture-private"
                reply.raw = MagicMock(spec=BytesIO)
                reply.raw.read.side_effect = AssertionError("An unused redirect body was read.")
                with patch("requests.adapters.HTTPAdapter.send", return_value=reply) as send, self.assertRaises(error) as rejected:
                    invoke()
                self.assertNotIn("fixture-private", str(rejected.exception))
                reply.raw.close.assert_called_once()
                send.assert_called_once()
        self.assertFalse(stage.exists())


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

    def test_token_origin_and_expiration_follow_the_current_grant(self):
        token = MagicMock(status_code=200)
        token.json.return_value = {"access_token": "fixture", "expires_in": 180,
                                   "api_url": "https://api-us.zoom.us:443/"}
        self.client._session.post.return_value = token
        with patch("zoom_transport.time.monotonic", side_effect=[1000, 1010, 1081, 1081]):
            self.client.authenticate()
            self.assertEqual(self.client._base, "https://api-us.zoom.us/v2")
            self.client.authenticate()
            self.assertEqual(self.client._session.post.call_count, 1)
            del token.json.return_value["api_url"]
            self.client.authenticate()
            self.assertEqual(self.client._base, "https://api.zoom.us/v2")
        self.assertFalse(self.client._session.post.call_args.kwargs["allow_redirects"])

    def test_incomplete_grants_do_not_authorize_an_api_request(self):
        token = MagicMock(status_code=200)
        self.client._session.post.return_value = token
        for extra in ({}, {"expires_in": 0}, {"expires_in": True}, {"expires_in": 60, "api_url": {}},
                      {"expires_in": 60, "api_url": "https://api.zoom.us:fixture-private"}):
            with self.subTest(extra=extra):
                token.json.return_value = {"access_token": "fixture-token", **extra}
                with self.assertRaises(ZoomAuthError) as error:
                    self.client._request_with_retry("GET", "https://api.zoom.us/v2/users")
                self.assertNotIn("fixture-", str(error.exception))
                self.assertIsNone(self.client._access_token)
                self.client._session.request.assert_not_called()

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
