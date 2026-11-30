from contextlib import closing
import csv
import io
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from config_manager import ConfigManager
from stats_manager import StatsManager


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "stats.db"
        self.stats = StatsManager(self.path)
        self.stats.init_db()
        self.addCleanup(self.stats.close)

    def meeting(self, account="one", mid="m", files=("a", "b")):
        self.stats.record_meeting_data(
            {
                "uuid": mid,
                "topic": "=fixture",
                "duration": 30,
                "start_time": "2024-02-29T23:59:59.999Z",
                "recording_files": [
                    {"id": value, "file_type": "M4A", "file_size": 10}
                    for value in files
                ],
            },
            account,
        )

    def test_legacy_rows_enriched_and_invalid_source_retained(self):
        cfg = ConfigManager(self.root / "config.json")
        seed = cfg.load()
        seed["downloaded_recordings"] = [
            {
                "recording_id": "a",
                "account_id": "one",
                "file_path": "old",
                "download_time": "old",
            },
            {"recording_id": "bad", "file_path": []},
        ]
        cfg.save(seed)
        self.assertEqual(self.stats.migrate_from_config(cfg), 1)
        self.assertEqual(self.stats.migrate_from_config(cfg), 0)
        self.assertEqual(
            seed["downloaded_recordings"], cfg.load()["downloaded_recordings"]
        )
        self.meeting()
        result = self.stats.get_meetings_by_date_range("2024-02-29", "2024-02-29")
        self.assertEqual(result[0]["file_count"], 2)
        self.assertFalse(result[0]["downloaded"])

    def test_account_scoped_identity_meeting_duration_and_csv(self):
        self.meeting()
        self.meeting("two", "m")
        self.meeting("two", "second", ("c",))
        self.assertEqual(self.stats.get_summary()["total_duration_minutes"], 90)
        self.assertEqual(
            self.stats.get_daily_stats("2024-02-29", "2024-02-29", "two")[0][
                "duration_minutes"
            ],
            60,
        )
        rows = list(
            csv.reader(
                io.StringIO(
                    self.stats.export_meetings_csv("2024-02-29", "2024-02-29", "one")
                )
            )
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "'=fixture")
        monthly = self.stats.get_monthly_rollup("2024-02-29", "2024-02-29", "one")
        self.assertEqual(monthly[0]["recordings"], 2)

    def test_participant_snapshot_idempotent_filtered_and_expired(self):
        self.meeting()
        self.meeting("two")
        for _ in range(2):
            self.stats.record_participants(
                "m", [{"name": "One", "duration": 60}], account_id="one"
            )
        self.stats.record_participants(
            "m", [{"name": "Two", "duration": 30}], account_id="two"
        )
        summary = self.stats.get_participant_summary("2024-02-29", "2024-02-29", "one")
        self.assertEqual(
            [(r["participant_name"], r["total_seconds"]) for r in summary],
            [("One", 60)],
        )
        self.stats.purge_participants(1)
        self.assertEqual(
            self.stats.get_participant_summary("2024-01-01", "2024-12-31"), []
        )

    def test_verified_counts_follow_ledger_and_configured_root(self):
        self.meeting()
        self.stats.record_download("a", "unverified legacy path", account_id="one")
        self.assertEqual(self.stats.get_summary()["total_downloaded"], 0)
        root = self.root / "archive"
        root.mkdir()
        from archive_store import ArchiveStore
        import os

        ArchiveStore(self.path)
        with self.stats.connection() as db:
            db.execute(
                """INSERT INTO archive_objects(root,object_key,account_id,host_id,
                meeting_id,file_id,recorded_date,topic,status) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    os.path.normcase(str(root)),
                    "key",
                    "one",
                    "host",
                    "m",
                    "a",
                    "2024-02-29",
                    "meeting",
                    "verified",
                ),
            )
        self.stats.sync_archive_status(root)
        self.assertEqual(self.stats.get_summary()["total_downloaded"], 1)
        self.assertFalse(
            self.stats.get_meetings_by_date_range("2024-02-29", "2024-02-29")[0][
                "downloaded"
            ]
        )
        other = StatsManager(self.path, archive_root=lambda: self.root / "other")
        self.assertEqual(other.get_summary()["total_downloaded"], 0)
        with self.stats.connection() as db:
            db.execute("UPDATE archive_objects SET status='retry'")
        self.assertEqual(self.stats.get_summary()["total_downloaded"], 0)

    def test_readers_do_not_see_uncommitted_writes(self):
        self.meeting()
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("DELETE FROM recordings")
            self.assertEqual(self.stats.get_summary()["total_recordings"], 2)
            writer.rollback()

    def test_repeatable_old_database_migration(self):
        schema = (Path(__file__).parent / "fixtures" / "legacy_schema.sql").read_text()
        path = self.root / "old.db"
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.executescript(schema)
            conn.execute(
                "INSERT INTO recordings(id,account_id,meeting_id) VALUES('a','one','m')"
            )
            conn.execute(
                "INSERT INTO meeting_participants(meeting_id,participant_name) VALUES('m','old')"
            )
        upgraded = StatsManager(path)
        upgraded.init_db()
        upgraded.init_db()
        self.assertEqual(upgraded.get_summary()["total_recordings"], 1)
        self.assertEqual(
            upgraded.get_participants_by_meeting("m", "one")[0]["participant_name"],
            "old",
        )
