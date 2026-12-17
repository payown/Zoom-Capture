"""Owner enrollment, credential escrow and accessible Dropbox controls, with no provider traffic."""

import base64
import hashlib
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from cryptography.fernet import Fernet

from app import create_app
from config_manager import ConfigError, ConfigManager
from runtime_secrets import bootstrap_token
from state_backup import backup_manifest, copy_backup


class DropboxDashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "private"
        self.root.mkdir(mode=0o700)
        self.app = create_app(self.root / "config.json", self.root / "zoom_capture.db", testing=True)
        self.client = self.app.test_client()
        self.cfg = self.app.extensions["config_manager"]
        self.token = self.client.get("/api/csrf").json["token"]
        self.password = secrets.token_urlsafe(26)
        self.post("/api/setup", password=self.password, setup_code=bootstrap_token(self.root))
        self.token = self.client.get("/api/csrf").json["token"]
        self.refresh_token = secrets.token_urlsafe(64)
        self.revision = ""
        isolation = patch("requests.sessions.Session.send", side_effect=AssertionError("Unexpected provider access"))
        isolation.start()
        self.addCleanup(isolation.stop)

    def post(self, path, **data):
        return self.client.post(path, json=data, headers={"X-CSRF-Token": self.token})

    def action(self, action, **data):
        response = self.post("/api/dropbox/" + action, revision=self.revision, **data)
        if response.json and "revision" in response.json:
            self.revision = response.json["revision"]
        return response

    def authorize(self, account="disposable-account"):
        prepared = self.action("authorization", app_key="fixtureApp")
        self.assertEqual(prepared.status_code, 200, prepared.data)
        grant = {"account_id": account, "refresh_token": self.refresh_token}
        with patch("dropbox_api.DropboxClient.exchange_code", return_value=grant) as exchange:
            response = self.action("connect", code=secrets.token_urlsafe(24))
        exchange.assert_called_once()
        return response

    def browser_post(self, action, *, origin="http://localhost:5500", **data):
        return self.client.post("/api/dropbox/" + action, base_url=origin, json={"mode": "browser", **data},
                                headers={"X-CSRF-Token": self.token})

    def start_browser(self):
        result = self.browser_post("authorization", revision=self.cfg.get_dropbox()["revision"], app_key="fixtureApp")
        self.assertEqual(result.status_code, 200, result.data)
        query = parse_qs(urlsplit(result.json["authorization_url"]).query)
        self.assertEqual(query["redirect_uri"], ["http://localhost:5500/oauth/dropbox/callback"])
        self.assertEqual(query["scope"], ["account_info.read files.metadata.read files.content.write"])
        self.assertEqual(query["token_access_type"], ["offline"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["force_reapprove"], ["true"])
        self.assertNotIn(query["state"][0], self.cfg.config_path.read_text())
        return query["state"][0]

    def test_browser_origin_pkce_success_replay_and_wrong_session(self):
        state = self.start_browser()
        stored = self.cfg.get_dropbox(secrets=True)
        code = secrets.token_urlsafe(48)
        callback = "/oauth/dropbox/callback"
        shell = self.app.test_client().get(callback, base_url="http://localhost:5500", query_string={"code": code, "state": state})
        self.assertEqual(shell.status_code, 200)
        self.assertNotIn("Set-Cookie", shell.headers)
        self.assertNotIn(code.encode(), shell.data)
        self.assertNotIn(state.encode(), shell.data)
        self.assertTrue(shell.cache_control.no_store)
        self.assertEqual(shell.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(self.client.get(callback, base_url="http://127.0.0.1:5500").status_code, 400)
        for origin in ("http://localhost:5000", "https://localhost:5500"):
            self.assertEqual(self.browser_post("authorization", origin=origin, app_key="fixtureApp",
                                              revision=stored["revision"]).status_code, 400)
            self.assertEqual(self.browser_post("connect", origin=origin, state=state, code=code).status_code, 400)
        for changes in ({"redirect_uri": "https://untrusted.invalid/return"}, {"next": "//untrusted.invalid"}):
            rejection = self.browser_post("connect", state=state, code=code, **changes)
            self.assertEqual(rejection.status_code, 400)
            self.assertNotIn("Location", rejection.headers)
        other = self.app.test_client()
        other.post("/api/login", json={"password": self.password},
                   headers={"X-CSRF-Token": other.get("/api/csrf").json["token"]})
        self.assertEqual(other.post("/api/dropbox/connect", base_url="http://localhost:5500",
                                    json={"mode":"browser", "code":code, "state":state},
                                    headers={"X-CSRF-Token":other.get("/api/csrf").json["token"]}).status_code, 400)
        grant = {"account_id": "disposable-account", "refresh_token": self.refresh_token}
        with patch("dropbox_api.DropboxClient.exchange_code", return_value=grant) as exchange:
            success = self.browser_post("connect", state=state, code=code)
            self.assertEqual(success.status_code, 200, success.data)
            self.assertEqual(self.browser_post("connect", state=state, code=code).status_code, 400)
            exchange.assert_called_once_with("fixtureApp", code, stored["oauth_verifier"],
                                             redirect_uri="http://localhost:5500/oauth/dropbox/callback")
        self.assertNotIn(self.refresh_token, success.text)
        self.assertNotIn(self.refresh_token, self.cfg.config_path.read_text())
        self.assertIn("disposable-account", self.client.get("/dropbox").text)

    def test_browser_denial_expiry_malformed_state_and_concurrent_start(self):
        old = self.start_browser()
        current = self.start_browser()
        self.assertNotEqual(old, current)
        with patch("dropbox_api.DropboxClient.exchange_code") as exchange:
            for bad_state in (old, None, "", "x", [], "x" * 43):
                self.assertEqual(self.browser_post("connect", state=bad_state, code="fixture").status_code, 400)
            self.assertEqual(self.action("connect", code="fixture").status_code, 400)
            denial = self.browser_post("connect", state=current, error="access_denied")
            self.assertIn("declined", denial.json["error"])
            self.assertEqual(self.browser_post("connect", state=current, code="fixture").status_code, 400)
            for extra in ({}, {"code": ""}, {"code": ["fixture"]}, {"code":"fixture", "error":"access_denied"}):
                self.assertEqual(self.browser_post("connect", state=self.start_browser(), **extra).status_code, 400)
            state = self.start_browser()
            with patch("time.time", return_value=self.cfg.get_dropbox(secrets=True)["oauth_expiry"] + 1):
                self.assertEqual(self.browser_post("connect", state=state, code="fixture").status_code, 400)
            exchange.assert_not_called()

    def test_offline_expired_login_and_signout_during_exchange(self):
        self.authorize()
        state = self.start_browser()
        self.app.config["OFFLINE_INSPECTION"] = True
        with patch("dropbox_api.DropboxClient.exchange_code") as exchange:
            self.assertEqual(self.browser_post("connect", state=state, code="fixture").status_code, 409)
            self.assertEqual(self.action("test", root="/Fixture").status_code, 409)
            exchange.assert_not_called()
        self.app.config["OFFLINE_INSPECTION"] = False
        with patch("time.time", return_value=max(self.cfg.get_auth()["sessions"].values()) + 1):
            self.assertEqual(self.browser_post("connect", state=state, code="fixture").status_code, 401)
        def revoke(*args, **kwargs):
            self.cfg.revoke_session(next(iter(self.cfg.get_auth()["sessions"])))
            return {"refresh_token": "replacement", "account_id": "disposable-account"}
        with patch("dropbox_api.DropboxClient.exchange_code", side_effect=revoke):
            self.assertEqual(self.browser_post("connect", state=state, code="fixture").status_code, 400)
        self.assertEqual(self.cfg.get_dropbox(secrets=True)["refresh_token"], self.refresh_token)

    def test_pkce_session_binding_and_replay(self):
        response = self.action("authorization", app_key="fixtureApp")
        parsed = urlsplit(response.json["authorization_url"])
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path), ("https", "www.dropbox.com", "/oauth2/authorize"))
        params = parse_qs(parsed.query)
        self.assertEqual(params["token_access_type"], ["offline"])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn("redirect_uri", params)
        challenge = params["code_challenge"][0]
        verifier = self.cfg.get_dropbox(secrets=True)["oauth_verifier"]
        self.assertEqual(challenge, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode())
        self.assertNotIn(verifier, response.text)
        self.assertNotIn(verifier, self.cfg.config_path.read_text())
        self.post("/logout")
        self.token = self.client.get("/api/csrf").json["token"]
        self.post("/api/login", password=self.password)
        self.token = self.client.get("/api/csrf").json["token"]
        self.assertEqual(self.action("connect", code="fixture").status_code, 400)
        self.assertEqual(self.authorize().status_code, 200)
        self.assertEqual(self.action("connect", code="fixture").status_code, 400)

    def test_secret_backup_restart_and_disconnect(self):
        self.assertEqual(self.authorize().status_code, 200)
        self.assertNotIn(self.refresh_token, self.cfg.config_path.read_text())
        self.assertNotIn("refresh_token", self.cfg.get_dropbox())
        self.assertNotIn(self.refresh_token, self.client.get("/dropbox").text)
        self.assertNotIn(self.refresh_token, self.client.get("/api/settings").text)
        self.assertFalse(self.cfg.get_dropbox()["enabled"])
        copied = self.temp / "restored"
        copy_backup(self.root, copied)
        backup_manifest(copied, seal=False)
        self.assertEqual(ConfigManager(copied / "config.json").get_dropbox(secrets=True)["refresh_token"], self.refresh_token)
        with patch.dict(os.environ, {"ZOOM_CAPTURE_ENCRYPTION_KEY": Fernet.generate_key().decode()}):
            with self.assertRaisesRegex(ConfigError, "Dropbox credentials"):
                backup_manifest(copied, seal=False)
        self.assertEqual(self.action("disconnect").status_code, 200)
        self.assertFalse(self.cfg.get_dropbox()["connected"])
        self.assertEqual(self.authorize(account="other-account").status_code, 400)
        self.assertFalse(self.cfg.get_dropbox()["connected"])
        self.assertEqual(self.action("authorization", app_key="anotherApp").status_code, 400)

    def test_connection_policy_and_queue_controls(self):
        self.authorize()
        policy = {"root": "/Approved", "enabled": True, "retention_days": 2, "retention": "days"}
        self.assertEqual(self.action("settings", **policy).status_code, 400)
        self.assertEqual(self.action("settings", **(policy | {"root": "../bad"})).status_code, 400)
        with patch("dropbox_api.DropboxClient") as cls:
            client = cls.return_value
            client.check.return_value = {"account_id": "disposable-account", "used": 100, "allocated": 200}
            self.assertEqual(self.action("test", root="/Approved", write=True).json["allocated"], 200)
            self.assertEqual([c.kwargs["write"] for c in client.check.call_args_list], [False, True])
            old = self.revision
            self.assertEqual(self.action("settings", **policy, delete_authorized=True).status_code, 200)
            self.assertTrue(self.cfg.get_dropbox()["delete_authorized"])
            self.assertEqual(self.post("/api/dropbox/disconnect", revision=old).status_code, 400)
            self.assertTrue(self.cfg.get_dropbox()["connected"])
            client.check.return_value = {"account_id": "different"}
            client.check.reset_mock()
            self.assertEqual(self.action("test", root="/Approved", write=True).status_code, 400)
            client.check.assert_called_once_with("/Approved", write=False)
        self.assertEqual(self.action("retry").status_code, 200)
        self.assertEqual(self.action("reconcile").status_code, 200)

    def test_accessibility_and_authentication(self):
        page = BeautifulSoup(self.client.get("/dropbox").data, "html.parser")
        self.assertEqual(page.select_one("main h1").text, "Dropbox archive")
        self.assertTrue(page.select_one('nav a[aria-current="page"][href="/dropbox"]'))
        self.assertTrue(page.select_one('input[name="code"][type="password"]'))
        self.assertTrue(page.select_one('label[for="dropboxRoot"]'))
        self.assertFalse(page.select_one('input[name="delete_authorized"]').has_attr("checked"))
        for label in ("Verified in Dropbox", "Awaiting remote verification", "Failed remote verification"):
            self.assertIn(label, page.get_text())
        self.assertEqual(self.client.post("/api/dropbox/authorization", json={"app_key": "fixture"}).status_code, 403)
        self.assertEqual(self.action("authorization", app_key="fixture").status_code, 200)
        self.app.config["OFFLINE_INSPECTION"] = True
        for action in ("authorization", "connect", "retry", "reconcile", "test"):
            self.assertEqual(self.action(action).status_code, 409)
        self.post("/logout")
        self.assertEqual(self.client.get("/api/dropbox/status").status_code, 401)
        self.assertEqual(self.client.get("/dropbox").location, "/login")

    def test_expiry_and_disconnect_during_exchange(self):
        self.action("authorization", app_key="fixture")
        with patch("dropbox_dashboard.time.time", return_value=self.cfg.get_dropbox(secrets=True)["oauth_expiry"] + 1):
            self.assertEqual(self.action("connect", code="fixture").status_code, 400)
        self.action("authorization", app_key="fixture")

        def disconnect(*args, **kwargs):
            self.cfg.update_dropbox({"enabled": False}, revision=self.cfg.get_dropbox()["revision"])
            return {"refresh_token": self.refresh_token, "account_id": "fixture"}

        with patch("dropbox_api.DropboxClient.exchange_code", side_effect=disconnect):
            self.assertEqual(self.action("connect", code="fixture").status_code, 400)
        self.assertFalse(self.cfg.get_dropbox()["connected"])

    def test_review_all_pages_and_authorize_only_the_selected_ambiguous_commit(self):
        from dropbox_archive import AMBIGUOUS

        self.authorize()
        self.cfg.update_settings({"base_archive_path": str(self.root)})
        worker = self.app.extensions["scheduler_service"]
        keys = [f"{i:064x}" for i in range(101)]
        local = worker.archive._root_name(self.root)
        with worker.ledger.connection() as db:
            db.executemany("""INSERT INTO dropbox_jobs(object_key,root,account,app_key,folder,destination,
                    bytes,sha256,status,error,commit_started,retry_at)
                VALUES(?,?,'disposable-account','fixtureApp','','/fixture.m4a',1,'fixture',
                       'action_required',?,1,600)""", [(key, local, AMBIGUOUS) for key in keys])
        first = self.client.get("/dropbox")
        self.assertIn("Next 100 uploads", first.text)
        second = BeautifulSoup(self.client.get("/dropbox?page=2").data, "html.parser")
        self.assertEqual(len(second.select("form.ambiguousUpload")), 1)
        key = second.select_one(".ambiguousUpload [name='object_key']")["value"]
        self.assertEqual(key, keys[-1])
        self.assertEqual(self.action("retry").status_code, 200)
        self.assertEqual(self.action("retry-ambiguous", object_key=key, confirm=False).status_code, 400)
        self.assertEqual(self.action("retry-ambiguous", object_key=key, confirm=True).status_code, 200)
        with worker.ledger.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM dropbox_jobs WHERE commit_started=1").fetchone()[0], 100)
