"""Round-two coverage and dispatch acceptance with temporary state and synthetic media."""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scheduler import SchedulerService
from stats_manager import StatsManager
from worker_runtime import WorkerRuntime
from zoom_api import ZoomAPIError, ZoomAuthError, ZoomClient, ZoomRateLimitError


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
        self.service.ledger.clock(enabled=1)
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
                    topic="Example", recording_count=len(files), recording_files=list(files))

    def job(self, **options):
        jid = self.service.run_now(**options)
        self.service.wait_for_jobs()
        return self.service.get_status(jid)["selected_run"]

    def rows(self, sql):
        with self.service.ledger.connection() as db:
            return [tuple(r) for r in db.execute(sql)]

    def test_separate_participant_audio_is_archived(self):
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
        self.assertEqual((job["state"], job["recordings_discovered"]), ("success", 2))
        self.assertEqual(requests, ["users/alpha/recordings", "meetings/occurrence/recordings"])
        self.assertEqual(self.rows("SELECT file FROM provider_files ORDER BY file"), [("individual",), ("mix",)])

    def test_uncertain_track_list_keeps_valid_mix_and_interval_gap(self):
        original = self.meeting("uncertain", self.file("mix"))
        original["participant_audio_files"] = None
        self.pages = lambda path, _: original if path.startswith("meetings/") else {"meetings": [original]}
        job = self.job(target_date=self.now.date())
        self.assertFalse(job["success"])
        self.assertEqual(job["recordings_downloaded"], 1)
        self.assertFalse(job["accounts"][0]["hosts"][0]["intervals"][0]["complete"])

    def test_all_continuations_are_drained_before_slow_media(self):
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
                self.assertEqual(job["state"], "success")
                self.assertTrue(job["accounts"][0]["hosts"][0]["intervals"][0]["complete"])
        self.assertEqual(empty_visits, [0, 0])
        self.assertEqual(self.rows("SELECT file FROM provider_files ORDER BY file"), [("early",), ("late",)])

    def test_departed_host_is_actionable_and_no_longer_triggers_empty_retries(self):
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
        departed = self.job()
        self.assertFalse(departed["success"])
        self.assertEqual(self.config.succeeded, [])
        self.assertIn("waiting", [e.get("file") for e in departed["errors"]])
        self.assertTrue(self.service.get_status()["coverage_gaps"])
        for _ in range(2):
            self.service._dispatch_retries(self.now)
            self.service.wait_for_jobs()
            self.assertEqual(self.service.get_status()["last_run"]["job_id"], departed["job_id"])
            self.now += timedelta(minutes=16)
        self.assertEqual(self.rows("SELECT host,file,status FROM provider_files"),
                         [("alpha", "waiting", "departed")])

    def test_failed_oldest_sweep_day_retries_after_horizon(self):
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
        self.now += timedelta(days=8)
        self.assertTrue(self.service.get_status()["coverage_gaps"])
        self.assertEqual(self.job()["recordings_downloaded"], 1)
        self.assertEqual(failed, [True])
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [("old",)])
        self.assertFalse(self.service.get_status()["coverage_gaps"])

    def test_first_roster_failure_and_long_downtime_cover_intervening_dates(self):
        self.config.accounts[0]["host_mode"] = "all_active"
        self.pages = Mock(side_effect=ZoomAPIError("Temporary roster failure."))
        self.assertFalse(self.job()["success"])
        missing_day = self.now.date() + timedelta(days=2)
        self.now += timedelta(days=21)
        def restored(path, params):
            if path == "users":
                return {"users": [{"id": "alpha"}]}
            meetings = ([self.meeting("during-outage", self.file("audio"), day=missing_day)]
                        if params["from"] <= str(missing_day) <= params["to"] else [])
            return {"meetings": meetings}
        self.pages = restored
        result = self.job()
        self.assertEqual(result["recordings_downloaded"], 1)
        self.assertTrue(result["success"])

    def test_target_gap_is_reported_after_more_than_a_hundred_older_gaps(self):
        self.config.accounts[0]["host_mode"] = "all_active"
        roster = ["alpha"]
        def pages(path, _):
            if path == "users":
                return {"users": [{"id": host} for host in roster]}
            meetings = [self.meeting("kept", self.file("in-progress", "processing"))] if "alpha" in path else []
            return {"meetings": meetings}
        self.pages = pages
        self.job(target_date=self.now.date())
        with self.service.ledger.connection() as db:
            db.executemany("INSERT INTO discovery_gaps VALUES('local',?,'2020-02-01','2020-02-01','departed','Old gap',0)",
                           [(f"old-{i}",) for i in range(102)])
        roster[:] = ["beta"]
        job = self.job(target_date=self.now.date())
        self.assertFalse(job["success"])
        self.assertEqual(job["accounts"][0]["coverage_gap_count"], 1)
        self.assertIn("in-progress", [e.get("file") for e in job["errors"]])
        self.assertEqual(self.service.get_status()["coverage_gap_count"], 103)

    def test_late_sibling_and_duplicate_detail_id(self):
        original = self.meeting("kept", self.file("first"))
        self.pages = lambda *_: {"meetings": [original]}
        self.assertEqual(self.job()["recordings_downloaded"], 1)
        self.now += timedelta(days=1)
        original.update(recording_count=2)
        repeated = {**original, "recording_files": [self.file("first"), self.file("first")]}
        self.pages = lambda path, _: repeated if path.startswith("meetings/") else {"meetings": [original]}
        self.assertFalse(self.job()["success"])
        self.assertEqual(len(self.rows("SELECT * FROM provider_files")), 1)
        completed = {**original, "recording_files": [self.file("first"), self.file("later")]}
        self.pages = lambda path, _: completed if path.startswith("meetings/") else {"meetings": [original]}
        job = self.job()
        self.assertTrue(job["success"])
        self.assertEqual((job["recordings_downloaded"], job["recordings_skipped"]), (1, 1))

    def test_contradictory_sizes_revoke_receipts_in_both_roots(self):
        old_root = Path(self.config.settings["base_archive_path"])
        original = self.meeting("kept", self.file("first"))
        self.pages = lambda *_: {"meetings": [original]}
        self.assertTrue(self.job(target_date=self.now.date())["success"])
        new_root = old_root.with_name("restored")
        shutil.copytree(old_root, new_root)
        self.config.settings["base_archive_path"] = str(new_root)
        self.assertEqual(self.job(target_date=self.now.date())["recordings_skipped"], 1)
        original["recording_count"] = 2
        contradictory = {**original, "recording_files": [
            {**self.file("first"), "file_size": len(self.audio) + 1}, self.file("second")]}
        self.pages = lambda path, _: contradictory if path.startswith("meetings/") else {"meetings": [original]}
        result = self.job(target_date=self.now.date())
        self.assertFalse(result["success"])
        self.assertEqual((result["recordings_downloaded"], result["recordings_skipped"]), (1, 0))
        self.assertEqual(self.rows("SELECT status,expected_size FROM archive_objects WHERE file_id='first'"),
                         [("unverified", None), ("unverified", None)])
        self.assertEqual(self.rows("SELECT status FROM provider_files WHERE file='first'"), [("integrity_review",)])
        files = list(old_root.rglob("*.m4a")) + list(new_root.rglob("*.m4a"))
        self.assertEqual(len(files), 3)
        self.assertEqual({hashlib.sha256(p.read_bytes()).digest() for p in files},
                         {hashlib.sha256(self.audio).digest()})

    def test_second_selector_reports_a_conflicting_size_in_the_same_run(self):
        self.config.accounts[0]["host_ids"] = ["alpha", "alpha@example.invalid"]
        def pages(path, _):
            track = self.file("first")
            if "example" in path:
                track["file_size"] += 1
            return {"meetings": [self.meeting("kept", track)]}
        self.pages = pages
        result = self.job(target_date=self.now.date())
        self.assertFalse(result["success"])
        self.assertEqual(result["recordings_discovered"], 1)
        self.assertEqual(result["recordings_downloaded"], 0)
        self.assertEqual(self.rows("SELECT status FROM archive_objects"), [("unverified",)])

    def test_changed_source_at_new_root_can_be_restored_offline_to_the_old_root(self):
        old_root = Path(self.config.settings["base_archive_path"])
        original = self.audio
        self.pages = lambda *_: {"meetings": [self.meeting("kept", self.file("first"))]}
        self.assertEqual(self.job(target_date=self.now.date())["recordings_downloaded"], 1)
        [old_path] = old_root.rglob("*.m4a")
        new_root = old_root.with_name("restored")
        shutil.copytree(old_root, new_root)
        self.config.settings["base_archive_path"] = str(new_root)
        replacement = old_root.parent / "replacement.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=600:duration=0.35", "-c:a", "aac", str(replacement)], check=True)
        self.audio = replacement.read_bytes()
        self.assertNotEqual(len(self.audio), len(original))
        self.assertEqual(self.job(target_date=self.now.date())["recordings_downloaded"], 1)
        self.assertEqual(old_path.read_bytes(), original)
        self.assertEqual(self.service.archive.summary(old_root)["total_files"], 0)
        restored = next(p for p in new_root.rglob("*.m4a") if p.read_bytes() == self.audio)
        restored_path = old_root / restored.relative_to(new_root)
        shutil.copyfile(restored, restored_path)
        self.config.settings["base_archive_path"] = str(old_root)
        with patch.object(OfflineClient, "authenticate", side_effect=ZoomAuthError("Source unavailable.")):
            self.assertFalse(self.job()["success"])
        self.assertEqual(self.service.archive.summary(old_root)["total_files"], 1)
        self.assertEqual(old_path.read_bytes(), original)
        self.assertEqual(restored_path.read_bytes(), self.audio)

    def test_interrupted_listing_survives_restart_and_changed_listing_without_locator(self):
        original = self.meeting("retained", self.file("early"))
        original["recording_files"][0]["download_url"] += "?temporary=private"
        def pages(path, params):
            if "next_page_token" in params:
                raise ZoomRateLimitError(901)
            return {"meetings": [original], "next_page_token": "next"}
        self.pages = pages
        result = self.job(target_date=self.now.date())
        self.assertFalse(result["success"])
        [(queued,)] = self.rows("SELECT metadata FROM listed_meetings")
        self.assertNotIn("fixture.invalid", queued)
        self.assertNotIn("temporary", queued)
        self.assertEqual(json.loads(queued)["recording_files"][0]["id"], "early")
        self.service.shutdown()
        self.service = SchedulerService(self.config, self.stats)
        self.addCleanup(self.service.shutdown)
        self.now += timedelta(minutes=16)
        self.pages = lambda path, _: original if path.startswith("meetings/") else {"meetings": []}
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        retried = self.service.get_status()["last_run"]
        self.assertTrue(retried["success"])
        self.assertEqual(retried["recordings_downloaded"], 1)
        self.assertEqual(self.rows("SELECT * FROM listed_meetings"), [])

    def test_incomplete_detail_is_retried_even_if_occurrence_leaves_listing(self):
        video = {**self.file("video"), "file_type": "MP4"}
        original = self.meeting("formerly-listed", video)
        original["recording_count"] = 2
        def pages(path, _):
            if path.startswith("meetings/"):
                raise ZoomAPIError("One-time detail-read outage.")
            return {"meetings": [original]}
        self.pages = pages
        self.assertFalse(self.job(target_date=self.now.date())["success"])
        self.now += timedelta(minutes=16)
        corrected = {**original, "participant_audio_files": [self.file("individual")]}
        self.pages = lambda path, _: corrected if path.startswith("meetings/") else {"meetings": []}
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        retried = self.service.get_status()["last_run"]
        self.assertEqual(retried["recordings_downloaded"], 1)
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [("individual",)])
        self.assertTrue(retried["success"])

    def test_expired_only_known_detail_becomes_an_actionable_coverage_gap(self):
        original = self.meeting("expired", {**self.file("video"), "file_type": "MP4"})
        original["recording_count"] = 2
        def pages(path, _):
            if path.startswith("meetings/"):
                error = ZoomAPIError("Recording occurrence unavailable.")
                error.status_code = 410
                raise error
            return {"meetings": [original]}
        self.pages = pages
        job = self.job(target_date=self.now.date())
        self.assertFalse(job["success"])
        [gap] = self.service.get_status()["coverage_gaps"]
        self.assertEqual(gap["status"], "unavailable")
        self.assertIn("expired", gap["reason"])
        self.now += timedelta(minutes=16)
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        self.assertEqual(job["job_id"], self.service.get_status()["last_run"]["job_id"])

    def test_repeated_complete_detail_omissions_become_actionable(self):
        original = self.meeting("kept", self.file("pending", "processing"))
        self.pages = lambda *_: {"meetings": [original]}
        self.job(target_date=self.now.date())
        self.pages = lambda path, _: self.meeting("kept") if path.startswith("meetings/") else {"meetings": []}
        for expected in (1, 2, 3):
            self.now += timedelta(minutes=16)
            self.service._dispatch_retries(self.now)
            self.service.wait_for_jobs()
            self.assertEqual(self.rows("SELECT missing_checks FROM provider_files"), [(expected,)])
        self.assertEqual(self.rows("SELECT status FROM provider_files"), [("action",)])
        self.assertIn("pending", [g["file"] for g in self.service.get_status()["coverage_gaps"]])

    def test_wrong_occurrence_cannot_supply_a_refreshed_locator_or_due_file(self):
        original = self.meeting("expected", self.file("same-id"))
        other = self.meeting("other", self.file("same-id"))
        def pages(path, _):
            return other if path.startswith("meetings/") else {"meetings": [original]}
        self.pages = pages
        expired = ZoomAPIError("This locator has expired.")
        expired.status_code = 404
        with patch.object(OfflineClient, "download_recording", side_effect=expired) as media:
            self.assertFalse(self.job(target_date=self.now.date())["success"])
            self.assertEqual(media.call_count, 1)
            self.now += timedelta(minutes=16)
            self.service._dispatch_retries(self.now)
            self.service.wait_for_jobs()
            self.assertFalse(self.service.get_status()["last_run"]["success"])
            self.assertEqual(media.call_count, 1)
        self.assertEqual(self.rows("SELECT meeting,file,missing_checks FROM provider_files"),
                         [("expected", "same-id", 0)])
        self.assertEqual(self.rows("SELECT file_id FROM archive_objects WHERE status='verified'"), [])

    def test_restart_recovers_staged_audio_before_failed_authentication(self):
        class SimulatedPowerLoss(BaseException):
            pass
        def interrupt(phase):
            if phase == "before_validation_commit":
                raise SimulatedPowerLoss()
        root = Path(self.config.settings["base_archive_path"])
        with patch.object(self.service.archive, "_boundary", side_effect=interrupt):
            with self.assertRaises(SimulatedPowerLoss):
                self.service.archive.capture("local", "alpha", "kept", "audio", root,
                                             "Fixture", self.now.date(), "Example", len(self.audio),
                                             lambda path: path.write_bytes(self.audio))
        self.service.shutdown()
        self.service = SchedulerService(self.config, self.stats)
        self.addCleanup(self.service.shutdown)
        self.pages = Mock(side_effect=AssertionError("A remote call was attempted"))
        with patch.object(OfflineClient, "authenticate", side_effect=ZoomAuthError("Source unavailable.")):
            self.assertFalse(self.job()["success"])
        self.pages.assert_not_called()
        self.assertEqual(self.service.archive.summary(root)["total_files"], 1)
        [path] = root.rglob("*.m4a")
        self.assertEqual(path.read_bytes(), self.audio)

    def test_discovery_cooldown_resumes_after_expiry_without_file_ids(self):
        self.pages = Mock(side_effect=ZoomRateLimitError(3600))
        job = self.job()
        self.assertEqual(job["state"], "awaiting_retry")
        self.now += timedelta(hours=2)
        self.pages = Mock(return_value={"meetings": [self.meeting("retained", self.file("ready"))]})
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        retried = self.service.get_status()["last_run"]
        self.assertNotEqual(retried["job_id"], job["job_id"])
        self.assertEqual((retried["kind"], retried["recordings_downloaded"]), ("retry", 1))

    def test_page_count_requires_continuation_for_recordings_and_attendance(self):
        client = OfflineClient(lambda path, p: {"page_count": 2, "page_number": 1,
                                                  "participants": [{"name": "example"}],
                                                  "meetings": []}, self.audio)
        self.addCleanup(client.close)
        with self.assertRaises(ZoomAPIError):
            client.get_meeting_participants("one/two")
        with self.assertRaises(ZoomAPIError):
            list(client.iter_recordings("alpha", self.now.date(), self.now.date()))
        self.pages = client.pages
        self.assertFalse(self.job()["success"])
        self.assertNotEqual(self.rows("SELECT through_day FROM discovery_hosts"), [(str(self.now.date()),)])

    def test_an_earlier_page_count_remains_binding_on_terminal_page(self):
        def pages(path, params):
            if "next_page_token" in params:
                return {"meetings": [self.meeting("second")]}
            return {"page_count": 3, "meetings": [self.meeting("first")], "next_page_token": "two"}
        client = OfflineClient(pages, self.audio)
        self.addCleanup(client.close)
        with self.assertRaises(ZoomAPIError):
            list(client.iter_recordings("alpha", self.now.date(), self.now.date()))

    def test_worker_start_failure_retries_scheduled_day(self):
        self.pages = Mock(return_value={"meetings": []})
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("thread unavailable")):
            with self.assertRaises(RuntimeError):
                self.service._tick()
        self.assertEqual(self.service.get_status()["last_run"]["state"], "failed")
        self.assertIsNone(self.service.ledger.clock()["last_day"])
        self.now += timedelta(minutes=2)
        self.service._tick()
        self.service.wait_for_jobs()
        self.assertEqual(self.rows("SELECT state FROM worker_runs ORDER BY rowid"), [("failed",), ("no_recordings",)])
        self.assertEqual(self.service.ledger.clock()["last_day"], str(self.now.date()))

    def test_abrupt_clock_owner_exit_requeues_the_executing_occurrence(self):
        day = self.now.date().isoformat()
        child = subprocess.run([sys.executable, "-I", "-B", __file__, "crash-clock",
                                str(self.service.ledger.path), day], timeout=20)
        self.assertEqual(child.returncode, 52)
        self.assertEqual(self.rows("SELECT state FROM worker_runs"), [("running",)])
        self.assertEqual(self.service.ledger.clock()["last_day"], day)
        self.assertIsNone(self.service.ledger.pending_day())
        self.pages = lambda *_: {"meetings": []}
        self.service.start_service()
        self.service.wait_for_jobs()
        self.assertEqual(self.rows("SELECT state FROM worker_runs ORDER BY rowid"),
                         [("awaiting_retry",), ("no_recordings",)])
        self.assertIsNone(self.service.ledger.pending_day())

    def test_busy_schedule_at_day_boundary_is_dispatched(self):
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
        self.service.wait_for_jobs()
        self.assertEqual(self.rows("SELECT state FROM worker_runs"), [("no_recordings",)])
        self.assertEqual(self.service.ledger.clock()["last_day"], "2025-06-10")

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

    def test_cross_midnight_persists_both_source_instants(self):
        segment = self.file("audio")
        segment["recording_start"] = "2025-06-11T00:10:00Z"
        m = self.meeting("overnight", segment)
        m["start_time"] = "2025-06-10T23:50:00Z"
        self.pages = lambda *_: {"meetings": [m]}
        self.assertEqual(self.job(target_date=self.now.date())["recordings_downloaded"], 1)
        self.assertEqual(self.rows("SELECT meeting_day,segment_day FROM provider_files"),
                         [("2025-06-10", "2025-06-11")])
        self.assertEqual(self.rows("SELECT recorded_date FROM archive_objects"), [("2025-06-11",)])
        self.assertEqual(self.rows("SELECT meeting_start,segment_start FROM provider_files"),
                         [("2025-06-10T23:50:00+00:00", "2025-06-11T00:10:00+00:00")])
        self.assertEqual(self.stats.get_meetings_by_date_range("2025-06-11", "2025-06-11"), [])
        del segment["recording_start"]
        self.assertEqual(self.job(target_date=self.now.date())["recordings_skipped"], 1)
        self.assertEqual(self.rows("SELECT segment_day,segment_start FROM provider_files"),
                         [("2025-06-11", "2025-06-11T00:10:00+00:00")])

    def test_missing_meeting_timestamp_blocks_checkpoint(self):
        missing = self.meeting("undated", self.file("audio"))
        del missing["start_time"]
        self.pages = lambda *_: {"meetings": [missing]}
        job = self.job()
        self.assertFalse(job["success"])
        self.assertTrue(all(not interval["complete"]
                            for interval in job["accounts"][0]["hosts"][0]["intervals"]))
        self.assertEqual(self.rows("SELECT file FROM provider_files"), [])

    def test_fifth_accounts_audio_precedes_four_stalled_attendance_calls(self):
        self.config.settings["collect_participants"] = True
        self.config.accounts = [
            {**self.config.accounts[0], "id": f"local{i}", "account_id": f"tenant{i}"}
            for i in range(5)
        ]
        verified_at_attendance = {}
        readers_lock = threading.Lock()
        four_readers = threading.Event()
        timed_out = []

        def client_for(tenant, *_):
            def pages(path, params):
                if path.startswith("past_meetings/"):
                    if tenant != "tenant4":
                        verified = {row[0] for row in self.rows(
                            "SELECT account_id FROM archive_objects WHERE status='verified'")}
                        # The fourth reader releases its peers. No timeout starts while the
                        # five real transfers, decoder runs and SQLite commits are in progress.
                        with readers_lock:
                            verified_at_attendance.setdefault(tenant, verified)
                            if len(verified_at_attendance) == 4:
                                four_readers.set()
                        if not four_readers.wait(60):
                            with readers_lock:
                                timed_out.append(tenant)
                            four_readers.set()
                    return {"participants": []}
                return {"meetings": [{**self.meeting("occurrence", self.file("audio")), "account_id": tenant}]}
            return OfflineClient(pages, self.audio)

        with patch("scheduler.ZoomClient", side_effect=client_for):
            jid = self.service.run_now(target_date=self.now.date())
            try:
                self.service.wait_for_jobs()
            finally:
                four_readers.set()
        self.assertFalse(timed_out, "Four attendance readers never occupied the worker slots together.")
        all_accounts = {f"local{i}" for i in range(5)}
        self.assertEqual(verified_at_attendance, {f"tenant{i}": all_accounts for i in range(4)})
        self.assertEqual(self.service.get_status(jid)["selected_run"]["recordings_downloaded"], 5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["crash-clock"]:
        database, due = sys.argv[2:]
        config = Mock()
        config.worker_snapshot.return_value = ({}, [])
        runtime = WorkerRuntime(config, database)
        runtime.ledger.pending_day(due)
        runtime._process = lambda *_: os._exit(52)
        runtime._submit("scheduled", None, None, False, due)
        runtime.wait_for_jobs()
    else:
        unittest.main(verbosity=2)
