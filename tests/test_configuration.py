import json
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from config_manager import ConfigManager
import runtime_secrets


def change_config(path, kind):
    manager = ConfigManager(path)
    if kind == "setting":
        manager.update_settings({"run_time": "14:45"})
    else:
        manager.add_account("Example", "tenant", "app", "fixture-secret")


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.json"
        self.manager = ConfigManager(self.path)

    def test_threads_and_processes_preserve_mutations(self):
        self.manager.ensure_config_exists()
        processes = [
            multiprocessing.get_context("spawn").Process(
                target=change_config, args=(self.path, kind)
            )
            for kind in ("setting", "account")
        ]
        for proc in processes:
            proc.start()
        for proc in processes:
            proc.join(15)
            self.assertEqual(proc.exitcode, 0)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda n: ConfigManager(self.path).add_account(
                "Team " + str(n), "tenant", "app", "fixture"), range(8)))
        self.assertEqual(len(self.manager.get_accounts()), 9)
        self.assertEqual(self.manager.get_settings()["run_time"], "14:45")

    def test_duplicate_account_names_are_atomic_for_add_and_edit(self):
        from config_manager import AccountNameConflict
        def try_add(name):
            try:
                return ConfigManager(self.path).add_account(name, "tenant", "app", "fixture")
            except AccountNameConflict:
                return None
        with ThreadPoolExecutor(2) as pool:
            winners = [a for a in pool.map(try_add, ["Téam", " TE\u0301AM "]) if a]
        self.assertEqual(len(winners), 1)
        b = self.manager.add_account("another", "tenant2", "app2", "fixture")
        with self.assertRaises(AccountNameConflict):
            self.manager.update_account(b["id"], {"custom_name": "téam"})
        self.assertEqual(self.manager.get_account(b["id"])["custom_name"], "another")

    def test_failed_secret_generation_never_installs_empty_key(self):
        with patch.dict(os.environ, {}, clear=True), patch(
                "runtime_secrets.secrets.token_hex", side_effect=RuntimeError("entropy failure")):
            with self.assertRaises(RuntimeError):
                runtime_secrets.signing_key(self.path.parent)
        location = self.path.parent / ".zoom-capture-secrets" / "session.key"
        self.assertFalse(location.exists())
        with patch.dict(os.environ, {}, clear=True):
            value = runtime_secrets.signing_key(self.path.parent)
            self.assertEqual(location.read_text(), value)

    def test_secret_directory_is_synced_before_migrating_plaintext(self):
        old = dict(id="id", custom_name="A",account_id="id",client_id="id",client_secret="fixture")
        data = json.dumps({"accounts":[old]})
        self.path.write_text(data)
        with patch.dict(os.environ, {}, clear=True), patch(
                "runtime_secrets.sync_directory", side_effect=OSError("metadata commit failed")):
            with self.assertRaises(OSError):
                self.manager.ensure_config_exists()
        self.assertEqual(self.path.read_text(), data)

    def test_corrupt_file_preserved_and_invalid_settings_rejected(self):
        self.path.write_text("{")
        with self.assertRaisesRegex(ValueError, "backup"):
            self.manager.load()
        self.assertEqual(self.path.read_text(), "{")
        self.path.write_text("{}")
        for updates in (
            {"run_time": ""},
            {"timezone": "Invalid/Fixture"},
            {"history_days": False},
        ):
            with self.assertRaises(ValueError):
                self.manager.update_settings(updates)
        self.assertEqual(self.path.read_text(), "{}")

    def test_failed_write_preserves_predecessor(self):
        self.manager.ensure_config_exists()
        before = self.path.read_bytes()
        with patch("config_manager.os.replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.manager.update_settings({"run_time": "14:45"})
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(list(self.path.parent.glob("*.tmp")))

    def test_keys_are_stable_and_fail_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            account = self.manager.add_account("A", "tenant", "app", "fixture-secret")
            self.assertNotIn("fixture-secret", self.path.read_text())
            self.assertEqual(
                ConfigManager(self.path).get_account(account["id"])["client_secret"],
                "fixture-secret",
            )
            with patch.dict(os.environ, {"ZOOM_CAPTURE_ENCRYPTION_KEY": "invalid"}):
                with self.assertRaises(ValueError):
                    ConfigManager(self.path).get_accounts()

    def test_plaintext_upgrade_and_atomic_enrollment(self):
        old = {
            "id": "a",
            "custom_name": "Name",
            "account_id": "t",
            "client_id": "id",
            "client_secret": "legacy-value",
            "enabled": False,
        }
        self.path.write_text(json.dumps({"accounts": [old], "extension": 7}))
        self.manager.ensure_config_exists()
        self.assertNotIn("legacy-value", self.path.read_text())
        self.assertEqual(self.manager.get_account("a")["enabled"], False)
        self.assertEqual(self.manager.load()["extension"], 7)
        self.assertTrue(self.manager.initialize_auth("one"))
        self.assertFalse(self.manager.initialize_auth("two"))
        self.assertFalse(self.manager.upgrade_auth("stale", "three"))
        self.assertTrue(self.manager.upgrade_auth("one", "three"))
