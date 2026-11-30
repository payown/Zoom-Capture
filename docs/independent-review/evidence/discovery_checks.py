"""Offline characterization of discovery and scheduling at 0067367.

Passing assertions record the observed behavior, including open defects.
"""
import copy
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scheduler import SchedulerService
from stats_manager import StatsManager
from worker_runtime import WorkerRuntime
from zoom_api import ZoomAPIError, ZoomClient, ZoomRateLimitError


class Configuration:
    def __init__(self, root):
        archive = root / "archive"
        archive.mkdir()
        self.settings = dict(base_archive_path=str(archive), run_time="13:00", timezone="UTC",
                             reconciliation_days=2, history_days=6, collect_participants=False)
        self.accounts = [dict(id="local", custom_name="Fixture", account_id="tenant",
                              client_id="example", client_secret="example", enabled=True,
                              host_mode="selected", host_ids=["alpha"])]
        self.succeeded = []

    def worker_snapshot(self):
        return copy.deepcopy(self.settings), copy.deepcopy(self.accounts)

    def get_settings(self):
        return dict(self.settings)

    def update_account_last_run(self, account):
        self.succeeded.append(account)


class OfflineClient(ZoomClient):
    def __init__(self, pages, audio):
        super().__init__("tenant", "example", "example")
        self._session.close()
        self.pages = pages
        self.audio = audio

    def authenticate(self):
        return "offline"

    def _request_with_retry(self, method, url, **kwargs):
        body = self.pages(url.split("/v2/")[1], kwargs.get("params", {}))
        return Mock(**{"json.return_value": body})

    def download_recording(self, download_url, dest_path, expected_size=None):
        Path(dest_path).write_bytes(self.audio)
        return dest_path


class DiscoveryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "sample.m4a"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "sine=duration=0.2", "-c:a", "aac", str(target)], check=True)
            cls.audio = target.read_bytes()

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(folder).resolve()
        self.config = Configuration(root)
        self.stats = StatsManager(root / "review.db")
        self.stats.init_db()
        self.service = SchedulerService(self.config, self.stats)
        self.addCleanup(self.service.shutdown)
        self.now = datetime(2025, 6, 10, 13, 1, tzinfo=timezone.utc)
        self.enterContext(patch("scheduler.now_utc", side_effect=lambda: self.now))
        self.enterContext(patch("worker_runtime.now_utc", side_effect=lambda: self.now))
        self.enterContext(patch("scheduler.ZoomClient",
                                side_effect=lambda *a: OfflineClient(self.pages, self.audio)))

    def file(self, fid, status="completed"):
        return dict(id=fid, status=status, file_type="M4A", file_size=len(self.audio),
                    download_url="https://fixture.invalid/audio")

    def meeting(self, mid, *files, day=None):
        return dict(uuid=mid, host_id="alpha", account_id="tenant",
                    start_time=str(day or self.now.date()) + "T10:00:00Z",
                    topic="Example", recording_files=list(files))

    def job(self, **options):
        jid = self.service.run_now(**options)
        self.service.wait_for_jobs()
        return self.service.get_status(jid)["selected_run"]

    def rows(self, sql):
        with self.service.ledger.connection() as db:
            return [tuple(r) for r in db.execute(sql)]

    def test_participant_audio_omitted_even_when_detail_has_it(self):
        # Zoom's list count covers both arrays. Detail supplies the separate audio file.
        mixed = self.meeting("occurrence", self.file("mix"))
        mixed["recording_count"] = 2
        separate = {**mixed, "participant_audio_files": [self.file("individual")]}
        requests = []
        def pages(path, params):
            requests.append(path)
            return separate if path.startswith("meetings/") else {"meetings": [mixed]}
        self.pages = pages
        job = self.job(target_date=self.now.date())
        self.assertEqual((job["state"], job["recordings_discovered"]), ("success", 1))
        self.assertEqual(requests, ["users/alpha/recordings"])
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [("mix",)])

    def test_later_page_starves_when_page_work_exceeds_continuation_lifetime(self):
        elapsed = [0]
        issued = [0]
        empty_visits = []
        def pages(path, params):
            if "next_page_token" in params:
                age = elapsed[0] - issued[0]
                empty_visits.append(age)
                if age >= 900:
                    raise ZoomAPIError("Synthetic provider continuation expired.")
                return {"meetings": [self.meeting("second", self.file("late"))]}
            issued[0] = elapsed[0]
            return {"meetings": [self.meeting("first", self.file("early"))],
                    "next_page_token": "page-two"}
        self.pages = pages
        capture = self.service.archive.capture
        def timed_capture(*args):
            result = capture(*args)
            elapsed[0] += 901  # aggregate transfer/readback cost on a busy first page
            return result
        with patch.object(self.service.archive, "capture", side_effect=timed_capture):
            for _ in range(2):
                job = self.job(target_date=self.now.date())
                self.assertEqual(job["state"], "partial")
                self.assertFalse(job["accounts"][0]["hosts"][0]["intervals"][0]["complete"])
        self.assertEqual(empty_visits, [901, 901])
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [("early",)])
        self.assertEqual(self.job(target_date=self.now.date())["recordings_downloaded"], 1)

    def test_removed_active_host_creates_successful_empty_retries_for_pending_file(self):
        self.config.accounts[0]["host_mode"] = "all_active"
        roster = ["alpha"]
        def pages(path, params):
            if path == "users":
                return {"users": [{"id": h} for h in roster]}
            if path == "users/alpha/recordings":
                return {"meetings": [self.meeting("occurrence", self.file("waiting", "processing"))]}
            return {"meetings": []}
        self.pages = pages
        self.assertEqual(self.job(target_date=self.now.date())["awaiting_availability"], 1)
        roster[:] = ["beta"]
        self.now += timedelta(minutes=16)
        self.assertEqual(self.job()["state"], "no_recordings")
        self.assertEqual(self.config.succeeded, ["local"])
        for _ in range(2):
            self.service._dispatch_retries(self.now)
            self.service.wait_for_jobs()
            latest = self.service.get_status()["last_run"]
            self.assertEqual((latest["kind"], latest["state"], latest["awaiting_availability"]),
                             ("retry", "no_recordings", 0))
            self.now += timedelta(minutes=16)
        self.assertEqual(self.rows("SELECT host,file,status FROM provider_files"),
                         [("alpha", "waiting", "waiting")])

    def test_failed_oldest_sweep_day_falls_out_even_with_continued_provider_retention(self):
        first_observation = self.now.date()
        day = first_observation - timedelta(days=self.config.settings["history_days"] - 1)
        failed = []
        def pages(path, params):
            if params["from"] <= str(day) <= params["to"]:
                if self.now.date() == first_observation:
                    failed.append(True)
                    raise ZoomAPIError("One-time historical listing failure.")
                return {"meetings": [self.meeting("retained", self.file("old"), day=day)]}
            return {"meetings": []}
        self.pages = pages
        self.assertEqual(self.job()["state"], "partial")
        for _ in range(8):
            self.now += timedelta(days=1)
            self.assertEqual(self.job()["state"], "no_recordings")
        self.assertEqual(failed, [True])
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [])
        self.assertEqual(self.job(target_date=day)["recordings_downloaded"], 1)

    def test_cooldown_without_file_has_no_automatic_retry_at_expiry(self):
        self.pages = Mock(side_effect=ZoomRateLimitError(3600))
        job = self.job()
        self.assertEqual(job["state"], "awaiting_retry")
        self.now += timedelta(hours=2)
        self.pages = Mock(return_value={"meetings": [self.meeting("retained", self.file("ready"))]})
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        self.assertEqual(self.service.get_status()["last_run"]["job_id"], job["job_id"])
        self.pages.assert_not_called()
        self.assertEqual(self.job()["recordings_downloaded"], 1)

    def test_page_count_incomplete_without_total_or_continuation_is_treated_as_complete(self):
        client = OfflineClient(lambda path, p: {"page_count": 2, "page_number": 1,
                                                  "participants": [{"name": "example"}],
                                                  "meetings": []}, self.audio)
        self.addCleanup(client.close)
        self.assertEqual(client.get_meeting_participants("one/two"), [{"name": "example"}])
        self.assertEqual(list(client.iter_recordings("alpha", self.now.date(), self.now.date())), [])
        self.pages = client.pages
        self.assertEqual(self.job()["state"], "no_recordings")
        self.assertEqual(self.rows("SELECT through_day FROM discovery_hosts"), [(str(self.now.date()),)])

    def test_worker_start_failure_consumes_scheduled_day(self):
        self.pages = Mock(return_value={"meetings": []})
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("thread unavailable")):
            with self.assertRaises(RuntimeError):
                self.service._tick()
        self.assertEqual(self.service.get_status()["last_run"]["state"], "failed")
        self.assertEqual(self.service.ledger.clock()["last_day"], str(self.now.date()))
        self.service._tick()
        self.assertEqual(self.rows("SELECT state FROM worker_runs"), [("failed",)])
        self.assertIsNone(self.service.ledger.clock()["fault"])
        self.pages.assert_not_called()

    def test_busy_schedule_at_day_boundary_loses_pending_dispatch(self):
        self.pages = Mock(return_value={"meetings": []})
        self.config.settings["run_time"] = "23:59"
        self.now = self.now.replace(hour=23, minute=59)
        lock = self.service.ledger.acquire("run")
        try:
            self.service._tick()
        finally:
            lock.release()
        self.now += timedelta(minutes=2)
        self.service._tick()
        self.assertEqual(self.rows("SELECT state FROM worker_runs"), [])
        self.assertIsNone(self.service.ledger.clock()["last_day"])
        self.pages.assert_not_called()

    def test_two_contenders_and_schedule_cannot_release_current_owner(self):
        inside, release = threading.Event(), threading.Event()
        def pages(*_):
            inside.set()
            if not release.wait(5):
                raise RuntimeError("Timed out waiting for the test owner.")
            return {"meetings": []}
        self.pages = pages
        other = WorkerRuntime(self.config, self.service.ledger.path)
        jid = self.service.run_now(target_date=self.now.date())
        try:
            self.assertTrue(inside.wait(3))
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    other.run_now()
                other._tick()
                self.assertEqual(other.get_status(jid)["selected_run"]["state"], "running")
                self.assertTrue(other.get_status()["is_running"])
        finally:
            release.set()
            self.service.wait_for_jobs()
        self.assertEqual(self.rows("SELECT state FROM worker_runs"), [("no_recordings",)])

    def test_cross_midnight_preserves_segment_day_but_loses_segment_instant(self):
        segment = self.file("audio")
        segment["recording_start"] = "2025-06-11T00:10:00Z"
        m = self.meeting("overnight", segment)
        m["start_time"] = "2025-06-10T23:50:00Z"
        self.pages = lambda *_: {"meetings": [m]}
        self.assertEqual(self.job(target_date=self.now.date())["recordings_downloaded"], 1)
        self.assertEqual(self.rows("SELECT meeting_day,segment_day FROM provider_files"),
                         [("2025-06-10", "2025-06-11")])
        self.assertEqual(self.rows("SELECT recorded_date FROM archive_objects"), [("2025-06-11",)])
        self.assertEqual(self.rows("SELECT recording_start FROM recordings"), [(m["start_time"],)])
        self.assertEqual(self.stats.get_meetings_by_date_range("2025-06-11", "2025-06-11"), [])

    def test_missing_meeting_timestamp_blocks_checkpoint(self):
        missing = self.meeting("undated", self.file("audio"))
        del missing["start_time"]
        self.pages = lambda *_: {"meetings": [missing]}
        job = self.job()
        self.assertFalse(job["success"])
        self.assertTrue(all(not interval["complete"]
                            for interval in job["accounts"][0]["hosts"][0]["intervals"]))
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [])

    def test_four_optional_attendance_calls_delay_fifth_accounts_audio(self):
        self.config.settings["collect_participants"] = True
        self.config.accounts = [
            {**self.config.accounts[0], "id": f"local{i}", "account_id": f"tenant{i}"}
            for i in range(5)
        ]
        ready = threading.Barrier(5)
        release, fifth = threading.Event(), threading.Event()
        def client_for(tenant, *_):
            def pages(path, params):
                if path.startswith("past_meetings/"):
                    if tenant != "tenant4":
                        ready.wait(10)
                        if not release.wait(10):
                            raise RuntimeError("Test did not release attendance readers.")
                    return {"participants": []}
                if tenant == "tenant4":
                    fifth.set()
                return {"meetings": [self.meeting("occurrence", self.file("audio"))]}
            return OfflineClient(pages, self.audio)
        with patch("scheduler.ZoomClient", side_effect=client_for):
            jid = self.service.run_now(target_date=self.now.date())
            try:
                ready.wait(10)
                self.assertFalse(fifth.is_set())
                self.assertEqual(len(self.rows("SELECT * FROM archive_objects WHERE status='verified'")), 4)
            finally:
                release.set()
                self.service.wait_for_jobs()
            self.assertTrue(fifth.is_set())
            self.assertEqual(self.service.get_status(jid)["selected_run"]["recordings_downloaded"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
