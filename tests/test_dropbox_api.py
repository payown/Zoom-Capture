"""Provider contracts use in-memory HTTP responses and never authenticate a real Dropbox user."""
import hashlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch

import requests

from dropbox_api import BLOCK, CHUNK, SCOPES, TOKEN, DropboxClient, DropboxError, _failure, hashes, validate_root


def response(code, body, headers=None):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status_code = code
    result.json.return_value = body
    result.headers = headers or {}
    return result


class DropboxAPITests(unittest.TestCase):
    def setUp(self):
        self.client = DropboxClient("fixture-app", "fixture-offline")
        self.addCleanup(self.client.close)
        self.post = self.enterContext(patch.object(self.client.session, "post"))

    def test_hash_across_block_boundary_and_empty(self):
        data = b"a" * BLOCK + b"z"
        expected = hashlib.sha256(hashlib.sha256(data[:-1]).digest() + hashlib.sha256(b"z").digest()).hexdigest()
        ordinary, remote, size = hashes(io.BytesIO(data))
        self.assertEqual((remote, size), (expected, len(data)))
        self.assertNotEqual(ordinary, remote)
        self.assertEqual(hashes(io.BytesIO())[1], hashlib.sha256(b"").hexdigest())

    def test_short_lived_token_renewed_once_without_redirecting_secrets(self):
        self.post.side_effect = [response(200, {"access_token":"first","expires_in":3600}), response(401, {}),
                                 response(200, {"access_token":"second","expires_in":3600}),
                                 response(200, {"account_id":"fixture-id"})]
        self.assertEqual(self.client.account(), "fixture-id")
        calls = self.post.call_args_list
        self.assertEqual(calls[2].kwargs["data"]["grant_type"], "refresh_token")
        self.assertEqual(calls[1].kwargs["headers"]["Authorization"], "Bearer first")
        self.assertEqual(calls[3].kwargs["headers"]["Authorization"], "Bearer second")
        self.assertTrue(all(c.kwargs["allow_redirects"] is False for c in calls))

    def test_invalid_refresh_never_sends_or_caches_the_returned_bearer(self):
        for lifetime in (None, True, 0, -1, float("inf")):
            with self.subTest(lifetime=lifetime):
                self.post.reset_mock()
                self.post.return_value = response(200, {"access_token": "fixture-token", "expires_in": lifetime})
                with self.assertRaises(DropboxError) as error:
                    self.client.account()
                self.assertNotIn("fixture-token", str(error.exception))
                self.assertIsNone(self.client.token)
                self.assertEqual(self.post.call_count, 1)

    def test_browser_exchange_fields_scopes_and_revoked_grant_errors(self):
        uri = "http://localhost:5500/oauth/dropbox/callback"
        grant = {"account_id":"fixture", "refresh_token":"synthetic-refresh", "scope":SCOPES}
        with patch("dropbox_api.ProviderSession.post", return_value=response(200, grant)) as post:
            result = DropboxClient.exchange_code("fixture-app", "fixture-code", "fixture-verifier", redirect_uri=uri)
            self.assertEqual(set(result), {"account_id", "refresh_token"})
            self.assertEqual(post.call_args.args, (TOKEN,))
            self.assertEqual(post.call_args.kwargs["data"], {
                "grant_type":"authorization_code", "client_id":"fixture-app", "code":"fixture-code",
                "code_verifier":"fixture-verifier", "redirect_uri":uri,
            })
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            post.return_value = response(200, grant | {"scope":SCOPES + " sharing.write"})
            with self.assertRaisesRegex(DropboxError, "permissions"):
                DropboxClient.exchange_code("fixture-app", "fixture-code", "fixture-verifier")
            self.assertNotIn("redirect_uri", post.call_args.kwargs["data"])
        self.post.return_value = response(400, {"error":"invalid_grant", "error_description":"sensitive fixture"})
        with self.assertRaisesRegex(DropboxError, "Reauthorize") as denied:
            self.client.account()
        self.assertNotIn("sensitive fixture", str(denied.exception))
        self.assertEqual(denied.exception.kind, "action")
        self.assertEqual(self.post.call_count, 1)

    def test_destination_check_reports_verified_email_without_using_it_as_identity(self):
        profile = {"account_id":"stable-id", "email":"owner@example.test"}
        for verified in (True, False):
            with self.subTest(verified=verified), patch.object(self.client, "call", side_effect=[
                profile | {"email_verified":verified}, {"used":12, "allocation":{"allocated":32}}
            ]) as call:
                result = self.client.check("")
                self.assertEqual(result["account_id"], "stable-id")
                self.assertEqual(result["verified_email"], profile["email"] if verified else None)
                self.assertEqual([c.args[0] for c in call.call_args_list], ["users/get_current_account", "users/get_space_usage"])

    def test_rate_limits_outages_quota_permission_and_missing_paths(self):
        for code, tags, kind in [
            (429, {}, "throttle"), (503, {}, "retry"), (409, {".tag":"path","path":{".tag":"insufficient_space"}}, "action"),
            (507, {}, "action"), (409, {".tag":"path","path":{".tag":"not_found"}}, "missing"),
            (409, {".tag":"lookup_failed","lookup_failed":{".tag":"incorrect_offset"}}, "session"),
            (409, {".tag":"path","path":{".tag":"conflict"}}, "conflict"), (403, {}, "action")
        ]:
            with self.subTest(code=code, kind=kind):
                failure = _failure(response(code, {"error":tags,"error_summary":"private response"}, {"Retry-After":"137"}))
                self.assertEqual(failure.kind, kind)
                self.assertNotIn("private response", str(failure))
                if code == 429:
                    self.assertEqual(failure.delay, 137)
        self.post.side_effect = requests.ConnectionError("private signed path")
        with self.assertRaisesRegex(DropboxError, "unavailable"):
            self.client.account()

    def test_session_chunks_resume_exact_offset_and_never_replace(self):
        data = b"1" * (2 * CHUNK) + b"end"
        calls = []
        progress = []
        def remote(route, arg, *, content):
            calls.append((route,arg,len(content)))
            if route.endswith("/start"):
                return {"session_id":"fixture"}
            if route.endswith("/finish"):
                return {"id":"id:fixture"}
            return {}
        def interrupt(session, offset):
            progress.append((session, offset))
            if offset == CHUNK:
                raise SystemExit
        with patch.object(self.client, "call", side_effect=remote):
            with self.assertRaises(SystemExit):
                self.client.upload(io.BytesIO(data),len(data),"/dest",None,0,interrupt,lambda: None)
            receipt = self.client.upload(io.BytesIO(data),len(data),"/dest",*progress[-1],lambda *args: None,lambda: None)
        self.assertEqual(receipt["id"], "id:fixture")
        self.assertEqual([r for r,_,_ in calls], ["files/upload_session/start","files/upload_session/append_v2",
                                                  "files/upload_session/append_v2","files/upload_session/finish"])
        self.assertEqual(calls[-1][1]["cursor"]["offset"], 2 * CHUNK)
        self.assertEqual(calls[-1][1]["commit"], {"path":"/dest","mode":"add","autorename":False,"strict_conflict":True})

    def test_invalid_roots_and_metadata_fail_closed(self):
        for path in ("relative","//nested","/folder/../x","/bad*","/end.","/tab\tname","/"+"界"*100):
            with self.assertRaises(DropboxError):
                validate_root(path)
        self.assertEqual(validate_root("/Long recordings/音声"), "/Long recordings/音声")
        with patch.object(self.client, "call", return_value={}):
            with self.assertRaises(DropboxError):
                self.client.metadata("/path")
        with patch.object(self.client, "metadata", return_value=None):
            with self.assertRaisesRegex(DropboxError, "missing"):
                self.client.folder_id("/missing")

    def test_http_upload_transmits_ascii_header_with_unicode_path(self):
        self.post.side_effect = [response(200, {"access_token":"short","expires_in":45}), response(200, {"id":"id:fixture"})]
        self.client.call("files/upload", self.client.commit("/音声.m4a"), content=b"x")
        header = self.post.call_args.kwargs["headers"]["Dropbox-API-Arg"]
        self.assertTrue(header.isascii())
        self.assertEqual(json.loads(header)["path"], "/音声.m4a")
