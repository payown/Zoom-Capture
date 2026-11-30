"""Effective attendance policy at maintenance and commit, using disposable state."""
import threading
import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import create_app
from stats_collector import StatsCollector


class AttendancePolicyTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.app = create_app(root / "config.json", root / "stats.db", secret_key="synthetic-test-key", testing=True)
        self.config = self.app.extensions["config_manager"]
        self.stats = self.app.extensions["stats_manager"]
        self.worker = self.app.extensions["scheduler_service"]
        self.config.update_settings({"collect_participants":True, "participant_retention_days":30})
        self.start = datetime.now(timezone.utc) - timedelta(days=8)
        self.stats.record_meeting_data({"uuid":"occur","start_time":self.start.isoformat(),
            "recording_files":[{"id":"audio","file_type":"M4A"}]}, "account")

    def snapshot_counts(self):
        with self.stats.connection() as db:
            return tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                         for table in ("meeting_participants","attendance_snapshots"))

    def test_next_utc_day_purges_without_archive_or_dispatch_while_paused(self):
        self.stats.record_participants("occur",[{"name":"fixture"}],account_id="account")
        self.assertEqual(self.snapshot_counts(), (1,1))
        self.worker.stop()
        self.worker._tick()
        self.config.update_settings({"participant_retention_days":2})
        with patch("worker_runtime.now_utc", return_value=datetime.now(timezone.utc) + timedelta(days=1)), \
             patch.object(self.worker,"_submit", side_effect=AssertionError("paused dispatch")), \
             patch.object(self.worker.archive,"scan",side_effect=AssertionError("archive accessed")):
            self.worker._tick()
        self.assertEqual(self.snapshot_counts(), (0,0))

    def test_unavailable_archive_does_not_prevent_maintenance(self):
        self.stats.record_participants("occur",[{"name":"fixture"}],account_id="account")
        self.config.add_account("Fixture","tenant","client","disposable",host_mode="selected",host_ids=["host"])
        self.config.update_settings({
            "participant_retention_days":2,
            "base_archive_path":str(self.config.config_path.parent / "missing-volume"),
            "timezone":"UTC", "run_time":"23:59"
        })
        with patch("requests.sessions.Session.send",side_effect=AssertionError("provider access")):
            job = self.worker.run_now()
            self.worker.wait_for_jobs()
            self.assertEqual(self.worker.get_status(job)["selected_run"]["state"],"failed")
            self.assertEqual(self.snapshot_counts(),(1,1))
            with patch("worker_runtime.now_utc",return_value=datetime.now(timezone.utc).replace(hour=0,minute=0)):
                self.worker._tick()
        self.assertEqual(self.snapshot_counts(),(0,0))

    def test_maintenance_failure_is_visible_and_retried_while_paused(self):
        self.worker.stop()
        instant = datetime.now(timezone.utc)
        with patch("worker_runtime.now_utc", return_value=instant), \
             patch.object(self.stats,"purge_participants",side_effect=OSError("fixture")) as check:
            self.worker._tick()
            self.worker._tick()
            check.assert_called_once()
            self.assertIn("expiration failed",self.worker.get_status()["attendance_maintenance"]["fault"])
        with patch("worker_runtime.now_utc",return_value=instant + timedelta(seconds=61)):
            self.worker._tick()
        result = self.worker.get_status()["attendance_maintenance"]
        self.assertIsNone(result["fault"])
        self.assertIsNotNone(result["last_success"])
        self.assertIsNone(self.worker.get_status()["selected_run"])

    def test_disabled_collection_never_requests_provider(self):
        self.config.update_settings({"collect_participants":False})
        remote = Mock()
        collector = StatsCollector(remote,self.stats,account_id="account")
        self.assertEqual(collector.collect_meeting_participants("occur"),0)
        remote.get_meeting_participants.assert_not_called()
        self.assertEqual(self.snapshot_counts(),(0,0))

    def test_inflight_fetch_obeys_policy_when_results_arrive(self):
        for change in ({"collect_participants":False},{"participant_retention_days":2}):
            with self.subTest(change=change):
                self.config.update_settings({"collect_participants":True, "participant_retention_days":30})
                entered, release = threading.Event(), threading.Event()

                class Remote:
                    def get_meeting_participants(inner, unused):
                        entered.set()
                        if not release.wait(4):
                            raise TimeoutError("fixture not released")
                        return [{"name":"fixture"}]

                result = []
                collector = StatsCollector(Remote(),self.stats,account_id="account")
                worker = threading.Thread(target=lambda: result.append(collector.collect_meeting_participants("occur")))
                worker.start()
                try:
                    self.assertTrue(entered.wait(4))
                    subprocess.run(
                        [sys.executable, "-B", "-c",
                         "import json,sys; from config_manager import ConfigManager; "
                         "ConfigManager(sys.argv[1]).update_settings(json.loads(sys.argv[2]))",
                         str(self.config.config_path), json.dumps(change)],
                        cwd=Path(__file__).resolve().parents[1], check=True, timeout=10,
                    )
                    self.stats.purge_participants(self.config.get_settings()["participant_retention_days"])
                finally:
                    release.set()
                    worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result,[0])
                self.assertEqual(self.snapshot_counts(),(0,0))
