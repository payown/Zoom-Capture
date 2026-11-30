"""Offline characterization of archive recovery, interop and migration on synthetic data.

Run from the checkout with the candidate interpreter and FFmpeg tools on PATH.
Each case uses its own disposable directory.
"""
import errno
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from archive_store import ArchiveStore
from config_manager import ConfigManager
from file_manager import FileManager, FileValidationError
from stats_manager import StatsManager


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture(store, root, file, writer, expected=None):
    return store.capture("fixture-account", "fixture-host", "fixture-occurrence", file,
                         root, "Fixture", date(2024, 3, 1), "Synthetic tone", expected, writer)


def crash_child(folder, phase):
    folder = Path(folder)
    store = ArchiveStore(folder / "ledger.db")
    original_update = store._update

    def before_commit(*args, **kwargs):
        if phase == "before-validated-commit" and kwargs.get("status") == "validated":
            os._exit(41)
        return original_update(*args, **kwargs)

    def at_committed_boundary(actual):
        if actual == phase:
            os._exit(41)

    store._boundary = at_committed_boundary
    store._update = before_commit
    source = folder / "source.m4a"
    capture(store, folder / "archive", "candidate",
            lambda path: path.write_bytes(source.read_bytes()), expected=source.stat().st_size)


class Preservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.source = Path(cls.temp.name) / "reference.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", "-c:a", "aac",
                        "-movflags", "+empty_moov+default_base_moof+frag_keyframe",
                        "-frag_duration", "250000", str(cls.source)], check=True)
        cls.media = cls.source.read_bytes()
        cls.sha = digest(cls.source)
        separate = Path(cls.temp.name) / "pre-existing.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=880:duration=1", "-c:a", "aac", str(separate)], check=True)
        cls.prior_media = separate.read_bytes()
        cls.prior_sha = digest(separate)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.work / "archive"
        self.root.mkdir()
        self.database = self.work / "ledger.db"
        self.store = ArchiveStore(self.database)
        self.reference = self.work / "source.m4a"
        self.reference.write_bytes(self.media)
        self.prior = capture(self.store, self.root, "prior",
                             lambda p: p.write_bytes(self.prior_media))[1]

    def end_child(self, phase):
        result = subprocess.run([sys.executable, "-I", "-B", __file__, "--crash",
                                 str(self.work), phase], timeout=35)
        self.assertEqual(result.returncode, 41)
        self.assertEqual(digest(self.prior), self.prior_sha)

    def reconcile(self, root):
        self.store = ArchiveStore(self.database)
        self.store.reconcile(root, "fixture-account", "fixture-host")

    def test_repeated_exits_across_committed_boundaries(self):
        for phase in ("writing", "writing", "validated", "published", "verified", "verified"):
            self.end_child(phase)
        self.reconcile(self.root)
        self.assertCountEqual([digest(p) for p in self.root.rglob("*.m4a")],
                              [self.sha, self.prior_sha])
        self.assertEqual(list(self.root.rglob("*.part")), [])
        self.assertEqual(self.store.summary(self.root)["total_files"], 2)

    def test_synced_complete_stage_retired_on_restart_without_provider(self):
        self.end_child("before-validated-commit")
        stage, = self.root.rglob("*.part")
        self.assertEqual(digest(stage), self.sha)
        self.reconcile(self.root)
        self.assertFalse(stage.exists())
        self.assertEqual(self.store.summary(self.root)["total_files"], 1)
        def offline(_):
            raise OSError("Synthetic source unavailable")
        with self.assertRaises(OSError):
            capture(self.store, self.root, "candidate", offline)
        self.assertEqual(list(self.root.rglob("*.m4a")), [self.prior])
        self.assertEqual(digest(self.prior), self.prior_sha)
        self.assertEqual({r["file_id"]: r["status"] for r in self.store.list_objects(self.root)},
                         {"candidate": "retry", "prior": "verified"})

    def test_late_restored_copy_never_adopted(self):
        new = self.work / "relocated"
        new.mkdir()
        self.reconcile(new)
        target = new / self.prior.relative_to(self.root)
        target.parent.mkdir(parents=True)
        shutil.copyfile(self.prior, target)
        for _ in range(2):
            self.store.scan(new)
            self.reconcile(new)
        self.assertEqual(self.store.summary(new)["total_files"], 0)
        self.assertEqual(self.store.summary(new)["legacy_count"], 1)
        def retired(_):
            raise OSError("Synthetic upstream retention expired")
        with self.assertRaises(OSError):
            capture(self.store, new, "prior", retired)
        self.assertEqual(digest(target), self.prior_sha)
        self.assertEqual(digest(self.prior), self.prior_sha)

    def test_verified_copy_pending_publish_in_relocated_root(self):
        self.end_child("validated")
        new = self.work / "relocated"
        self.root.rename(new)
        stage, = new.rglob("*.part")
        for _ in range(2):
            self.store.scan(new)
            self.reconcile(new)
        rows = self.store.list_objects(new)
        self.assertEqual([(r["file_id"], r["status"]) for r in rows], [("prior", "verified")])
        self.assertEqual(digest(stage), self.sha)
        self.assertEqual(self.store.list_legacy(new), [])

    def test_decodable_prefix_accepted_without_provider_size(self):
        starts = []
        cursor = 0
        while cursor < len(self.media):
            length = int.from_bytes(self.media[cursor:cursor + 4], "big")
            self.assertGreaterEqual(length, 8)
            if self.media[cursor + 4:cursor + 8] == b"moof":
                starts.append(cursor)
            cursor += length
        self.assertGreaterEqual(len(starts), 4)
        prefix = self.media[:starts[1]]
        writer = lambda p: p.write_bytes(prefix)
        with self.assertRaises(FileValidationError):
            capture(self.store, self.root, "known-size", writer, len(self.media))
        outcome, dest = capture(self.store, self.root, "unknown-size", writer)
        self.assertEqual(outcome, "downloaded")
        def duration(path):
            return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                         "format=duration", "-of", "default=nk=1:nw=1", str(path)], text=True))
        self.assertLess(duration(dest), duration(self.reference) / 2)
        print(f"fragment prefix: {len(prefix)}/{len(self.media)} bytes; "
              f"{duration(dest):.3f}/{duration(self.reference):.3f} seconds", flush=True)
        self.assertEqual(self.store.summary(self.root)["total_files"], 2)
        self.assertEqual(digest(self.prior), self.prior_sha)

    def test_scan_after_deletion_and_before_reconciliation(self):
        self.store.scan(self.root)
        holding = self.work / "held.m4a"
        self.prior.rename(holding)
        cfg = ConfigManager(self.work / "config.json")
        cfg.update_settings({"base_archive_path": str(self.root)})
        self.assertEqual(self.database.rename(self.work / "zoom_capture.db"),
                         self.work / "zoom_capture.db")
        self.database = self.work / "zoom_capture.db"
        self.store = ArchiveStore(self.database)
        import service
        output = StringIO()
        with redirect_stdout(output):
            service.main(["--state-dir", str(self.work), "scan-archive"])
        self.assertIn("Indexed 0 archive files", output.getvalue())
        self.assertEqual(self.store.summary(self.root)["total_files"], 1)
        self.assertEqual(self.store.list_objects(self.root)[0]["status"], "verified")
        self.reconcile(self.root)
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.assertEqual(digest(holding), self.prior_sha)

    def test_restore_hardlinked_equal_content_can_verify_two_receipts(self):
        second = capture(self.store, self.root, "identical-content",
                         lambda p: p.write_bytes(self.prior_media))[1]
        self.assertFalse(self.prior.samefile(second))
        new = self.work / "relocated"
        first_restored = new / self.prior.relative_to(self.root)
        second_restored = new / second.relative_to(self.root)
        first_restored.parent.mkdir(parents=True)
        shutil.copyfile(self.prior, first_restored)
        try:
            os.link(first_restored, second_restored)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EPERM, errno.ENOTSUP):
                self.skipTest("Fixture directory denies hard links; run on intended filesystem.")
            raise
        self.store.scan(new)
        self.reconcile(new)
        self.assertTrue(first_restored.samefile(second_restored))
        self.assertEqual(self.store.summary(new)["total_files"], 2)
        self.assertTrue(all(row["status"] == "verified" for row in self.store.list_objects(new)))

    def test_real_sql_abort_after_sync_retires_completed_bytes(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("""CREATE TRIGGER blocked_metadata BEFORE UPDATE ON archive_objects
                WHEN new.status='validated' BEGIN SELECT RAISE(ABORT,'fixture metadata write failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            capture(self.store, self.root, "db-failure", lambda p: p.write_bytes(self.media),
                    expected=len(self.media))
        self.assertEqual([p for p in self.root.rglob("*.part")], [])
        self.assertEqual([p for p in self.root.rglob("*.m4a")], [self.prior])
        self.assertEqual(digest(self.prior), self.prior_sha)
        self.assertEqual({r["file_id"]: r["status"] for r in self.store.list_objects(self.root)},
                         {"db-failure": "retry", "prior": "verified"})

    def test_sqlite_migration_interruption_preserves_closed_backup_and_original(self):
        schema = (REPO / "tests/fixtures/legacy_schema.sql").read_text()
        legacy = self.work / "old.sqlite"
        backup = self.work / "preupgrade.sqlite"
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript(schema)
            db.execute("INSERT INTO recordings(id,account_id,meeting_id) VALUES('f','a','m')")
        with closing(sqlite3.connect(legacy)) as src, closing(sqlite3.connect(backup)) as dst:
            src.backup(dst)
        runner = [sys.executable, "-I", "-B", __file__, "--interrupt-migration", str(legacy)]
        for _ in range(2):
            self.assertEqual(subprocess.run(runner, timeout=30).returncode, 43)
            with closing(sqlite3.connect(legacy)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(recordings)") if r[5]], ["id"])
                self.assertEqual(db.execute("SELECT id,account_id FROM recordings").fetchall(), [("f","a")])
        manager = StatsManager(legacy)
        for _ in range(2):
            manager.init_db()
        with manager.connection() as db:
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(recordings)") if r[5]],
                             ["id", "account_id"])
            self.assertEqual(tuple(db.execute("SELECT id,account_id FROM recordings").fetchone()), ("f","a"))
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(recordings)") if r[5]], ["id"])
        self.assertEqual(digest(self.prior), self.prior_sha)

    def test_incomplete_nullable_legacy_identity_rolls_back(self):
        schema = (REPO / "tests/fixtures/legacy_schema.sql").read_text()
        legacy = self.work / "incomplete.sqlite"
        with closing(sqlite3.connect(legacy)) as db, db:
            db.executescript(schema)
            db.execute("INSERT INTO recordings(account_id,meeting_id) VALUES('a','m')")
        for _ in range(2):
            with self.assertRaises(sqlite3.IntegrityError):
                StatsManager(legacy).init_db()
        with closing(sqlite3.connect(legacy)) as db:
            self.assertEqual(db.execute("SELECT id,account_id FROM recordings").fetchall(), [(None,"a")])
            self.assertEqual([r[1] for r in db.execute("PRAGMA table_info(recordings)") if r[5]], ["id"])
        self.assertEqual(digest(self.prior), self.prior_sha)

    def test_late_legacy_hint_conflict_unreported(self):
        manager = StatsManager(self.database)
        manager.init_db()
        cfg = ConfigManager(self.work / "config.json")
        data = cfg.load()
        hints = [{"account_id": "acct", "recording_id": "r", "file_path": p}
                 for p in ("earlier.m4a", "later.m4a")]
        cfg.save(data | {"downloaded_recordings": hints})
        with self.assertNoLogs("stats_manager", level="WARNING"):
            self.assertEqual(manager.migrate_from_config(cfg), 1)
            self.assertEqual(manager.migrate_from_config(cfg), 0)
        with manager.connection() as db:
            self.assertEqual(db.execute("SELECT file_path FROM recordings").fetchone()[0],
                             "earlier.m4a")
        self.assertEqual(cfg.load()["downloaded_recordings"], hints)

    def test_statistics_collapse_occurrences_sharing_file_id(self):
        manager = StatsManager(self.database)
        manager.init_db()
        for mid in ("first-occurrence", "second-occurrence"):
            manager.record_meeting_data({"uuid": mid, "start_time": "2024-03-01T10:00:00Z",
                                         "duration": 30, "recording_files": [
                                             {"id": "shared", "file_type": "M4A"}]}, "acct")
            self.store.capture("acct", "host", mid, "shared", self.root, "Fixture",
                               date(2024, 3, 1), mid, len(self.media),
                               lambda p: p.write_bytes(self.media))
        manager.sync_archive_status(self.root)
        self.assertEqual(self.store.summary(self.root)["total_files"], 3)
        self.assertEqual(manager.get_summary()["total_meetings"], 1)
        self.assertEqual(manager.get_summary()["total_downloaded"], 1)

    def test_transfer_consumes_all_chunks_despite_known_size(self):
        from zoom_api import ZoomClient
        observed_sizes = []
        def supplied_chunks(chunk_size):
            for part in (b"A" * 64, b"B" * 64, b"C" * 64):
                observed_sizes.append(len(part))
                yield part
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 200
        response.headers = {"Content-Length": "192"}
        response.iter_content.side_effect = supplied_chunks
        client = ZoomClient("synthetic", "synthetic", "synthetic")
        self.addCleanup(client.close)
        def write(stage):
            client.download_recording("https://zoom.us/rec/fixture", stage, 32)
            self.assertEqual(stage.stat().st_size, 192)
        with patch.object(client, "authenticate", return_value="fixture"), patch.object(
                client._session, "get", return_value=response), self.assertRaises(FileValidationError):
            capture(self.store, self.root, "grew", write, expected=32)
        self.assertEqual(observed_sizes, [64, 64, 64])
        self.assertEqual(digest(self.prior), self.prior_sha)

    def test_decode_sample_cost(self):
        audio = self.work / "longer.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=300", "-c:a", "aac", str(audio)], check=True)
        before = time.perf_counter()
        self.assertTrue(FileManager(self.root).validate_m4a(audio))
        elapsed = time.perf_counter() - before
        print(f"decode sample: 300 seconds mono AAC, {audio.stat().st_size} bytes, "
              f"{elapsed:.3f} seconds wall", flush=True)

    def test_descriptor_survives_three_transfer_failure_boundaries(self):
        import requests
        from zoom_api import ZoomAPIError, ZoomClient
        client = ZoomClient("synthetic", "synthetic", "synthetic")
        self.addCleanup(client.close)
        stage = self.work / (".zc-" + "0" * 20 + "-" + "1" * 32 + ".part")
        sentinel = self.work / "open-fixture"
        with sentinel.open("xb") as unrelated, patch.object(client, "authenticate", return_value="fixture"):
            for step in ("before-open", "mid-stream", "after-close"):
                response = MagicMock()
                response.__enter__.return_value = response
                response.status_code = 404 if step == "before-open" else 200
                if step == "mid-stream":
                    response.iter_content.side_effect = requests.ConnectionError("fixture offline")
                if step == "after-close":
                    response.iter_content.return_value = [b"123"]
                    response.__exit__.side_effect = requests.ConnectionError("fixture offline")
                with patch.object(client._session, "get", return_value=response), self.assertRaises(ZoomAPIError):
                    client.download_recording("https://zoom.us/rec/fixture", stage)
                stage.unlink(missing_ok=True)
                unrelated.write(b"1")
                unrelated.flush()
        self.assertEqual(sentinel.read_bytes(), b"111")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--crash":
        crash_child(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "--interrupt-migration":
        connect = sqlite3.connect
        def trace_db(*args, **kwargs):
            db = connect(*args, **kwargs)
            def interrupt(sql):
                if sql.startswith("DROP TABLE recordings_before_account_key"):
                    os._exit(43)
            db.set_trace_callback(interrupt)
            return db
        with patch.object(sqlite3, "connect", trace_db):
            StatsManager(Path(sys.argv[2])).init_db()
    else:
        unittest.main(verbosity=2)
