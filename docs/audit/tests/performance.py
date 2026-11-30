"""Local synthetic measurements and two independent operational controls. No network or live config."""

import gc
import importlib
import json
import logging
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from apscheduler.events import EVENT_JOB_EXECUTED
from cryptography.fernet import Fernet
from requests import Response

HERE = Path(__file__).resolve()
ROOT = HERE.parents[3]
NAMES = ("app", "config_manager", "file_manager", "scheduler", "stats_manager", "stats_collector", "zoom_api")


def timing(func):
    func()  # Warm operation, including filesystem and SQLite page cache.
    samples = []
    for _ in range(3):
        begin = time.perf_counter()
        result = func()
        samples.append(round((time.perf_counter() - begin) * 1000, 2))
    return result, samples


def peak(func):
    gc.collect()
    tracemalloc.start()
    try:
        result = func()
        return result, round(tracemalloc.get_traced_memory()[1] / 1048576, 2)
    finally:
        tracemalloc.stop()


def emit(label, **details):
    print(label, json.dumps(details), flush=True)


def scans(root, modules):
    base = root / "archive"
    manager = modules["file_manager"].FileManager(str(base))
    last = 0
    for end in (1000, 10000, 20000):
        for index in range(last, end):
            day = date(2024, 1, 1) + timedelta(days=index // 100)
            directory = base / day.strftime("%Y%m%d") / ("host" + str(index % 5))
            if index % 100 < 5:
                directory.mkdir(parents=True, exist_ok=True)
            (directory / (str(index) + ".m4a")).write_bytes(b"x")
        last = end
        result, samples = timing(manager.get_archive_stats)
        assert result["total_files"] == result["total_size_bytes"] == end
        emit("archive_scan", files=end, date_dirs=result["date_folders"], ms=samples,
             median_ms=statistics.median(samples))


def reply(data):
    result = Response()
    result.status_code = 200
    result._content = json.dumps(data).encode()
    return result


def fake_meeting(tenant, i):
    return {"uuid": f"occ-{tenant}-{i}", "start_time": "2024-02-05T00:00:00Z", "topic": "Fixture",
            "duration": 3, "recording_files": [{"id": f"f-{tenant}-{i}", "file_type": "M4A",
            "download_url": "https://fixture.invalid/file", "file_size": 1}]}


class Transport:
    def __init__(self, count, calls):
        self.count = count
        self.calls = calls

    def post(self, url, data, **kwargs):
        self.tenant = data["account_id"]
        self.calls["tokens"] += 1
        return reply({"access_token": "fixture", "expires_in": 3600})

    def request(self, method, url, params, **kwargs):
        if url.endswith("/participants"):
            self.calls["participants"] += 1
            return reply({"participants": []})
        assert url.endswith("/recordings")
        self.calls["list_pages"] += 1
        start = int(params.get("next_page_token", 0))
        end = min(start + int(params["page_size"]), self.count)
        return reply({"meetings": [fake_meeting(self.tenant, i) for i in range(start, end)],
                      "next_page_token": str(end) if end < self.count else ""})

    def get(self, *args, **kwargs):
        self.calls["media"] += 1
        raise AssertionError("All synthetic recordings here are already indexed")

    def close(self):
        pass


def account_scaling(root, modules):
    api = modules["zoom_api"]
    scheduler = modules["scheduler"]
    for count in (1, 5, 10, 20):
        accounts = [dict(id=str(i), account_id=str(i), client_id="fixture", client_secret="fixture",
                         custom_name="fixture" + str(i), enabled=True) for i in range(count)]
        class Settings:
            def get_settings(self):
                return {"base_archive_path": str(root / "archive"), "log_path": ""}
            def get_accounts(self):
                return accounts
            def update_account_last_run(self, key):
                pass
        db = modules["stats_manager"].StatsManager(root / f"state-{count}.db")
        db.init_db()
        for i in range(count):
            for j in range(5):
                item = fake_meeting(str(i), j)
                db.record_meeting_data(item, str(i))
                db.record_download(item["recording_files"][0]["id"], "fixture")
        svc = scheduler.SchedulerService(Settings(), db)
        calls = Counter()
        holds = []
        with (
            patch.object(api.requests, "Session", side_effect=lambda: Transport(5, calls)),
            patch.object(scheduler.time, "sleep", side_effect=holds.append),
        ):
            svc._execute_download_job(date(2024, 2, 5))
        result = svc.get_status()["last_run"]
        assert result["success"] and result["recordings_skipped"] == 5 * count
        assert calls == {"tokens": count, "list_pages": count, "participants": 5 * count}
        emit("repeat_scan", accounts=count, calls=calls, media=calls["media"],
             skips=result["recordings_skipped"], requested_sleep_s=round(sum(holds), 2))
        db.close()


def pagination(modules):
    api = modules["zoom_api"]
    for n in (300, 3000, 10000):
        calls = Counter()
        with patch.object(api.requests, "Session", side_effect=lambda: Transport(n, calls)):
            client = api.ZoomClient("fixture", "fixture", "fixture")
            meetings, mib = peak(lambda: client.list_recordings(date(2024, 2, 1), date(2024, 2, 29)))
        assert len(meetings) == n
        emit("paged_list", meetings=n, pages=calls["list_pages"], python_peak_mib=mib)


def analytics(root, modules):
    manager = modules["stats_manager"].StatsManager(root / "analytics.db")
    manager.init_db()
    conn = manager._get_conn()
    start = 0
    for size in (1000, 20000):
        conn.executemany("INSERT INTO recordings (id, meeting_id, account_id, recording_start, "
                         "file_type, file_size, duration_minutes) VALUES (?,?,?,?,?,?,?)",
                         ((str(i), str(i), str(i % 20), f"2024-02-{i%28+1:02}T00:00:00Z",
                           "M4A", 8, 3) for i in range(start, size)))
        conn.commit()
        start = size
        result, summary = timing(manager.get_summary)
        assert result["total_recordings"] == size
        result, daily = timing(lambda: manager.get_daily_stats("2024-02-02", "2024-02-02"))
        assert len(result) == 1
        emit("analytics", rows=size, summary_ms=summary, one_day_ms=daily)
    manager.close()


def log_view(root, modules):
    web = modules["app"]
    directory = root / "logs"
    directory.mkdir()
    web.config_manager.update_settings({"log_path": str(directory)})
    log_file = directory / "zoom_archival_20240229.log"
    line = b"INFO  synthetic archive event for benchmark only                 \n"
    for size in (1, 8):
        group = line * 63 + line.replace(b"INFO ", b"ERROR")
        log_file.write_bytes((group * (size * 1048576 // len(group) + 1))[:size*1048576])
        for mode in (False, True):
            route = "/api/logs/20240229" + ("?errors_only=true" if mode else "")
            with web.app.test_request_context(route):
                run = lambda: web.api_get_log("20240229")
                response, ms = timing(run)
                measured, mib = peak(run)
                assert response.status_code == measured.status_code == 200
                emit("log_view", file_mib=size, filtered=mode, response_bytes=len(response.get_data()),
                     ms=ms, python_peak_mib=mib)


def media_stream(root, modules):
    # Measures the transfer/staging code only. The fixture contains zero-filled bytes.
    api = modules["zoom_api"]
    class Stream:
        def __init__(self, count):
            self.count = count
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size):
            chunk = bytes(chunk_size)
            for _ in range(self.count // chunk_size):
                yield chunk
    class LocalTransport(Transport):
        def get(self, *args, **kwargs):
            return Stream(self.count)
    for mib in (8, 128):
        size = mib * 1048576
        with patch.object(api.requests, "Session", side_effect=lambda: LocalTransport(size, Counter())):
            client = api.ZoomClient("fixture", "fixture", "fixture")
            dest = root / f"stream-{mib}.bin"
            begin = time.perf_counter()
            path, memory = peak(lambda: client.download_recording("https://fixture.invalid/media",
                                                                   str(dest), size))
            elapsed = time.perf_counter() - begin
            assert Path(path).stat().st_size == size
            emit("synthetic_media_write", mib=mib, elapsed_ms=round(elapsed * 1000, 2),
                 python_peak_mib=memory)


def child_write(src, config):
    sys.path.insert(0, str(src))
    manager = importlib.import_module("config_manager").ConfigManager(config)
    manager.update_settings({"run_time": "04:48"})


def challenge_config(root, modules):
    path = root / "challenge.json"
    manager = modules["config_manager"].ConfigManager(path)
    manager.ensure_config_exists()
    child = [sys.executable, "-I", "-B", str(HERE), "--settings-writer", str(root), str(path)]
    original_save = manager.save
    def nested_writer(data):
        subprocess.run(child, cwd=root, check=True, capture_output=True, timeout=20)
        assert manager.load()["run_time"] == "04:48"
        original_save(data)
    with patch.object(manager, "save", side_effect=nested_writer):
        manager.add_account("Fixture", "fixture", "fixture", "fixture")
    after = manager.load()
    assert len(after["accounts"]) == 1 and after["run_time"] == "13:00"
    subprocess.run(child, cwd=root, check=True, capture_output=True, timeout=20)
    final = manager.load()
    assert len(final["accounts"]) == 1 and final["run_time"] == "04:48"
    emit("independent_config_control", child_committed=True, parent_overwrote_setting=True,
         sequential_saves_preserve_both=True)


def challenge_scheduler(root, modules):
    cfg = modules["config_manager"].ConfigManager(root / "isolated-clock.json")
    cfg.ensure_config_exists()
    cfg.update_settings({"base_archive_path": str(root / "clock"), "run_time": "23:23"})
    sched = modules["scheduler"]
    completed, rejected = threading.Event(), threading.Event()
    class Rejections(logging.Handler):
        def emit(self, record):
            if record.exc_info and isinstance(record.exc_info[1], RuntimeError):
                if "shutdown" in str(record.exc_info[1]):
                    rejected.set()
    logger = logging.getLogger("apscheduler.scheduler")
    handler = Rejections()
    logger.addHandler(handler)
    def run_once(service, expect):
        completed.clear()
        rejected.clear()
        service.start()
        try:
            service._scheduler.modify_job(sched.JOB_ID, next_run_time=datetime.now(timezone.utc))
            assert expect.wait(6)
            assert service.get_status()["scheduler_active"]
        finally:
            service.stop()
    def on_completed(event):
        if event.job_id == sched.JOB_ID:
            completed.set()
    try:
        service = sched.SchedulerService(cfg)
        service._scheduler.add_listener(on_completed, EVENT_JOB_EXECUTED)
        run_once(service, completed)
        run_once(service, rejected)
        assert not completed.is_set()
        fresh = sched.SchedulerService(cfg)
        fresh._scheduler.add_listener(on_completed, EVENT_JOB_EXECUTED)
        run_once(fresh, completed)
        emit("independent_scheduler_control", initial_fired=True, reused_rejected=True, fresh_fired=True)
    finally:
        logger.removeHandler(handler)


def main():
    logging.getLogger().addHandler(logging.NullHandler())
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        try:
            for name in NAMES:
                shutil.copyfile(ROOT / (name + ".py"), root / (name + ".py"))
            os.chdir(root)
            sys.path.insert(0, str(root))
            with (
                patch.dict(os.environ, {"FLASK_SECRET_KEY": "synthetic-test-only",
                           "ZOOM_CAPTURE_ENCRYPTION_KEY": Fernet.generate_key().decode()}),
                patch("dotenv.load_dotenv", return_value=False),
                patch("requests.adapters.HTTPAdapter.send", side_effect=AssertionError("No external HTTP")),
            ):
                modules = {name: importlib.import_module(name) for name in NAMES}
                assert all(Path(module.__file__).parent == root for module in modules.values())
                try:
                    if "--media-only" in sys.argv:
                        media_stream(root, modules)
                        return
                    challenge_scheduler(root, modules)
                    challenge_config(root, modules)
                    account_scaling(root, modules)
                    pagination(modules)
                    analytics(root, modules)
                    log_view(root, modules)
                    media_stream(root, modules)
                    scans(root, modules)
                finally:
                    modules["app"].stats_manager.close()
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--settings-writer":
        child_write(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
