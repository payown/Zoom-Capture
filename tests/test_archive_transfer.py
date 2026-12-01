"""Media is streamed to a new private stage. All HTTP responses here are fakes."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from zoom_api import ZoomAPIError, ZoomClient, ZoomRateLimitError


def response(status=200, headers=None):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status_code = status
    result.headers = headers or {}
    result.iter_content.return_value = [b"1234"]
    return result


class TransferTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stage = root / (".zc-" + "0" * 20 + "-" + "1" * 32 + ".part")
        self.client = ZoomClient("fixture", "fixture", "fixture")
        self.addCleanup(self.client.close)
        self.auth = self.enterContext(patch.object(self.client, "authenticate", return_value="fixture-token"))
        self.get = self.enterContext(patch.object(self.client._session, "get"))
        self.url = "https://us02web.zoom.us/rec/download/item"

    def test_regional_and_signed_cdn(self):
        with patch.dict(os.environ, {"ZOOM_CAPTURE_MEDIA_CDN_HOSTS": "media.example.test"}):
            self.get.side_effect = [response(302, {"Location": "https://media.example.test/fixture"}), response()]
            self.client.download_recording(self.url, self.stage, 4)
        self.assertEqual(self.stage.read_bytes(), b"1234")
        first, second = self.get.call_args_list
        self.assertIn("Authorization", first.kwargs["headers"])
        self.assertNotIn("Authorization", second.kwargs["headers"])
        self.assertFalse(first.kwargs["allow_redirects"])

    def test_unauthorized_destinations_rejected_and_redacted(self):
        for url in ["http://zoom.us/item", "https://unapproved.example.test/?fixture-secret"]:
            with self.assertRaises(ZoomAPIError) as caught:
                self.client.download_recording(url, self.stage)
            self.assertNotIn("fixture-secret", str(caught.exception))
        self.get.assert_not_called()
        self.get.return_value = response(302, {"Location": "https://unapproved.example.test/"})
        with self.assertRaises(ZoomAPIError):
            self.client.download_recording(self.url, self.stage)
        self.assertEqual(self.get.call_count, 1)
        self.get.return_value = response(302, {"Location": "https://[fixture-private"})
        with self.assertRaises(ZoomAPIError) as caught:
            self.client.download_recording(self.url, self.stage)
        self.assertNotIn("fixture-private", str(caught.exception))

    def test_refuses_existing_file_and_public_filename(self):
        self.get.return_value = response()
        for path in (self.stage, self.stage.with_suffix(".m4a")):
            path.write_bytes(b"preserve")
            with self.assertRaises((FileExistsError, ValueError)):
                self.client.download_recording(self.url, path)
            self.assertEqual(path.read_bytes(), b"preserve")

    def test_conflicting_length_and_oversized_chunks_are_stopped_before_write(self):
        self.get.return_value = response(headers={"Content-Length":"999"})
        with self.assertRaises(ZoomAPIError):
            self.client.download_recording(self.url, self.stage, 4)
        self.assertFalse(self.stage.exists())
        body = response()
        body.iter_content.return_value = [b"12", b"3456", b"7"]
        self.get.return_value = body
        with self.assertRaises(ZoomAPIError):
            self.client.download_recording(self.url, self.stage, 4)
        self.assertEqual(self.stage.read_bytes(), b"12")

    def test_clean_early_eof_is_unverified(self):
        self.get.return_value = response(headers={"Content-Length":"8"})
        with self.assertRaises(ZoomAPIError):
            self.client.download_recording(self.url, self.stage)
        self.assertEqual(self.stage.read_bytes(), b"1234")

    def test_auth_refresh_once_and_rate_limit_preserved(self):
        self.get.side_effect = [response(401), response(429, {"Retry-After":"125"})]
        with self.assertRaises(ZoomRateLimitError) as caught:
            self.client.download_recording(self.url, self.stage)
        self.assertEqual(self.auth.call_count, 2)
        self.assertEqual(caught.exception.retry_after, 125)

    def test_failures_leave_handle_reusable_no_double_close(self):
        failed = response()
        failed.iter_content.side_effect = requests.ConnectionError("private signed path")
        self.get.side_effect = [failed]
        with patch("os.close", wraps=os.close) as close, self.assertRaises(ZoomAPIError) as caught:
            self.client.download_recording(self.url, self.stage)
        close.assert_not_called()
        self.assertNotIn("signed path", str(caught.exception))
        self.stage.unlink()
