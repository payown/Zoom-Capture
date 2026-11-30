"""Check the documented ownership boundary using two disposable local state DBs."""
import hashlib
import sqlite3
import sys
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_checks import DiscoveryChecks, OfflineClient, SchedulerService, StatsManager


class SharedRootCheck(unittest.TestCase):
    def test_two_state_directories_can_publish_two_copies_of_one_identity(self):
        fixture = DiscoveryChecks("test_missing_meeting_timestamp_blocks_checkpoint")
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        shared_root = Path(fixture.config.settings["base_archive_path"])
        second_db = shared_root.parent / "other.db"
        other_stats = StatsManager(second_db)
        other_stats.init_db()
        self.addCleanup(other_stats.close)
        other = SchedulerService(fixture.config, other_stats)
        self.addCleanup(other.shutdown)
        both_entered = threading.Barrier(2)
        class ConcurrentClient(OfflineClient):
            def download_recording(self, url, dest_path, expected_size=None):
                both_entered.wait(8)
                return super().download_recording(url, dest_path, expected_size)
        meeting_page = {"meetings": [fixture.meeting("same", fixture.file("same-file"))]}
        with patch("scheduler.ZoomClient", side_effect=lambda *_: ConcurrentClient(
                    lambda *_: meeting_page, fixture.audio)):
            jobs = [(s, s.run_now(target_date=fixture.now.date())) for s in (fixture.service, other)]
            for service, jid in jobs:
                service.wait_for_jobs()
                result = service.get_status(jid)["selected_run"]
                self.assertEqual((result["state"], result["recordings_downloaded"]), ("success", 1))
        files = list(shared_root.rglob("*.m4a"))
        self.assertEqual(len(files), 2)
        self.assertEqual({hashlib.sha256(p.read_bytes()).digest() for p in files},
                         {hashlib.sha256(fixture.audio).digest()})
        for db in (fixture.service.ledger.path, second_db):
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM archive_verified").fetchone()[0], 1)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SharedRootCheck)
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
