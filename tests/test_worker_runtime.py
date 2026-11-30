"""Synthetic checks for unattended ownership, scheduler lifecycle and run history."""

import multiprocessing
import os
import tempfile
import threading
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from worker_runtime import RunLedger, WorkerRuntime, deadline, empty_result


def claim_in_child(db, queue, release):
    ledger = RunLedger(db)
    with ledger.acquire("run"):
        queue.put(True)
        release.wait(8)


class Settings:
    def __init__(self, root):
        self.data = {"base_archive_path": str(root), "run_time": "23:59", "timezone": "UTC"}

    def get_settings(self):
        return self.data.copy()

    def get_accounts(self):
        return []

    def worker_snapshot(self):
        return self.get_settings(), self.get_accounts()


class SyntheticWorker(WorkerRuntime):
    def __init__(self, root):
        super().__init__(Settings(root), root / "fixture.db")
        self.entered = threading.Event()
        self.release = threading.Event()
        self.dispatches = []

    def _process(self, job, accounts, settings, target_date, history):
        self.dispatches.append(job["job_id"])
        self.entered.set()
        self.release.wait(5)
        self.release.clear()
        job.update(state="no_recordings", success=True)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.worker = SyntheticWorker(self.root)
        self.addCleanup(self.worker.shutdown)
        self.addCleanup(self.worker.release.set)

    def test_atomic_claim_and_restart_visible_terminal_state(self):
        job_id = self.worker.run_now()
        self.assertTrue(self.worker.entered.wait(2))
        other = SyntheticWorker(self.root)
        with self.assertRaises(RuntimeError):
            other.run_now()
        self.assertTrue(other.get_status()["is_running"])
        self.worker.release.set()
        self.worker.wait_for_jobs()
        self.assertEqual(other.get_status(job_id)["selected_run"]["state"], "no_recordings")
        self.assertIsNone(other.get_status("unrelated")["selected_run"])

    def test_process_ownership_and_abandoned_run(self):
        ctx = multiprocessing.get_context("spawn")
        queue, release = ctx.Queue(), ctx.Event()
        p = ctx.Process(target=claim_in_child, args=(self.root / "fixture.db", queue, release))
        p.start()
        try:
            self.assertTrue(queue.get(timeout=8))
            with self.assertRaises(RuntimeError):
                self.worker.run_now()
        finally:
            release.set()
            p.join(8)
            queue.close()
        self.assertEqual(p.exitcode, 0)
        abandoned = empty_result("scheduled", [])
        self.worker.ledger.save(abandoned)
        self.assertEqual(self.worker.get_status()["last_run"]["state"], "awaiting_retry")

    def test_scheduler_restart_and_single_dispatch_each_day(self):
        now = datetime(2025, 1, 3, 23, 59, tzinfo=timezone.utc)
        with patch("worker_runtime.now_utc", return_value=now):
            for _ in range(2):
                self.worker.start()
                self.assertTrue(self.worker.get_status()["scheduler_active"])
                self.assertTrue(self.worker.entered.wait(2))
                self.worker.release.set()
                self.worker.wait_for_jobs()
                self.worker.stop()
                self.assertFalse(self.worker.get_status()["scheduler_active"])
            self.assertEqual(len(self.worker.dispatches), 1)
        tomorrow = datetime(2025, 1, 4, 23, 59, tzinfo=timezone.utc)
        with patch("worker_runtime.now_utc", return_value=tomorrow):
            self.worker.entered.clear()
            self.worker.start()
            self.assertTrue(self.worker.entered.wait(2))
            self.assertEqual(len(self.worker.dispatches), 2)

    def test_gap_fold_leap_and_year_boundary(self):
        for zone_name in ("America/Los_Angeles", "America/New_York"):
            zone = ZoneInfo(zone_name)
            spring = deadline(date(2024, 3, 10), "02:30", zone)
            self.assertEqual((spring.hour, spring.minute), (3, 0))
            fall = deadline(date(2024, 11, 3), "01:30", zone)
            self.assertEqual(fall.fold, 0)
            for day in (date(2024, 2, 29), date(2025, 1, 1)):
                self.assertEqual(deadline(day, "13:15", zone).date(), day)

    def test_logging_reconfiguration_and_failure(self):
        for dirname in ("first", "next"):
            folder = self.root / dirname
            self.worker._config.data["log_path"] = str(folder)
            self.worker.release.set()
            ident = self.worker.run_now()
            self.worker.wait_for_jobs()
            self.assertIn(ident, next(folder.glob("*.log")).read_text())
        bad = self.root / "unwritable"
        bad.touch()
        self.worker._config.data["log_path"] = str(bad)
        self.worker.release.set()
        ident = self.worker.run_now()
        self.worker.wait_for_jobs()
        self.assertEqual(self.worker.get_status(ident)["selected_run"]["state"], "partial")

    def test_unexpected_daily_or_rotated_log_attachment_is_preserved(self):
        now = datetime(2025, 1, 1, 23, 59, tzinfo=timezone.utc)
        job = empty_result("manual", [])
        job.update(end_time=now.isoformat(), state="success")
        folder = self.root / "logs"
        folder.mkdir()
        original_lstat = Path.lstat
        with patch("worker_runtime.now_utc", return_value=now):
            for name in ("zoom_archival_20250101.log", "zoom_archival_20250101.log.1"):
                with self.subTest(name=name):
                    attached = folder / name
                    attached.write_bytes(b"keep these bytes")

                    def two_names(path):
                        info = original_lstat(path)
                        if path != attached:
                            return info
                        fields = list(info)
                        fields[3] = 2  # st_nlink, even on hosts that prevent link creation.
                        return os.stat_result(fields)

                    with patch.object(Path, "lstat", two_names):
                        with self.assertRaises(OSError):
                            self.worker._write_log(job, folder)
                    self.assertEqual(attached.read_bytes(), b"keep these bytes")

    def test_busy_clock_dispatches_once_after_manual_completion(self):
        self.worker.ledger.clock(enabled=1)
        self.worker.run_now()
        self.assertTrue(self.worker.entered.wait(2))
        due = datetime(2025, 1, 1, 23, 59, tzinfo=timezone.utc)
        with patch("worker_runtime.now_utc", return_value=due):
            self.worker._tick()
            self.assertIsNone(self.worker.ledger.clock()["last_day"])
            self.worker.release.set()
            self.worker.wait_for_jobs()
            self.worker.entered.clear()
            self.worker._tick()
            self.assertTrue(self.worker.entered.wait(2))
            self.worker._tick()
            self.assertEqual(len(self.worker.dispatches), 2)

    def test_dispatch_failure_exposes_unhealthy_clock(self):
        due = datetime(2025, 1, 1, 23, 59, tzinfo=timezone.utc)
        with (
            patch("worker_runtime.now_utc", return_value=due),
            patch.object(self.worker, "_submit", side_effect=RuntimeError()),
        ):
            self.worker.start()
            status = self.worker.get_status()
            self.assertFalse(status["scheduler_active"])
            self.assertIn("failed", status["scheduler_error"])
