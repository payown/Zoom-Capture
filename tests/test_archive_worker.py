"""Exercise phase-one invariants through the scheduler's archive entry point."""

import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from scheduler import SchedulerService
from stats_manager import StatsManager


class WorkerArchiveTests(unittest.TestCase):
    def test_verified_counts_and_preservation_through_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            root = base / "archive"
            root.mkdir()
            tone = base / "sample.m4a"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=duration=0.1",
                    "-c:a",
                    "aac",
                    str(tone),
                ],
                check=True,
            )
            media = tone.read_bytes()
            store = StatsManager(base / "state.db")
            store.init_db()
            config = MagicMock()
            config.get_settings.return_value = {"base_archive_path": str(root)}
            config.get_accounts.return_value = [
                dict(
                    id="acct",
                    custom_name="Team",
                    enabled=True,
                    account_id="tenant",
                    client_id="fixture",
                    client_secret="fixture",
                    host_mode="selected",
                    host_ids=["host"],
                )
            ]
            config.get_account.side_effect = lambda **kw: config.get_accounts.return_value[0]
            remote = MagicMock()
            remote.get_meeting_participants.return_value = []
            recordings = []
            meeting = {
                "uuid": "occurrence",
                "host_id": "host",
                "topic": "Shared topic",
                "start_time": "2024-02-29T00:00:00Z",
                "recording_files": recordings,
            }

            def recording(key, size=len(media)):
                return dict(
                    id=key,
                    file_type="M4A",
                    status="completed",
                    file_size=size,
                    download_url="https://us02web.zoom.us/rec/" + key,
                )

            recordings.extend([recording("a"), recording("b")])
            config.worker_snapshot.return_value = (
                config.get_settings.return_value,
                config.get_accounts.return_value,
            )
            remote.iter_hosts.side_effect = lambda mode, hosts: iter(hosts)
            remote.iter_recordings.side_effect = lambda *args: iter([meeting])

            def download(url, path, size):
                if url.endswith("fail"):
                    raise OSError("fixture offline")
                Path(path).write_bytes(media)

            remote.download_recording.side_effect = download
            try:
                service = SchedulerService(config, store)
                with patch("scheduler.ZoomClient", return_value=remote):
                    service.run_now(target_date=date(2024, 2, 29))
                    service.wait_for_jobs()
                    result = service.get_status()["last_run"]
                    self.assertEqual(result["recordings_downloaded"], 2, result)
                    files = list(root.rglob("*.m4a"))
                    self.assertEqual(len(files), 2)
                    recordings.append(recording("fail", len(media) + 1))
                    service.run_now(target_date=date(2024, 2, 29))
                    service.wait_for_jobs()
                    result = service.get_status()["last_run"]
                    self.assertFalse(result["success"], result)
                    self.assertEqual(result["recordings_skipped"], 2)
                    self.assertEqual([p.read_bytes() for p in files], [media, media])
            finally:
                store.close()
