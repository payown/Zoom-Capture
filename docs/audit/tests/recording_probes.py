"""Offline characterization of the working tree. Passing assertions describe observed behavior."""

import errno
import importlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests


MODULES = ("scheduler", "zoom_api", "file_manager", "stats_manager", "stats_collector", "config_manager")
measure_coverage = False


def setUpModule():
    global sandbox, scheduler, api, files, stats, audio_bytes, cleanup
    cleanup = ExitStack()
    unittest.addModuleCleanup(cleanup.close)
    sandbox = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
    original_dir = Path.cwd()
    cleanup.callback(os.chdir, original_dir)
    root = Path(__file__).resolve().parents[3]
    for name in MODULES:
        shutil.copyfile(root / (name + ".py"), sandbox / (name + ".py"))
    os.chdir(sandbox)
    sys.path.insert(0, str(sandbox))
    cleanup.callback(sys.path.remove, str(sandbox))
    for target in ("socket.socket.connect", "requests.adapters.HTTPAdapter.send"):
        cleanup.enter_context(patch(target, side_effect=AssertionError("Real network disabled")))
    if measure_coverage:
        import coverage
        tracker = coverage.Coverage(data_file=None, config_file=False, source=[str(sandbox)])
        tracker.start()
        def report_coverage():
            tracker.stop()
            counted = executed = 0
            for name in MODULES:
                _, statements, _, missed, _ = tracker.analysis2(str(sandbox / (name + ".py")))
                hits = len(statements) - len(missed)
                counted += len(statements)
                executed += hits
                print(f"{name}.py {hits}/{len(statements)} statements")
            print(f"Archive suite coverage {executed}/{counted} statements ({100 * executed/counted:.1f}%)")
        cleanup.callback(report_coverage)
    scheduler, api, files, stats = [importlib.import_module(name) for name in
                                    ("scheduler", "zoom_api", "file_manager", "stats_manager")]
    assert all(Path(mod.__file__).parent == sandbox for mod in (scheduler, api, files, stats))
    previous_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    cleanup.callback(logging.disable, previous_disable)
    fixture = sandbox / "tone.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-c:a", "aac", "-movflags", "+faststart",
                    str(fixture)], check=True)
    audio_bytes = fixture.read_bytes()


def response(status=200, body=None, media=b"", headers=None):
    result = MagicMock()
    result.status_code = status
    result.headers = headers or {}
    result.text = "synthetic response"
    result.json.return_value = {} if body is None else body
    result.iter_content.return_value = [media]
    result.__enter__.return_value = result
    if status >= 400:
        result.raise_for_status.side_effect = requests.HTTPError("synthetic failure", response=result)
    return result


def client():
    obj = api.ZoomClient("fixture", "fixture", "fixture")
    obj._session.close()
    obj._session = MagicMock()
    obj._session.post.return_value = response(body={"access_token": "fixture", "expires_in": 3600})
    return obj


def interrupted_process(case_dir):
    # Executed only by the parent test, inside a fresh fixture directory.
    # Read copied sources from the fixture's parent, never the application entry point.
    global api
    sys.path.insert(0, str(case_dir.parent))
    api = importlib.import_module("zoom_api")
    case_dir = case_dir.resolve(strict=True)
    obj = client()
    def chunks(**unused):
        yield b"fixture chunk"
        os._exit(24)
    obj._session.get.return_value = response()
    obj._session.get.return_value.iter_content.side_effect = chunks
    fm = importlib.import_module("file_manager").FileManager(str(case_dir / "archive"))
    dest = fm.get_target_path(date(2024, 2, 29), "one", "A")
    obj.download_recording("https://fixture.invalid/media", str(dest))


def meeting(file_id="f1", title="A", size=None, start="2024-02-29T23:50:00Z"):
    return {"uuid": "instance-" + file_id, "id": 100, "topic": title, "start_time": start,
            "recording_files": [{"id": file_id, "file_type": "M4A", "status": "completed",
                                 "download_url": "https://fixture.invalid/media", "file_size":
                                 len(audio_bytes) if size is None else size,
                                 "recording_start": "2024-03-01T00:10:00Z"}]}


class Config:
    def __init__(self, base):
        self.base = base
        self.accounts = [self.account("one")]
        self.last_run_updates = []

    @staticmethod
    def account(name):
        return dict(id=name, account_id=name, client_id="fixture", client_secret="fixture",
                    custom_name=name, enabled=True)

    def get_settings(self):
        return {"base_archive_path": str(self.base), "log_path": ""}

    def get_accounts(self):
        return self.accounts

    def update_account_last_run(self, key):
        self.last_run_updates.append(key)


class FrozenDate(date):
    today_value = date(2024, 3, 1)

    @classmethod
    def today(cls):
        return cls.today_value


class Archive(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=sandbox)))
        self.config = Config(self.work / "archive")
        self.db = stats.StatsManager(self.work / "state.db")
        self.db.init_db()
        self.addCleanup(self.db.close)
        self.service = scheduler.SchedulerService(self.config, self.db)
        self.remote = client()
        self.remote.get_meeting_participants = MagicMock(return_value=[])
        self.remote._session.get.return_value = response(media=audio_bytes)
        self.factory = self.enterContext(patch.object(scheduler, "ZoomClient", return_value=self.remote))
        self.enterContext(patch.object(scheduler.time, "sleep"))
        self.enterContext(patch.object(scheduler, "date", FrozenDate))
        FrozenDate.today_value = date(2024, 3, 1)

    def run_job(self, meetings=None, **kwargs):
        if meetings is not None:
            self.remote._session.request.return_value = response(body={"meetings": meetings})
        self.service._execute_download_job(**kwargs)
        return self.service.get_status()["last_run"]

    def archived(self):
        return list(self.config.base.rglob("*.m4a"))

    def test_valid_download_repeat_and_restart(self):
        first = self.run_job([meeting()])
        self.assertEqual((first["success"], first["recordings_downloaded"]), (True, 1))
        self.db.close()
        self.service = scheduler.SchedulerService(self.config, self.db)
        self.assertEqual(self.run_job([meeting()])["recordings_skipped"], 1)
        self.assertEqual(self.archived()[0].read_bytes(), audio_bytes)
        self.assertEqual(self.remote._session.get.call_count, 1)

    def test_two_segments_equal_size_silently_skip(self):
        obj = meeting()
        obj["recording_files"].extend(meeting("f2")["recording_files"])
        result = self.run_job([obj])
        self.assertEqual((result["success"], result["recordings_downloaded"],
                          result["recordings_skipped"]), (True, 1, 1))
        self.assertFalse(self.db.is_recording_downloaded("f2"))
        self.assertEqual(len(self.archived()), 1)

    def test_recurring_instances_different_sizes_overwrite(self):
        padded = audio_bytes + bytes.fromhex("0000000866726565")
        self.remote._session.get.side_effect = [response(media=audio_bytes), response(media=padded)]
        result = self.run_job([meeting(), meeting("f2", size=len(padded))])
        self.assertEqual((result["success"], result["recordings_downloaded"]), (True, 2))
        self.assertTrue(all(self.db.is_recording_downloaded(key) for key in ("f1", "f2")))
        self.assertEqual([p.read_bytes() for p in self.archived()], [padded])

    def test_network_failure_deletes_prior_file(self):
        self.run_job([meeting()])
        self.remote._session.get.side_effect = requests.ConnectionError("fixture offline")
        result = self.run_job([meeting("f2", size=len(audio_bytes) + 1)])
        self.assertFalse(result["success"])
        self.assertFalse(self.archived())
        self.assertTrue(self.db.is_recording_downloaded("f1"))
        self.assertEqual(self.remote._session.get.call_count, 4)

    def test_html_after_valid_file_removes_predecessor(self):
        self.run_job([meeting()])
        payload = b"<html>unavailable</html>"
        self.remote._session.get.return_value = response(media=payload)
        result = self.run_job([meeting("f2", size=len(payload))])
        self.assertEqual(result["errors"][0]["type"], "VALIDATION_FAILURE")
        self.assertFalse(self.archived())

    def test_metadata_only_file_reported_downloaded(self):
        # faststart places the complete movie metadata before all the audio packets
        pos = audio_bytes.index(b"mdat") - 4
        self.assertGreater(pos, audio_bytes.index(b"moov"))
        self.remote._session.get.return_value = response(media=audio_bytes[:pos])
        result = self.run_job([meeting()])
        self.assertEqual((result["success"], result["recordings_downloaded"]), (True, 1))
        self.assertTrue(self.db.is_recording_downloaded("f1"))
        stored = self.archived()[0]
        self.assertNotIn(b"mdat", stored.read_bytes())
        def decode(path):
            return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                                   "-f", "s16le", "pipe:1"], capture_output=True)
        self.assertEqual(len(decode(stored).stdout), 0)
        self.assertGreater(len(decode(sandbox / "tone.m4a").stdout), 0)

    def test_missing_file_and_changed_archive_root_still_skipped(self):
        self.run_job([meeting()])
        self.archived()[0].unlink()
        self.assertEqual(self.run_job([meeting()])["recordings_skipped"], 1)
        self.config.base = self.work / "new-root"
        self.assertEqual(self.run_job([meeting()])["recordings_skipped"], 1)
        self.assertFalse(self.archived())

    def test_existing_same_size_invalid_bytes_skipped(self):
        dest = files.FileManager(str(self.config.base)).get_target_path(date(2024, 2, 29), "one", "A")
        dest.write_bytes(b"X" * len(audio_bytes))
        result = self.run_job([meeting()])
        self.assertEqual((result["success"], result["recordings_skipped"]), (True, 1))
        self.assertFalse(self.db.is_recording_downloaded("f1"))

    def test_late_file_and_extended_outage_not_revisited(self):
        old = "2024-02-29"
        windows = []
        available = False
        def lookup(method, url, params, **unused):
            windows.append((params["from"], params["to"]))
            return response(body={"meetings": [meeting()] if available and params["from"] == old else []})
        self.remote._session.request.side_effect = lookup
        self.assertTrue(self.run_job()["success"])
        available = True
        for when in [date(2024, 3, 2), date(2024, 3, 7)]:
            FrozenDate.today_value = when
            self.assertTrue(self.run_job()["success"])
        self.assertEqual(windows, [(old, old), ("2024-03-01", "2024-03-01"),
                                   ("2024-03-06", "2024-03-06")])
        self.assertFalse(self.archived())
        self.assertEqual(self.run_job(target_date=date(2024, 2, 29))["recordings_downloaded"], 1)

    def test_all_stops_before_sparse_older_month(self):
        dates = []
        def lookup(method, url, params, **unused):
            dates.append((params["from"], params["to"]))
            return response(body={"meetings": [meeting()] if params["from"] == "2024-01-01" else []})
        self.remote._session.request.side_effect = lookup
        result = self.run_job(download_all=True)
        self.assertEqual(dates, [("2024-03-01", "2024-03-01"), ("2024-02-01", "2024-02-29")])
        self.assertEqual((result["success"], result["recordings_downloaded"]), (True, 0))

    def test_missing_url_prevents_following_ready_sibling(self):
        m = meeting()
        m["recording_files"][0].pop("download_url")
        m["recording_files"].extend(meeting("ready")["recording_files"])
        result = self.run_job([m])
        self.assertEqual(result["errors"][0]["type"], "UNKNOWN_ERROR")
        self.remote._session.get.assert_not_called()
        self.assertFalse(self.db.is_recording_downloaded("ready"))

    def test_missing_ids_are_collapsed_and_not_persisted(self):
        a, b = meeting(title="A"), meeting(title="B")
        for obj in (a, b):
            obj["recording_files"][0].pop("id")
        result = self.run_job([a, b])
        self.assertEqual((result["success"], result["recordings_downloaded"],
                          result["recordings_skipped"]), (True, 1, 1))
        self.assertFalse(self.db.is_recording_downloaded(""))

    def test_empty_body_is_success_but_malformed_json_is_error(self):
        self.remote._session.request.return_value = response(body={"total_records": 12})
        self.assertTrue(self.run_job()["success"])
        self.remote._session.request.return_value.json.side_effect = ValueError("fixture malformed")
        self.assertFalse(self.run_job()["success"])

    def test_page_two_failure_discards_page_one(self):
        self.remote._session.request.side_effect = [
            response(body={"meetings": [meeting()], "next_page_token": "page-two"}), response(status=404)]
        result = self.run_job()
        self.assertFalse(result["success"])
        self.remote._session.get.assert_not_called()
        self.assertFalse(self.db.is_recording_downloaded("f1"))

    def test_auth_failure_one_account_other_downloads(self):
        self.config.accounts.append(Config.account("two"))
        bad = client()
        bad._session.post.return_value = response(status=401)
        self.factory.side_effect = [bad, self.remote]
        result = self.run_job([meeting()])
        self.assertEqual((result["accounts_processed"], result["recordings_downloaded"],
                          result["errors"][0]["type"]), (2, 1, "AUTH_FAILURE"))

    def test_permissions_and_disk_full(self):
        for number in (errno.EACCES, errno.ENOSPC):
            with self.subTest(errno=number), patch.object(api.tempfile, "mkstemp",
                                                        side_effect=OSError(number, "fixture")):
                result = self.run_job([meeting()])
                self.assertEqual(result["errors"][0]["type"], "DOWNLOAD_FAILURE")
                self.assertFalse(self.archived())

    def test_expired_link_reuses_url_and_cached_token(self):
        self.remote._session.get.return_value = response(status=401)
        result = self.run_job([meeting()])
        self.assertFalse(result["success"])
        self.assertEqual((self.remote._session.post.call_count, self.remote._session.get.call_count,
                          self.remote._session.request.call_count), (1, 3, 1))

    def test_interrupted_stream_cleans_stage(self):
        self.remote._session.get.return_value.iter_content.side_effect = requests.exceptions.ChunkedEncodingError()
        result = self.run_job([meeting()])
        self.assertFalse(result["success"])
        self.assertEqual(list(self.config.base.rglob("*.tmp")), [])
        self.assertFalse(self.archived())

    def test_abrupt_exit_leaves_unowned_stage_after_restart(self):
        child = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                "--crash-fixture", str(self.work)], cwd=self.work)
        self.assertEqual(child.returncode, 24)
        old_stage = list(self.config.base.rglob("*.tmp"))
        self.assertEqual(len(old_stage), 1)
        self.assertFalse(self.archived())
        self.assertEqual(self.run_job([meeting()])["recordings_downloaded"], 1)
        self.assertTrue(old_stage[0].exists())

    def test_disabled_account_skipped_then_enabled_without_backfill(self):
        self.config.accounts[0]["enabled"] = False
        self.assertEqual(self.run_job([meeting()])["accounts_processed"], 0)
        self.config.accounts[0]["enabled"] = True
        FrozenDate.today_value = date(2024, 3, 7)
        self.assertEqual(self.run_job([])["accounts_processed"], 1)
        self.assertEqual(self.remote._session.request.call_args.kwargs["params"]["from"], "2024-03-06")

    def test_invalid_media_after_promotion_and_same_size_restart(self):
        payload = b"{ }"
        obj = meeting(size=len(payload))
        self.remote._session.get.return_value = response(media=payload)
        with patch.object(files.FileManager, "validate_m4a", side_effect=SystemExit(24)):
            with self.assertRaises(SystemExit):
                self.run_job([obj])
        self.assertEqual(self.archived()[0].read_bytes(), payload)
        self.service = scheduler.SchedulerService(self.config, self.db)
        second = self.run_job([obj])
        self.assertEqual((second["success"], second["recordings_skipped"]), (True, 1))
        self.assertFalse(self.db.is_recording_downloaded("f1"))

    def test_file_organized_by_meeting_day_across_midnight(self):
        self.run_job([meeting()])
        self.assertEqual(self.archived()[0].relative_to(self.config.base).parts[0], "20240229")

    def test_two_accounts_with_distinct_ids_and_names(self):
        self.config.accounts.append(Config.account("two"))
        self.remote._session.request.side_effect = [response(body={"meetings": [meeting()]}),
                                                    response(body={"meetings": [meeting("f2")]})]
        result = self.run_job()
        self.assertEqual((result["accounts_processed"], result["recordings_downloaded"]), (2, 2))
        self.assertEqual({p.parent.name for p in self.archived()}, {"one", "two"})


class Contract(unittest.TestCase):
    def setUp(self):
        self.remote = client()
        self.addCleanup(self.remote.close)
        self.sleep = self.enterContext(patch.object(api.time, "sleep"))

    def test_token_cache_and_preexpiry_renewal(self):
        for instant, posts in [(1000, 1), (4499, 1), (4500, 2)]:
            with patch.object(api.time, "time", return_value=instant):
                self.remote.authenticate()
            self.assertEqual(self.remote._session.post.call_count, posts)

    def test_profile_and_two_recording_pages(self):
        responses = [response(body={"id": "fixture"}), response(body={"meetings": [meeting()],
                     "next_page_token": "two"}), response(body={"meetings": [meeting("f2")]})]
        self.remote._session.request.side_effect = responses
        self.remote.test_connection()
        self.assertEqual(len(self.remote.list_recordings(date(2024, 12, 31), date(2024, 12, 31))), 2)
        calls = self.remote._session.request.call_args_list
        self.assertTrue(calls[0].args[1].endswith("/users/me"))
        self.assertTrue(all(c.args[1].endswith("/users/me/recordings") for c in calls[1:]))
        self.assertEqual(calls[2].kwargs["params"]["next_page_token"], "two")

    def test_transient_and_permanent_list_errors(self):
        for failure in [401, 429, 500, "timeout"]:
            with self.subTest(failure=failure):
                first = (requests.Timeout("fixture") if failure == "timeout" else
                         response(status=failure, headers={"Retry-After": "120"}))
                self.remote._session.request.side_effect = [first, response(body={"meetings": []})]
                self.assertEqual(self.remote.list_recordings(date(2024, 1, 1), date(2024, 1, 1)), [])
                if failure == 429:
                    self.sleep.assert_called_with(60)
        for status in (403, 404):
            with self.subTest(status=status):
                self.remote._session.request.side_effect = [response(status=status)]
                with self.assertRaises(api.ZoomAPIError):
                    self.remote.list_recordings(date(2024, 1, 1), date(2024, 1, 1))

    def test_exhausted_rate_limit(self):
        self.remote._session.request.return_value = response(status=429)
        with self.assertRaises(api.ZoomAPIError):
            self.remote.list_recordings(date(2024, 1, 1), date(2024, 1, 1))
        self.assertEqual(self.remote._session.request.call_count, 4)

    def test_partial_participant_page_read_as_complete(self):
        self.remote._session.request.side_effect = [response(body={"participants": [{"name": "Fixture"}],
                                                   "next_page_token": "two"}), response(status=403)]
        self.assertEqual(len(self.remote.get_meeting_participants("fixture/instance")), 1)
        url = self.remote._session.request.call_args.args[1]
        self.assertTrue(url.endswith("/fixture/instance/participants"))

    def test_filename_boundaries(self):
        mgr = files.FileManager(str(sandbox))
        self.assertEqual(mgr.sanitize_filename("Café's song"), "Café's_song")
        self.assertEqual(mgr.sanitize_filename("A/B"), mgr.sanitize_filename("A B"))
        self.assertEqual(mgr.build_filename(date(2024, 1, 1), "CON"), "20240101CON.m4a")
        self.assertGreater(len(mgr.build_filename(date(2024, 1, 1), "界" * 200).encode()), 255)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--crash-fixture":
        interrupted_process(Path(sys.argv[2]))
    else:
        if "--coverage" in sys.argv:
            sys.argv.remove("--coverage")
            measure_coverage = True
        unittest.main(verbosity=2)
