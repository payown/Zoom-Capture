"""Verify the Docker lifecycle fixture reaches the real worker validation boundary offline."""
from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from archive_store import ArchiveStore


class ContainerProviderFixtureTests(unittest.TestCase):
    def test_manual_worker_reaches_validated_receipt_with_container_provider(self):
        with patch.object(sys,"path",[str(Path(__file__).parent / "container"),*sys.path]):
            import service_fixture
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            archive, logs = state / "archive",state / "logs"
            archive.mkdir()
            logs.mkdir()
            tone = state / "fixture.m4a"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=duration=0.12",
                            "-c:a","aac",str(tone)],check=True,timeout=30)
            app = create_app(config_path=state / "config.json",db_path=state / "zoom_capture.db",
                             secret_key="offline-fixture-only",testing=True)
            config = app.extensions["config_manager"]
            config.update_settings({"base_archive_path":str(archive),"log_path":str(logs)})
            config.add_account("Fixture","tenant","app","fixture",host_mode="selected",host_ids=["host"])
            worker = app.extensions["scheduler_service"]
            phases = []
            try:
                with patch.object(service_fixture,"STATE",state), patch.object(service_fixture,"TONE",tone), patch(
                    "scheduler.ZoomClient",service_fixture.ZoomFixture
                ), patch.object(ArchiveStore,"_boundary",staticmethod(phases.append)), patch(
                    "requests.sessions.Session.send",side_effect=AssertionError("External HTTP disabled")
                ):
                    job = worker.run_now(date(2025,1,15))
                    worker.wait_for_jobs()
                self.assertIn("validated",phases)
                self.assertEqual(worker.get_status(job)["selected_run"]["recordings_downloaded"],1)
            finally:
                worker.shutdown()
                app.extensions["stats_manager"].close()
