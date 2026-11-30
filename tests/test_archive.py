"""Synthetic archive invariants. All paths and decoded samples are disposable."""
import errno
import hashlib
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from archive_store import ArchiveStore
from file_manager import FileManager, FileValidationError


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            tone = Path(folder, "tone.m4a")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=0.2", "-c:a", "aac", "-movflags",
                            "+faststart", str(tone)], check=True)
            cls.media = tone.read_bytes()

    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "archive"
        self.root.mkdir()
        self.db = self.base / "state.db"
        self.store = ArchiveStore(self.db)
        self.day = date(2024, 2, 29)
        self.writer = Mock(side_effect=lambda path: path.write_bytes(self.media))

    def capture(self, fid="one", **kwargs):
        fields = dict(account_id="tenant", host_id="host", meeting_id="occurrence",
                      file_id=fid, archive_root=self.root, account_name="Account",
                      recorded_date=self.day, topic="Meeting", expected_size=len(self.media),
                      download=self.writer)
        fields.update(kwargs)
        return self.store.capture(**fields)

    def test_distinct_scoped_ids_and_segments_with_equal_size(self):
        a = self.capture()[1]
        b = self.capture("two")[1]
        c = self.capture(account_id="other")[1]
        self.assertEqual(len({a, b, c}), 3)
        self.assertEqual(self.capture()[0], "verified")
        self.assertEqual(self.writer.call_count, 3)

    def test_existing_recording_survives_transfer_and_disk_errors(self):
        p = self.capture()[1]
        checksum = hashlib.sha256(p.read_bytes()).digest()
        for code in (errno.ENOSPC, errno.EACCES, errno.ECONNRESET):
            def fail(stage):
                stage.write_bytes(b"partial")
                raise OSError(code, "test")
            with self.assertRaises(OSError):
                self.capture(str(code), download=fail)
            self.assertEqual(hashlib.sha256(p.read_bytes()).digest(), checksum)
            self.assertEqual(list(self.root.rglob("*.m4a")), [p])

    def test_corrupt_empty_non_audio_and_misreported_size(self):
        mdat = self.media.index(b"mdat") - 4
        p = self.capture()[1]
        for payload, size in [(b"", None), (b"{}", None), (b"<html/>", None),
                              (self.media[:mdat], None), (self.media[:-75], None),
                              (self.media, len(self.media) + 1)]:
            with self.subTest(size=size, length=len(payload)), self.assertRaises(FileValidationError):
                self.capture("bad", expected_size=size, download=lambda stage: stage.write_bytes(payload))
        self.assertEqual(list(self.root.rglob("*.m4a")), [p])
        self.assertEqual(self.store.summary(self.root)["total_files"], 1)

    def test_legacy_and_damaged_targets_preserved(self):
        legacy = FileManager(str(self.root)).get_target_path(self.day, "Account", "Meeting")
        legacy.write_bytes(b"x" * len(self.media))
        p = self.capture()[1]
        self.assertNotEqual(legacy, p)
        self.assertEqual(legacy.read_bytes(), b"x" * len(self.media))
        p.write_bytes(b"y" * len(self.media))
        corrected = self.capture()[1]
        self.assertNotEqual(corrected, p)
        self.assertEqual(corrected.read_bytes(), self.media)
        self.assertEqual(p.read_bytes(), b"y" * len(self.media))

    def test_interrupted_download_validation_publish_and_commit(self):
        for boundary in ("writing", "validated", "published", "verified"):
            with self.subTest(boundary=boundary):
                def stop(phase):
                    if phase == boundary:
                        raise SystemExit(24)
                with patch.object(self.store, "_boundary", side_effect=stop):
                    with self.assertRaises(SystemExit):
                        self.capture(boundary)
                self.store = ArchiveStore(self.db)
                _, path = self.capture(boundary)
                self.assertEqual(path.read_bytes(), self.media)
                self.assertFalse(list(self.root.rglob("*.part")))
        self.assertEqual(len(list(self.root.rglob("*.m4a"))), 4)

    def test_invalid_bytes_never_visible_when_interrupted_before_validation(self):
        def interrupt(stage):
            stage.write_bytes(b"{ }")
            raise SystemExit(24)
        with self.assertRaises(SystemExit):
            self.capture(download=interrupt)
        self.assertFalse(list(self.root.rglob("*.m4a")))
        self.store = ArchiveStore(self.db)
        self.store.reconcile(self.root, "tenant", "host")
        self.assertIn(self.day, self.store.retry_dates(self.root, "tenant", "host"))
        candidate, = self.store.list_recovery(self.root)
        self.assertEqual((self.root / candidate["path"]).read_bytes(), b"{ }")

    def test_missing_changed_root_and_verified_move(self):
        original = self.capture()[1]
        moved = original.with_name("moved.m4a")
        original.rename(moved)
        self.store.scan(self.root)
        self.store.reconcile(self.root, "tenant", "host")
        self.assertEqual(self.capture(), ("verified", moved))
        self.assertEqual(self.writer.call_count, 1)
        moved.unlink()
        self.store.reconcile(self.root, "tenant", "host")
        self.assertIn(self.day, self.store.retry_dates(self.root, "tenant", "host"))
        self.assertEqual(self.capture()[0], "downloaded")
        second = self.base / "another-root"
        second.mkdir()
        self.assertEqual(self.capture(archive_root=second)[0], "downloaded")

    def test_moved_root_can_verify_existing_copy(self):
        original = self.capture()[1]
        second = self.base / "other"
        target = second / original.relative_to(self.root)
        target.parent.mkdir(parents=True)
        target.write_bytes(original.read_bytes())
        self.assertEqual(self.capture(archive_root=second), ("verified", target))
        self.assertEqual(self.writer.call_count, 1)

    def test_unknown_long_titles_and_directory_components(self):
        for unsafe in ("..", "CON", "a/b", "a\\b", "Q:drive", "...​"):
            p = self.capture(unsafe, account_name=unsafe, topic="界" * 500)[1]
            self.assertTrue(p.is_relative_to(self.root))
            self.assertLessEqual(len(p.name.encode("utf-8")), 255)
        self.assertEqual(len(list(self.root.rglob("*.m4a"))), 6)

    def test_concurrent_same_identity_transfers_once(self):
        ready = threading.Event()
        go = threading.Event()
        def delayed(stage):
            ready.set()
            self.assertTrue(go.wait(10))
            stage.write_bytes(self.media)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.capture, download=delayed)
            self.assertTrue(ready.wait(10))
            second = pool.submit(self.capture)
            go.set()
            self.assertEqual(first.result()[0], "downloaded")
            self.assertEqual(second.result()[0], "verified")
        self.writer.assert_not_called()

    def test_sql_failure_after_publication_recovers_without_retransfer(self):
        def fail(phase):
            if phase == "published":
                raise sqlite3.OperationalError("fixture commit failed")
        with patch.object(self.store, "_boundary", side_effect=fail):
            with self.assertRaises(sqlite3.OperationalError):
                self.capture()
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.store = ArchiveStore(self.db)
        self.assertEqual(self.capture()[0], "verified")
        self.assertEqual(self.writer.call_count, 1)
