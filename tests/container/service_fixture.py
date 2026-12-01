"""Container-only fake provider. The production entry point owns HTTP, scheduling and storage."""
from datetime import date
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0, "/app")
from archive_store import ArchiveStore
import service

STATE = Path("/data/state")
TONE = Path("/tmp/fixture.m4a")


class ZoomFixture:
    def __init__(self, *args):
        pass

    def authenticate(self):
        pass

    def close(self):
        pass

    def iter_hosts(self, mode, selectors):
        return iter(selectors)

    def iter_recordings(self, host, start, end):
        if not start <= date(2025, 1, 15) <= end or (STATE / "offline-fixture").exists():
            return
        yield dict(uuid="synthetic-occurrence", host_id=host, start_time="2025-01-15T12:00:00Z",recording_count=1,
                   topic="Synthetic test audio", recording_files=[dict(id="audio", file_type="M4A",
                   status="completed", file_size=TONE.stat().st_size, download_url="https://zoom.us/rec/fixture")])

    def download_recording(self, url, path, size):
        if (STATE / "offline-fixture").exists():
            raise AssertionError("The fixture source is unavailable")
        Path(path).write_bytes(TONE.read_bytes())

    def meeting_recordings(self, meeting):
        return {}


def boundary(phase):
    if phase == "validated" and (STATE / "arm-fixture").exists():
        (STATE / "reached-fixture").touch()
        time.sleep(600)


if __name__ == "__main__":
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "sine=duration=0.12", "-c:a", "aac", str(TONE)], check=True)
    with patch("scheduler.ZoomClient", ZoomFixture), patch.object(ArchiveStore, "_boundary", staticmethod(boundary)), patch(
        "requests.sessions.Session.send", side_effect=AssertionError("External HTTP disabled")
    ):
        service.main()
