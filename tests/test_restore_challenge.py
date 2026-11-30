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
