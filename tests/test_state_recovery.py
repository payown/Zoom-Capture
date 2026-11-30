"""Acceptance checks for offline restore preflight, state pairing and safe first boot."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path

from app import create_app
from config_manager import ConfigError, ConfigManager
from service import main
from stats_manager import StatsManager


class StateRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config = self.root / "config.json"
        self.db = self.root / "zoom_capture.db"

    def test_missing_config_and_mismatched_database_fail_before_reinitialization(self):
        create_app(self.config, self.db, testing=True)
        config_bytes = self.config.read_bytes()
        self.config.rename(self.root / "original")
        with self.assertRaises(ConfigError):
            main(["--state-dir", str(self.root), "check-config"])
        self.assertFalse(self.config.exists())
        self.config.write_bytes(config_bytes)
        other = self.root / "other"
        other.mkdir(mode=0o700)
        create_app(other / "config.json", other / "zoom_capture.db", testing=True)
        with self.assertRaises(ConfigError):
            create_app(self.config, other / "zoom_capture.db", testing=True)
        self.assertEqual(self.config.read_bytes(), config_bytes)
        self.db.rename(self.root / "saved.db")
        with self.assertRaises(ConfigError):
            create_app(self.config, self.db, testing=True)
        self.assertFalse(self.db.exists())

    def test_initial_clock_and_explicit_paused_restart(self):
        app = create_app(self.config, self.db, testing=True)
        scheduler = app.extensions["scheduler_service"]
        self.assertEqual(scheduler.ledger.clock()["enabled"], 0)
        scheduler.ledger.clock(enabled=1)
        from unittest.mock import patch

        with patch("service.serve_dashboard") as serve:
            main(["--state-dir", str(self.root), "serve-paused"])
            self.assertEqual(
                serve.call_args.args[0]
                .extensions["scheduler_service"]
                .ledger.clock()["enabled"],
                0,
            )

    def test_interruptions_between_database_binding_and_config_write(self):
        ConfigManager(self.config).ensure_config_exists()
        script = """
import os, sys
from pathlib import Path
from config_manager import ConfigManager
manager = ConfigManager(Path(sys.argv[1]))
original = manager._write
def interrupt(config):
    if sys.argv[2] == "after":
        original(config)
    os._exit(29)
manager._write = interrupt
manager.verify_database(bind=True)
"""
        for phase in ("before", "after"):
            folder = self.root / phase
            folder.mkdir(mode=0o700)
            path = folder / "config.json"
            path.write_bytes(self.config.read_bytes())
            code = subprocess.run(
                [sys.executable, "-B", "-c", script, str(path), phase], check=False
            ).returncode
            self.assertEqual(code, 29)
            for _ in range(2):
                manager = ConfigManager(path)
                manager.verify_database(bind=True)
                with closing(sqlite3.connect(folder / "zoom_capture.db")) as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT identity,pending_config_sha256 FROM installation_binding"
                        ).fetchone(),
                        (manager.load()["installation_id"], None),
                    )

    def test_process_exit_before_legacy_table_drop_restores_original_transaction(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript(
                (Path(__file__).parent / "fixtures" / "legacy_schema.sql").read_text()
            )
            db.execute(
                "INSERT INTO recordings(id,account_id,meeting_id) VALUES('valid','a','first')"
            )
        script = """
import os, sqlite3, sys
from unittest.mock import patch
from stats_manager import StatsManager
connect = sqlite3.connect
def monitored(*args, **kwargs):
    db = connect(*args, **kwargs)
    def interrupt(sql):
        if sql.startswith("DROP TABLE recordings_before_account_key"):
            os._exit(31)
    db.set_trace_callback(interrupt)
    return db
with patch("sqlite3.connect", monitored):
    StatsManager(sys.argv[1]).init_db()
"""
        code = subprocess.run(
            [sys.executable, "-B", "-c", script, str(self.db)], check=False
        ).returncode
        self.assertEqual(code, 31)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                [c[1] for c in db.execute("PRAGMA table_info(recordings)") if c[5]],
                ["id"],
            )
        for _ in range(2):
            StatsManager(self.db).init_db()
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT account_id,id,meeting_id FROM recordings"
                ).fetchall(),
                [("a", "valid", "first")],
            )

    def test_sealed_backup_rejects_a_mixed_snapshot_even_with_same_identity(self):
        create_app(self.config, self.db, testing=True)
        with redirect_stdout(StringIO()):
            main(["--state-dir", str(self.root), "seal-backup"])
            main(["--state-dir", str(self.root), "verify-backup"])
        ConfigManager(self.config).update_settings({"run_time": "02:45"})
        with self.assertRaises((ValueError, SystemExit)):
            main(["--state-dir", str(self.root), "verify-backup"])

    def test_invalid_old_rows_and_conflicting_hints_have_repeatable_dispositions(self):
        schema = (Path(__file__).parent / "fixtures" / "legacy_schema.sql").read_text()
        data = {
            "downloaded_recordings": [
                {"account_id": "a", "recording_id": "same", "file_path": "old"},
                {"account_id": "a", "recording_id": "same", "file_path": "different"},
                {"account_id": "a", "recording_id": "good"},
                {},
            ]
        }
        self.config.write_text(json.dumps(data))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript(schema)
            db.execute(
                "INSERT INTO recordings(account_id,meeting_id) VALUES('a','ambiguous')"
            )
        for _ in range(2):
            stats = StatsManager(self.db)
            stats.init_db()
            stats.migrate_from_config(ConfigManager(self.config))
            with stats.connection() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT meeting_id FROM legacy_recording_exceptions"
                    ).fetchone()[0],
                    "ambiguous",
                )
                tally = dict(
                    db.execute(
                        "SELECT disposition,count(*) FROM legacy_import_report GROUP BY disposition"
                    )
                )
                self.assertEqual(tally, {"accepted": 1, "conflict": 2, "invalid": 1})
                self.assertEqual(
                    db.execute("SELECT id FROM recordings").fetchall()[0][0], "good"
                )
        self.assertEqual(json.loads(self.config.read_text()), data)
