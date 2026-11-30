"""Characterize archive operations in a disposable, offline copy of the application.

Run as a standalone script. Add --coverage to measure the seven copied modules.
A passing observation documents current behavior, including defects.
"""
import configparser
import json
import logging
import os
import plistlib
import secrets
import shutil
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from requests import Session

REPO = Path(__file__).resolve().parents[3]
MODULES = ["app", "config_manager", "file_manager", "scheduler", "stats_manager",
           "stats_collector", "zoom_api"]


class Observations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = cfg.ConfigManager(self.root / "test.json")
        self.cfg.ensure_config_exists()
        self.db = stats.StatsManager(self.root / "state.db")
        self.db.init_db()
        self.addCleanup(self.db.close)

    def test_01_empty_defaults_and_round_trip(self):
        self.assertEqual(self.cfg.get_settings()["run_time"], "13:00")
        account = self.cfg.add_account("Example", "a", "b", "synthetic")
        self.assertNotIn("synthetic", self.cfg._config_path.read_text())
        self.cfg.update_account(account["id"], {"custom_name": "Renamed"})
        self.cfg.update_settings({"run_time": "16:25"})
        self.assertEqual(self.cfg.get_accounts()[0]["client_secret"], "synthetic")

    def test_02_failed_config_replace_keeps_prior_bytes(self):
        before = self.cfg._config_path.read_bytes()
        with patch.object(cfg.os, "replace", side_effect=PermissionError("fixture")):
            with self.assertRaises(PermissionError):
                self.cfg.update_settings({"run_time": "14:30"})
        self.assertEqual(before, self.cfg._config_path.read_bytes())
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_03_lost_update_two_separately_locked_writers(self):
        second = cfg.ConfigManager(self.cfg._config_path)
        barrier = threading.Barrier(2)
        for manager in (self.cfg, second):
            read = manager.load
            def overlapping_read(read=read):
                value = read()
                barrier.wait(timeout=5)
                return value
            manager.load = overlapping_read
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(self.cfg.add_account, "New", "a", "b", "synthetic")
            b = pool.submit(second.update_settings, {"run_time": "14:45"})
            a.result(timeout=8)
            b.result(timeout=8)
        final = cfg.ConfigManager(self.cfg._config_path).load()
        self.assertEqual(int(len(final["accounts"]) == 1) + int(final["run_time"] == "14:45"), 1)

    def test_04_malformed_json_and_schema(self):
        for raw, exc in [("", ValueError), ("{", ValueError), ("[]", TypeError)]:
            self.cfg._config_path.write_text(raw)
            with self.assertRaises(exc):
                self.cfg.load()
            self.assertEqual(self.cfg._config_path.read_text(), raw)
        self.cfg._config_path.write_text('{"accounts":null}')
        with self.assertRaises(TypeError):
            self.cfg.get_accounts()

    def test_05_two_manual_jobs_accepted_before_workers_start(self):
        service = sched.SchedulerService(self.cfg, self.db)
        with patch.object(sched.threading, "Thread") as worker:
            service.run_now(date(2024, 2, 29))
            service.run_now(date(2024, 2, 29))
            self.assertEqual(worker.return_value.start.call_count, 2)
            self.assertFalse(service.get_status()["is_running"])

    def test_06_scheduler_lifecycle_restart(self):
        service = sched.SchedulerService(self.cfg, self.db)
        triggered = threading.Event()
        failure_observed = threading.Event()
        class DetectSubmissionError(logging.Handler):
            def emit(self, record):
                if record.getMessage().startswith("Error submitting job"):
                    failure_observed.set()
        handler = DetectSubmissionError()
        log = logging.getLogger("apscheduler.scheduler")
        log.addHandler(handler)
        self.addCleanup(log.removeHandler, handler)
        service.start()
        self.addCleanup(service.stop)
        job = service._scheduler.get_job(sched.JOB_ID)
        self.assertEqual((job.misfire_grace_time, job.coalesce, job.max_instances), (1, True, 1))
        service._scheduler.add_job(triggered.set, "date", id="audit_probe", run_date=datetime.now(timezone.utc))
        self.assertTrue(triggered.wait(5))
        self.assertIsNone(service._scheduler.get_job("audit_probe"))
        service.stop()
        service.start()
        triggered.clear()
        service._scheduler.add_job(triggered.set, "date", id="audit_probe", run_date=datetime.now(timezone.utc))
        self.assertTrue(failure_observed.wait(5))
        self.assertIsNone(service._scheduler.get_job("audit_probe"))
        self.assertFalse(triggered.is_set())
        self.assertTrue(service.get_status()["scheduler_active"])
        self.assertIsNotNone(service.get_status()["next_run_time"])

    def test_07_dst_and_archive_date(self):
        for name in ["America/Los_Angeles", "America/New_York"]:
            tz = ZoneInfo(name)
            spring = sched.CronTrigger(hour=2, minute=30, timezone=tz)
            raw = spring.get_next_fire_time(None, datetime(2026, 3, 8, tzinfo=tz))
            real = raw.astimezone(timezone.utc).astimezone(tz)
            self.assertEqual((real.day, real.hour, real.minute), (8, 3, 30))
            fall = sched.CronTrigger(hour=1, minute=30, timezone=tz)
            first = fall.get_next_fire_time(None, datetime(2026, 11, 1, tzinfo=tz))
            second = fall.get_next_fire_time(first, first)
            self.assertEqual(first.date(), second.date())
            self.assertEqual(second.timestamp() - first.timestamp(), 3600)
            self.assertEqual(sched.SchedulerService._parse_recording_date("2026-01-01T01:00:00Z"), date(2026, 1, 1))
            self.assertEqual(datetime(2026, 1, 1, 1, tzinfo=timezone.utc).astimezone(tz).date(), date(2025, 12, 31))

    def test_08_month_windows_and_leap_year(self):
        class Fixed(date):
            @classmethod
            def today(cls):
                return cls(2024, 3, 1)
        with patch.object(sched, "date", Fixed):
            windows = sched.SchedulerService._build_all_recordings_date_ranges()
        self.assertEqual(len(windows), 120)
        self.assertEqual(windows[1], (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertTrue(all(new[0] - timedelta(days=1) == old[1] for new, old in zip(windows, windows[1:])))

    def test_09_migration_drops_unaccepted_legacy_entry(self):
        config = self.cfg.load()
        config["downloaded_recordings"] = [
            {"recording_id": "ok", "file_path": "fixture-A", "account_id": "a", "download_time": "old"},
            {"recording_id": "bad", "file_path": ["invalid"], "account_id": "a"}]
        self.cfg.save(config)
        self.assertEqual(self.db.migrate_from_config(self.cfg), 1)
        self.assertEqual(self.cfg.load()["downloaded_recordings"], [])
        self.assertTrue(self.db.is_recording_downloaded("ok"))
        self.assertFalse(self.db.is_recording_downloaded("bad"))

    def test_10_migration_conflict_and_metadata_never_enriched(self):
        self.db.record_meeting_data({"uuid": "meeting", "recording_files": [{"id": "existing"}]}, "a")
        seed = self.cfg.load()
        seed["downloaded_recordings"] = [
            {"recording_id": rec, "account_id": "a", "download_time": "old"} for rec in ("existing", "legacy")]
        self.cfg.save(seed)
        self.assertEqual(self.db.migrate_from_config(self.cfg), 2)
        self.assertFalse(self.db.is_recording_downloaded("existing"))
        self.db.record_meeting_data({"uuid": "meeting", "recording_files": [{"id": "legacy"}]}, "a")
        self.assertIsNone(self.db._get_conn().execute("SELECT meeting_id FROM recordings WHERE id='legacy'").fetchone()[0])

    def test_11_stats_granularity_and_repeated_attendance(self):
        for key in ("one", "two"):
            count = 2 if key == "one" else 1
            self.db.record_meeting_data({"uuid": key, "topic": "test", "duration": 30,
                "start_time": "2024-02-29T01:00:00Z", "recording_files": [
                    {"id": key + str(i), "file_type": "M4A"} for i in range(count)]}, "a")
        for _ in range(2):
            self.db.record_participants("one", [{"name": "Synthetic", "duration": 60}])
        self.assertEqual(self.db.get_summary()["total_duration_minutes"], 90)
        self.assertEqual(self.db.get_daily_stats("2024-02-29", "2024-02-29")[0]["duration_minutes"], 30)
        self.assertEqual(self.db.get_participant_summary("2024-02-29", "2024-02-29")[0]["total_seconds"], 240)
        self.db.record_download("one0", "dummy")
        meetings = self.db.get_meetings_by_date_range("2024-02-29", "2024-02-29")
        partial = next(row for row in meetings if row["meeting_id"] == "one")
        self.assertEqual(partial["downloaded"], 1)

    def test_12_log_path_change_and_failure_after_success(self):
        service = sched.SchedulerService(self.cfg, self.db)
        result = sched.DownloadResult()
        first, second = self.root / "first", self.root / "second"
        def close_handler():
            log = logging.getLogger("zoom_capture.run." + datetime.now().strftime("%Y%m%d"))
            for handler in list(log.handlers):
                handler.close()
                log.removeHandler(handler)
        close_handler()
        self.addCleanup(close_handler)
        for log_path in (first, second):
            self.cfg.update_settings({"log_path": str(log_path)})
            service._write_log_file(result, date(2024, 2, 29))
        self.assertEqual(len(list(first.glob("*.log"))), 1)
        self.assertEqual(list(second.glob("*.log")), [])
        occupied = self.root / "ordinary-file"
        occupied.touch()
        self.cfg.update_settings({"log_path": str(occupied), "base_archive_path": str(self.root)})
        with self.assertRaises(OSError):
            service._execute_download_job(date(2024, 2, 29))
        self.assertTrue(service.get_status()["last_run"]["success"])

    def test_13_browser_to_scheduler_workflow(self):
        with patch.object(web, "config_manager", self.cfg), patch.object(web, "stats_manager", self.db):
            service = sched.SchedulerService(self.cfg, self.db)
            with patch.object(web, "scheduler_service", service):
                client = web.app.test_client()
                self.assertEqual(client.get("/", follow_redirects=True).status_code, 200)
                with client.session_transaction() as s:
                    headers = {"X-CSRF-Token": s["csrf_token"]}
                self.assertEqual(client.post("/api/setup", json={"password": secrets.token_urlsafe(16)}, headers=headers).status_code, 200)
                update = {"run_time": "21:45", "base_archive_path": str(self.root / "archive"), "log_path": ""}
                self.assertEqual(client.put("/api/settings", json=update, headers=headers).status_code, 200)
                resp = client.post("/api/accounts", json={"custom_name": "Fixture", "account_id": "a", "client_id": "b", "client_secret": "example"}, headers=headers)
                self.assertEqual(resp.status_code, 201)
                key = resp.json["id"]
                self.assertFalse(client.patch(f"/api/accounts/{key}/toggle", headers=headers).json["enabled"])
                self.assertTrue(client.patch(f"/api/accounts/{key}/toggle", headers=headers).json["enabled"])
                with patch.object(web.ZoomClient, "test_connection", return_value={"type": 2}):
                    self.assertTrue(client.post(f"/api/accounts/{key}/test", headers=headers).json["success"])
                with patch.object(sched.ZoomClient, "authenticate", return_value="synthetic"), patch.object(sched.ZoomClient, "list_recordings", return_value=[]):
                    self.assertEqual(client.post("/api/scheduler/start", headers=headers).status_code, 200)
                    self.addCleanup(service.stop)
                    done = threading.Event()
                    service._scheduler.add_listener(lambda e: done.set() if getattr(e, "job_id", "") == sched.JOB_ID else None, 4096)
                    service._scheduler.modify_job(sched.JOB_ID, next_run_time=datetime.now(timezone.utc))
                    self.assertTrue(done.wait(5))
                    complete = threading.Event()
                    original = service._execute_download_job
                    def mark_done(*args):
                        try:
                            return original(*args)
                        finally:
                            complete.set()
                    with patch.object(service, "_execute_download_job", side_effect=mark_done):
                        self.assertEqual(client.post("/api/manual-run", json={"date": "2024-02-29"}, headers=headers).status_code, 202)
                        self.assertTrue(complete.wait(5))
                    self.assertTrue(client.get("/api/status").json["last_run"]["success"])
                    self.assertIsNone(self.cfg.get_account(key)["last_successful_run"])
                for route in ("/", "/accounts", "/logs", "/settings", "/stats", "/manual-run"):
                    self.assertEqual(client.get(route).status_code, 200, route)
                self.assertEqual(client.get("/api/stats/export?format=csv").status_code, 200)

    def test_14_invalid_settings_and_clock_change(self):
        service = sched.SchedulerService(self.cfg, self.db)
        self.cfg.update_settings({"run_time": ""})
        with self.assertRaises(ValueError):
            service.start()
        self.cfg.update_settings({"run_time": "21:00"})
        service.start()
        self.addCleanup(service.stop)
        service.reschedule("20:30")
        job = service._scheduler.get_job(sched.JOB_ID)
        self.assertIn("minute='30'", str(job.trigger))
        with patch.object(service._scheduler, "reschedule_job", side_effect=RuntimeError("fixture")):
            service.reschedule("12:15")
        self.assertEqual(job.trigger, service._scheduler.get_job(sched.JOB_ID).trigger)

    def test_15_service_definition_syntax(self):
        unit = configparser.ConfigParser(strict=False, interpolation=None)
        unit.read(REPO / "services/zoom-archival.service")
        self.assertEqual(unit["Service"]["Restart"], "always")
        with (REPO / "services/zoom-archival.plist").open("rb") as config:
            launch = plistlib.load(config)
        self.assertTrue(launch["KeepAlive"])
        self.assertNotIn("UserName", launch)

    def test_16_account_failure_marked_last_success(self):
        service = sched.SchedulerService(self.cfg, self.db)
        self.cfg.update_settings({"base_archive_path": str(self.root / "archive")})
        account = self.cfg.add_account("Example", "A", "B", "fixture")
        meeting = {"uuid": "m", "topic": "Example", "recording_files": [{"id": "f", "file_type": "M4A",
                   "file_size": 64, "download_url": "https://example.invalid/fixture"}]}
        with patch.object(sched.ZoomClient, "authenticate", return_value="fixture"), patch.object(
            sched.ZoomClient, "list_recordings", return_value=[meeting]
        ), patch.object(sched.ZoomClient, "get_meeting_participants", return_value=[]), patch.object(
            sched.ZoomClient, "download_recording", side_effect=OSError("fixture")
        ), patch.object(sched.time, "sleep"):
            service._execute_download_job(date(2024, 2, 29))
        self.assertFalse(service.get_status()["last_run"]["success"])
        self.assertEqual(service.get_status()["last_run"]["recordings_downloaded"], 0)
        self.assertIsNotNone(self.cfg.get_account(account["id"])["last_successful_run"])
        self.assertIsNone(sched.SchedulerService(self.cfg, self.db).get_status()["last_run"])

    def test_17_manual_and_scheduled_overlap_and_midrun_edit(self):
        service = sched.SchedulerService(self.cfg, self.db)
        self.cfg.update_settings({"base_archive_path": str(self.root / "archive")})
        account = self.cfg.add_account("Example", "A", "B", "fixture")
        entered, release, finished = (threading.Event() for _ in range(3))
        scopes = []
        def list_for_date(_client, start, end):
            scopes.append(start)
            if start == date(2024, 2, 28):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("fixture timed out")
            return []
        original = service._execute_download_job
        def manual(*args):
            try:
                return original(*args)
            finally:
                finished.set()
        with patch.object(sched.ZoomClient, "authenticate", return_value="fixture"), patch.object(
            sched.ZoomClient, "list_recordings", list_for_date
        ), patch.object(service, "_execute_download_job", side_effect=manual):
            try:
                service.run_now(date(2024, 2, 28))
                self.assertTrue(entered.wait(5))
                original(date(2024, 2, 29))  # the registered scheduled callable
                self.assertFalse(service.get_status()["is_running"])
                self.assertFalse(finished.is_set())
                self.cfg.toggle_account(account["id"])
            finally:
                release.set()
                self.assertTrue(finished.wait(5))
        self.assertEqual(scopes, [date(2024, 2, 28), date(2024, 2, 29)])

    def test_18_sqlite_transaction_visibility_and_date_boundary(self):
        conn = self.db._get_conn()
        conn.execute("INSERT INTO recordings(id, account_id, meeting_id, recording_start) VALUES(?,?,?,?)",
                     ("late", "fixture", "m", "2024-02-29T23:59:59Z"))
        # Model an overlapping public ingestion before its commit using its real connection.
        with ThreadPoolExecutor(1) as pool:
            self.assertEqual(pool.submit(self.db.get_summary).result()["total_meetings"], 1)
        conn.rollback()
        self.assertEqual(self.db.get_summary()["total_meetings"], 0)
        self.db.record_meeting_data({"uuid": "m", "start_time": "2024-02-29T23:59:59Z",
                                    "recording_files": [{"id": "late"}]}, "fixture")
        self.assertEqual(self.db.get_meetings_by_date_range("2024-02-29", "2024-02-29"), [])


def main():
    global cfg, sched, stats, web
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary)
        for module in MODULES:
            shutil.copyfile(REPO / (module + ".py"), copy / (module + ".py"))
        for tree in ("templates", "static"):
            shutil.copytree(REPO / tree, copy / tree)
        sys.path.insert(0, str(copy))
        env = {"PYTHON_DOTENV_DISABLED": "1", "FLASK_SECRET_KEY": secrets.token_hex(32),
               "ZOOM_CAPTURE_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        with patch.dict(os.environ, env), patch.object(Session, "send", side_effect=AssertionError("Unexpected network call")):
            measured = "--coverage" in sys.argv
            if measured:
                import coverage
                cov = coverage.Coverage(source=[str(copy)], branch=True, data_file=None, config_file=False)
                cov.start()
            import app as web
            import config_manager as cfg
            import scheduler as sched
            import stats_manager as stats
            logging.disable(logging.WARNING)
            result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Observations))
            web.stats_manager.close()
            if measured:
                cov.stop()
                cov.report(skip_empty=True)
            return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())

