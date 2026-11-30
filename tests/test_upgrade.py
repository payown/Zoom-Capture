"""Rehearse upgrade and baseline restore on an installation made entirely in a temp directory."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

from config_manager import ConfigManager
from stats_manager import StatsManager


def copy_database(source, target):
    with (
        closing(sqlite3.connect(source)) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst)


class UpgradeTests(unittest.TestCase):
    def test_restore_matches_preupgrade_configuration_database_and_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            archive = state / "archive"
            archive.mkdir()
            old_media = archive / "existing.m4a"
            old_media.write_bytes(os.urandom(256))
            media_hash = hashlib.sha256(old_media.read_bytes()).digest()
            config = state / "config.json"
            database = state / "zoom_capture.db"
            backup = state / "backup"
            backup.mkdir()
            key = Fernet.generate_key()
            cipher = Fernet(key)
            legacy = {
                "run_time": "04:30",
                "base_archive_path": str(archive),
                "log_path": str(state / "logs"),
                "accounts": [
                    {
                        "id": "a",
                        "account_id": "tenant",
                        "custom_name": "Archived account",
                        "client_id": "client",
                        "enabled": False,
                        "client_secret": "enc:" + cipher.encrypt(b"fixture").decode(),
                    }
                ],
                "downloaded_recordings": [
                    {
                        "account_id": "a",
                        "recording_id": "legacy",
                        "file_path": str(old_media),
                    }
                ],
                "custom_extension": {"retained": True},
            }
            config.write_text(json.dumps(legacy), encoding="utf-8")
            schema = (
                Path(__file__).parent / "fixtures" / "legacy_schema.sql"
            ).read_text()
            with closing(sqlite3.connect(database)) as db, db:
                db.executescript(schema)
                db.execute(
                    "INSERT INTO recordings(id,account_id,meeting_id) VALUES('one','a','occurrence')"
                )
            shutil.copyfile(config, backup / "config.json")
            copy_database(database, backup / "baseline.db")
            with patch.dict(os.environ, {"ZOOM_CAPTURE_ENCRYPTION_KEY": key.decode()}):
                cfg = ConfigManager(config)
                stats = StatsManager(database)
                for _ in range(2):
                    cfg.ensure_config_exists()
                    stats.init_db()
                    stats.migrate_from_config(cfg)
                self.assertEqual(cfg.get_accounts()[0]["client_secret"], "fixture")
                self.assertFalse(cfg.get_accounts()[0]["enabled"])
                self.assertEqual(cfg.load(), cfg.load() | legacy)
                self.assertEqual(stats.get_summary()["total_recordings"], 2)
                self.assertEqual(stats.get_summary()["total_downloaded"], 0)
                cfg.update_settings({"run_time": "05:30"})
            restored = state / "separate-restore"
            restored.mkdir()
            shutil.copyfile(backup / "config.json", restored / "config.json")
            copy_database(backup / "baseline.db", restored / "zoom_capture.db")
            self.assertEqual(json.loads((restored / "config.json").read_text()), legacy)
            with closing(sqlite3.connect(restored / "zoom_capture.db")) as db:
                self.assertEqual(
                    db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
                self.assertEqual(
                    db.execute("SELECT id,meeting_id FROM recordings").fetchall(),
                    [("one", "occurrence")],
                )
                self.assertEqual(
                    [r[1] for r in db.execute("PRAGMA table_info(recordings)") if r[5]],
                    ["id"],
                )
            self.assertEqual(
                hashlib.sha256(old_media.read_bytes()).digest(), media_hash
            )
