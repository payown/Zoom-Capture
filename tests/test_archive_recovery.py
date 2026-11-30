"""Independent crash, filesystem and SQLite tests for recovery and operator inventory."""
import multiprocessing
import os
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from archive_store import ArchiveStore
from file_manager import ArchivePathError, FileValidationError


def capture(store, root, writer, size, fid="crash"):
    return store.capture("a", "h", "m", fid, root, "Team", date(2024, 1, 1), "Test", size, writer)


def transfer_child(db, root, tone, mode, gate=None):
    store = ArchiveStore(db)
    def emit(stage):
        if mode == "midstream":
            stage.write_bytes(b"partial")
            os._exit(27)
        with Path(str(db) + ".calls").open("ab") as count:
            count.write(b"x")
        stage.write_bytes(Path(tone).read_bytes())
    def boundary(phase):
        if phase == mode:
            os._exit(27)
    store._boundary = boundary
    if gate:
        gate.wait(15)
    capture(store, root, emit, Path(tone).stat().st_size)


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.audio = Path(cls.tmp.name) / "synthetic.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=duration=0.1", "-c:a", "aac", str(cls.audio)], check=True)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.work / "archive"
        self.root.mkdir()
        self.db = self.work / "state.db"
        self.store = ArchiveStore(self.db)
        self.writer = Mock(side_effect=lambda stage: stage.write_bytes(self.audio.read_bytes()))

    def test_abrupt_child_exits_and_competing_processes(self):
        spawn = multiprocessing.get_context("spawn")
        for boundary in ("midstream", "validated", "published", "verified"):
            with self.subTest(boundary=boundary):
                case = self.work / boundary
                case.mkdir()
                db = self.work / (boundary + ".db")
                child = spawn.Process(target=transfer_child, args=(db, case, self.audio, boundary))
                child.start()
                child.join(20)
                self.assertEqual(child.exitcode, 27)
                store = ArchiveStore(db)
                store.reconcile(case, "a", "h")
                _, recovered = capture(store, case, self.writer, self.audio.stat().st_size)
                self.assertEqual(recovered.read_bytes(), self.audio.read_bytes())
                self.assertEqual(list(case.rglob("*.m4a")), [recovered])
                self.assertEqual([p.read_bytes() for p in case.rglob("*.part")], [b"partial"] if boundary == "midstream" else [])
        gate = spawn.Event()
        children = [spawn.Process(target=transfer_child, args=(self.db, self.root, self.audio, "", gate))
                    for _ in range(2)]
        for child in children:
            child.start()
        gate.set()
        for child in children:
            child.join(20)
            self.assertEqual(child.exitcode, 0)
        self.assertEqual(Path(str(self.db) + ".calls").read_bytes(), b"x")

    def test_replaced_or_missing_storage_root_fails_closed(self):
        original = capture(self.store, self.root, self.writer, self.audio.stat().st_size)[1]
        moved = self.work / "original"
        self.root.rename(moved)
        with self.assertRaises(ArchivePathError):
            capture(self.store, self.root, self.writer, self.audio.stat().st_size)
        self.assertFalse(self.root.exists())
        self.root.mkdir()
        with self.assertRaises(ArchivePathError):
            capture(self.store, self.root, self.writer, self.audio.stat().st_size)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual((moved / original.relative_to(self.root)).read_bytes(), self.audio.read_bytes())

    def test_failed_refresh_keeps_verified_digest_for_late_relocation(self):
        original = capture(self.store, self.root, self.writer, self.audio.stat().st_size)[1]
        moved = self.work / "held.m4a"
        original.rename(moved)
        with self.assertRaises(OSError):
            capture(self.store, self.root, Mock(side_effect=OSError("offline")), self.audio.stat().st_size)
        relocated = original.with_name("relocated.m4a")
        moved.rename(relocated)
        self.store.scan(self.root)
        self.store.reconcile(self.root, "a", "h")
        self.assertEqual(capture(self.store, self.root, self.writer, self.audio.stat().st_size), ("verified", relocated))
        self.assertEqual(self.writer.call_count, 1)

    def test_publication_disk_error_leaves_owned_validated_retry(self):
        target = "archive_store.os.rename" if os.name == "nt" else "archive_store.os.link"
        with patch(target, side_effect=PermissionError("fixture storage busy")), self.assertRaises(PermissionError):
            capture(self.store, self.root, self.writer, self.audio.stat().st_size)
        row, = self.store.list_objects(self.root)
        self.assertEqual(row["status"], "validated")
        self.assertEqual(row["error"], "PermissionError")
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.store.reconcile(self.root, "a", "h")
        self.assertEqual(capture(self.store, self.root, self.writer, self.audio.stat().st_size)[0], "verified")
        self.assertEqual(self.writer.call_count, 1)

    def test_collision_at_stage_open_does_not_remove_foreign_file(self):
        class Collision:
            path = None
            def __call__(self, stage):
                self.path = stage
                stage.write_bytes(b"unrelated")
                raise FileExistsError("exclusively opening occupied temporary name")
        conflict = Collision()
        with self.assertRaises(FileExistsError):
            capture(self.store, self.root, conflict, self.audio.stat().st_size)
        self.assertEqual(conflict.path.read_bytes(), b"unrelated")
        self.store.reconcile(self.root, "a", "h")
        self.assertEqual(conflict.path.read_bytes(), b"unrelated")

    def test_video_without_audio_is_rejected(self):
        video = self.work / "only-video.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=size=16x16:d=0.15","-c:v","mpeg4",str(video)],check=True)
        with self.assertRaises(FileValidationError):
            capture(self.store, self.root, lambda stage: stage.write_bytes(video.read_bytes()), video.stat().st_size)
        self.assertFalse(list(self.root.rglob("*.m4a")))

    def test_summary_and_browsing_never_walk_physical_archive(self):
        p = self.root / "Unidentified.m4a"
        p.write_bytes(b"untouched")
        self.store.scan(self.root)
        with patch("os.walk", side_effect=AssertionError("unbounded walk")), patch(
                "pathlib.Path.stat", side_effect=AssertionError("synchronous stat")):
            info = self.store.summary(self.root)
            self.assertEqual(info["legacy_count"], 1)
            self.assertTrue(info["last_scan"])
            self.assertEqual(self.store.list_legacy(self.root)[0]["path"], p.name)
        self.assertEqual(p.read_bytes(), b"untouched")

    def test_failed_scan_retains_prior_completed_snapshot(self):
        (self.root / "known.m4a").write_bytes(b"untouched")
        self.store.scan(self.root)
        earlier = self.store.summary(self.root)["last_scan"]
        with patch("os.walk", side_effect=OSError("fixture offline")), self.assertRaises(OSError):
            self.store.scan(self.root)
        self.assertEqual(self.store.summary(self.root)["last_scan"], earlier)
        self.assertEqual(self.store.summary(self.root)["legacy_count"], 1)

    def test_case_only_rename_on_case_insensitive_volume_is_still_owned(self):
        original = capture(self.store, self.root, self.writer, self.audio.stat().st_size)[1]
        renamed = original.with_name(original.name.upper())
        if not renamed.exists():
            self.skipTest("Fixture volume is case-sensitive")
        original.rename(renamed)
        self.store.scan(self.root)
        self.assertEqual(self.store.summary(self.root)["legacy_count"], 0)
        self.assertEqual(self.store.list_objects(self.root)[0]["destination"], str(renamed.relative_to(self.root)))

    def test_root_below_linked_parent_refused_even_if_leaf_is_regular(self):
        with patch("file_manager.is_alias", side_effect=lambda p: p == self.work):
            with self.assertRaises(ArchivePathError):
                capture(self.store, self.root, self.writer, self.audio.stat().st_size)
        self.writer.assert_not_called()

    def test_changed_source_size_survives_restart_relocation_and_retry(self):
        size = self.audio.stat().st_size
        def run(store, root, expected, write):
            return store.capture("a","h","m","changed",root,"Team",date(2024,1,1),
                                 "Test",expected,write)
        _, old = run(self.store, self.root, size, self.writer)
        with self.assertRaises(OSError):
            run(self.store,self.root,size+8,Mock(side_effect=OSError("offline")))
        self.store.scan(self.root)
        self.store.reconcile(self.root,"a","h")
        self.assertEqual(self.store.list_objects(self.root)[0]["status"], "retry")
        second = self.work / "new-root"
        copy = second / old.relative_to(self.root)
        copy.parent.mkdir(parents=True)
        copy.write_bytes(old.read_bytes())
        self.store.scan(second)
        self.store.reconcile(second,"a","h")
        entries = self.store.list_objects(second)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["status"], "retry")
        updated = self.audio.read_bytes() + bytes.fromhex("0000000866726565")
        outcome, new = run(self.store,second,size+8,lambda p: p.write_bytes(updated))
        self.assertEqual(outcome,"downloaded")
        self.assertNotEqual(copy,new)
        self.assertEqual(copy.read_bytes(), self.audio.read_bytes())
        self.assertEqual(new.read_bytes(), updated)
