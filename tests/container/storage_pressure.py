"""Exercise a real kernel ENOSPC after new-download admission on an isolated Linux tmpfs."""
from datetime import date
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, "/app")
from archive_store import ArchiveStore
from file_manager import ArchivePathError, STORAGE_RESERVE, checksum


ROOT = Path("/pressure")
CAPACITY = 272 * 1024**2


def require_disposable_mount():
    mounts = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        if left.split()[4] == str(ROOT):
            mounts.append(right.split()[0])
    capacity = shutil.disk_usage(ROOT).total
    if mounts != ["tmpfs"] or capacity != CAPACITY or any(ROOT.iterdir()) or os.geteuid() != 10001:
        raise RuntimeError("Use only an empty dedicated 272 MiB /pressure tmpfs owned by the container service.")


def fill_competing_file(path):
    # A different consumer takes the available space after the archive already admitted this transfer.
    # Write real pages. Sparse truncation would leave free blocks and could not exercise ENOSPC.
    block = bytes(1024**2)
    with path.open("xb", buffering=0) as stream:
        try:
            for _ in range(CAPACITY // len(block) + 2):
                if not stream.write(block):
                    raise AssertionError("Competing writer made no progress")
        except OSError as exc:
            if exc.errno != errno.ENOSPC:
                raise
        else:
            raise AssertionError("Disposable filesystem did not report ENOSPC")


def exercise():
    require_disposable_mount()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "state.db"
        audio = Path(tmp) / "synthetic.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=532:duration=20", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(audio)], check=True, timeout=60)
        media = audio.read_bytes()
        page = os.sysconf("SC_PAGE_SIZE")
        assert len(media) > 2 * page
        store = ArchiveStore(db)
        scope = ("fixture-account", "fixture-host", "fixture-meeting")

        def capture(key, write):
            return store.capture(*scope, key, ROOT, "Fixture", date(2025, 1, 15), "Fixture",
                                 len(media), write)

        def unavailable(path):
            raise AssertionError("No provider request was expected for this operation")

        _, original = capture("prior", lambda p: p.write_bytes(media))
        witness = checksum(original)
        assert witness == hashlib.sha256(media).hexdigest()
        filler = ROOT / "competing-writer.fixture"

        def interrupted(stage):
            with stage.open("xb", buffering=0) as output:
                assert output.write(media[:page]) == page
                os.fsync(output.fileno())
                fill_competing_file(filler)
                remaining = memoryview(media)[page:]
                while remaining:
                    n = output.write(remaining)
                    if not n:
                        raise AssertionError("Archive writer made no progress")
                    remaining = remaining[n:]
                os.fsync(output.fileno())

        try:
            try:
                capture("interrupted", interrupted)
            except OSError as exc:
                if exc.errno != errno.ENOSPC:
                    raise
            else:
                raise AssertionError("Active archive stage did not receive the native ENOSPC error")
            full_free = shutil.disk_usage(ROOT).free
            assert full_free < page and checksum(original) == witness
            candidate, = store.list_recovery(ROOT)
            partial = ROOT / candidate["path"]
            saved = partial.read_bytes()
            assert page <= len(saved) < len(media) and saved == media[:len(saved)]
            assert list(ROOT.rglob("*.m4a")) == [original]
            try:
                capture("too-little-space", unavailable)
            except ArchivePathError as exc:
                assert "free space" in str(exc)
            else:
                raise AssertionError("New download was admitted while storage was full")
        finally:
            filler.unlink(missing_ok=True)

        recovered_free = shutil.disk_usage(ROOT).free
        assert recovered_free > STORAGE_RESERVE + len(media)
        store = ArchiveStore(db)
        store.recover_archive(ROOT)
        assert capture("prior", unavailable) == ("verified", original)
        result, completed = capture("interrupted", lambda p: p.write_bytes(media))
        assert result == "downloaded" and completed != original
        assert checksum(original) == checksum(completed) == witness and partial.read_bytes() == saved
        return dict(filesystem="tmpfs", capacity_bytes=CAPACITY, kernel_errno=errno.ENOSPC,
                    free_at_failure=full_free, free_after_releasing_competing_file=recovered_free,
                    partial_bytes_preserved=len(saved), previous_recording_unchanged=True,
                    new_download_paused=True, recovered_verified_files=2)


if __name__ == "__main__":
    print(json.dumps(exercise(), indent=2))
