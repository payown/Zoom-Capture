"""Offline operator recovery preserves credentials and expires already signed-in sessions."""

import getpass
import io
import secrets
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from app import create_app
from config_manager import ConfigError
from runtime_secrets import bootstrap_token
from service import reset_owner_password


class OwnerRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = create_app(self.root / "config.json", self.root / "zoom_capture.db", testing=True)
        self.cfg = self.app.extensions["config_manager"]
        self.client = self.app.test_client()
        self.old = secrets.token_urlsafe(32)
        self.new = secrets.token_urlsafe(32)

    def post(self, route, **fields):
        csrf = self.client.get("/api/csrf").json["token"]
        return self.client.post(route, json=fields, headers={"X-CSRF-Token": csrf})

    def enroll(self):
        self.assertEqual(self.post("/api/setup", password=self.old, setup_code=bootstrap_token(self.root)).status_code, 200)

    def reset(self, replies, tty=True):
        with (patch("sys.stdin.isatty", return_value=tty), patch("sys.stderr.isatty", return_value=tty),
              patch("getpass.getpass", side_effect=replies), redirect_stdout(io.StringIO()) as out):
            reset_owner_password(self.cfg)
        return out.getvalue()

    def test_old_session_expired_and_account_keys_preserved(self):
        self.enroll()
        acct = self.cfg.add_account("Fixture", "account", "client", secrets.token_urlsafe(30))
        keys = self.root / ".zoom-capture-secrets"
        saved = {p.name: p.read_bytes() for p in keys.glob("*.key")}
        result = self.reset([self.new, self.new])
        self.assertIn("sessions have expired", result)
        self.assertNotIn(self.new, result)
        self.assertNotIn(self.new, self.cfg.config_path.read_text())
        self.assertEqual(self.client.get("/api/status").status_code, 401)
        self.assertEqual(self.post("/api/login", password=self.old).status_code, 401)
        self.assertEqual(self.post("/api/login", password=self.new).status_code, 200)
        self.assertEqual(saved, {p.name: p.read_bytes() for p in keys.glob("*.key")})
        self.assertEqual(self.cfg.get_account(acct["id"])["client_secret"], acct["client_secret"])

    def test_declines_unclaimed_piped_mismatched_or_unprotected_input(self):
        with self.assertRaisesRegex(ConfigError, "no enrolled owner"):
            self.reset([])
        self.enroll()
        original = self.cfg.config_path.read_bytes()
        with self.assertRaisesRegex(ConfigError, "TTY"):
            self.reset([], tty=False)
        for inputs in ([self.new, self.old], ["short"], [EOFError()]):
            with self.subTest(inputs=len(inputs)), self.assertRaises(ConfigError):
                self.reset(inputs)

        def no_echo_unavailable(prompt):
            warnings.warn("No terminal echo control", getpass.GetPassWarning)

        with self.assertRaisesRegex(ConfigError, "Secure entry"):
            self.reset(no_echo_unavailable)
        self.assertEqual(self.cfg.config_path.read_bytes(), original)
        self.assertEqual(self.client.get("/api/status").status_code, 200)
