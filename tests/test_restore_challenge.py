"""Independent checks for pre-identity restores, offline admissions and on-disk journaling."""
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bs4 import BeautifulSoup

from app import create_app
from config_manager import ConfigError, ConfigManager
from runtime_check import configure_journal, journal_mode
from runtime_secrets import bootstrap_token
from service import main
from state_backup import MANIFEST
from worker_runtime import RunLedger


class RestoreChallenge(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root / "config.json"
        self.database = self.root / "zoom_capture.db"

    def test_unbound_populated_configuration_needs_the_legacy_database(self):
        cfg = ConfigManager(self.path)
        cfg.add_account("Fixture","tenant","client","disposable")
        self.assertNotIn("installation_id",cfg.load())
        before = self.path.read_bytes()
        with self.assertRaises(ConfigError):
            main(["--state-dir",str(self.root),"check-config"])
        with self.assertRaises(ConfigError):
            create_app(self.path,self.database,testing=True)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertFalse(self.database.exists())

    def test_empty_legacy_database_cannot_be_sealed_as_a_valid_backup(self):
        ConfigManager(self.path).add_account("Fixture","tenant","client","disposable")
        self.database.touch()
        with self.assertRaises(ConfigError):
            main(["--state-dir",str(self.root),"seal-backup"])
        with self.assertRaises(ConfigError):
            main(["--state-dir",str(self.root),"verify-backup"])
        self.assertFalse((self.root / MANIFEST).exists())
        self.assertEqual(self.database.read_bytes(),b"")

    def test_affected_journal_switch_keeps_committed_rows(self):
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=wal").fetchone()[0],"wal")
            with db:
                db.execute("CREATE TABLE fixture (item TEXT)")
                db.execute("INSERT INTO fixture VALUES ('preserve')")
            configure_journal(db)
        with closing(sqlite3.connect(self.database)) as reopened:
            self.assertEqual(reopened.execute("PRAGMA journal_mode").fetchone()[0],journal_mode(sqlite3.sqlite_version_info))
            self.assertEqual(reopened.execute("SELECT item FROM fixture").fetchone(),("preserve",))

    def test_offline_restart_refuses_authenticated_provider_actions_and_retains_maintenance(self):
        original = create_app(self.path,self.database,testing=True)
        cfg = original.extensions["config_manager"]
        account = cfg.add_account("Fixture","tenant","client","disposable",host_mode="selected",host_ids=["host"])
        cfg.update_settings({"run_time":"01:00","timezone":"UTC"})
        original.extensions["scheduler_service"].ledger.clock(enabled=1)
        with patch("service.serve_dashboard") as serve:
            main(["--state-dir",str(self.root),"serve-paused"])
        offline = serve.call_args.args[0]
        client = offline.test_client()

        def token(page):
            doc = BeautifulSoup(client.get(page).data,"html.parser")
            return {"X-CSRF-Token":doc.select_one('meta[name="csrf-token"]')["content"]}

        enrolled = client.post("/api/setup",json={"setup_code":bootstrap_token(self.root),
            "password":"Disposable fixture passphrase"},headers=token("/setup"))
        self.assertEqual(enrolled.status_code,200)
        headers = token("/accounts")
        service = offline.extensions["scheduler_service"]
        for url, selector in (("/", "#startClock"), ("/manual-run", "#startBtn"), ("/accounts", '[data-action="test"]')):
            doc = BeautifulSoup(client.get(url).data, "html.parser")
            self.assertIsNotNone(doc.select_one(selector + "[disabled]"))
            self.assertIn("Offline inspection", doc.select_one("#offlineInspection").get_text())
        with patch("requests.sessions.Session.send",side_effect=AssertionError("provider access")) as network:
            for url,body in (("/api/accounts/"+account["id"]+"/test",{}),
                             ("/api/manual-run",{"account_ids":[account["id"]]}),("/api/scheduler/start",{})):
                response = client.post(url,json=body,headers=headers)
                self.assertEqual(response.status_code,409,url)
                self.assertIn("offline",response.json["error"].lower())
            instant = datetime(2026,1,1,13,tzinfo=timezone.utc)
            with patch("worker_runtime.now_utc",return_value=instant):
                service._tick()
            self.assertEqual(service.ledger.clock()["enabled"],0)
            self.assertIsNone(service.ledger.get_run())
            self.assertIsNotNone(service.get_status()["attendance_maintenance"]["last_success"])
            # Reproduce another process changing the shared desired state while
            # this host's previously started inspection clock still owns the lock.
            RunLedger(self.database).clock(enabled=1)
            with patch("worker_runtime.now_utc",return_value=instant), patch.object(service,"_submit") as submit:
                service._tick()
                submit.assert_not_called()
            self.assertFalse(service.get_status()["scheduler_active"])
            self.assertIn("Offline inspection", service.ledger.clock()["fault"])
            with self.assertRaisesRegex(RuntimeError,"offline inspection"):
                service.run_now()
            network.assert_not_called()
