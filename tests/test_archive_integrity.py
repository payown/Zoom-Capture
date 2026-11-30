"""Ordinary file ownership, provider evidence and real interrupted SQLite transitions."""
import os
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from archive_store import ArchiveStore
from file_manager import ArchivePathError, FileManager, FileValidationError, checksum, decoded_audio_present


def capture(store, root, file_id, expected, write):
    return store.capture("account", "host", "meeting", file_id, root, "Team",
                         date(2026, 1, 2), "Synthetic", expected, write)


def crash(work, boundary, *, offline=False):
    audio = work / "reference.m4a"
    store = ArchiveStore(work / "ledger.db")
    def stop(phase):
        if phase == boundary:
            os._exit(41)
    store._boundary = stop
    def download(path):
        if offline:
            raise AssertionError("The fixture source has been removed.")
        path.write_bytes(audio.read_bytes())
    capture(store, work / "archive", "candidate", None if offline else audio.stat().st_size, download)


class IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.audio = samples / "reference.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=duration=2", "-c:a", "aac", "-movflags",
                        "+empty_moov+default_base_moof+frag_keyframe", "-frag_duration",
                        "250000", str(cls.audio)], check=True)
        cls.data = cls.audio.read_bytes()
        cursor = 0
        starts = []
        while cursor < len(cls.data):
            if cls.data[cursor+4:cursor+8] == b"moof":
                starts.append(cursor)
            cursor += int.from_bytes(cls.data[cursor:cursor+4], "big")
        cls.short = cls.data[:starts[1]]

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.work / "archive"
        self.root.mkdir()
        self.db = self.work / "ledger.db"
        self.store = ArchiveStore(self.db)
        self.offline = Mock(side_effect=AssertionError("Remote is unavailable"))

    def reconcile(self, root=None):
        self.store = ArchiveStore(self.db)
        self.store.reconcile(root or self.root, "account", "host")

    def test_size_evidence_and_playable_prefix(self):
        for key, media in (("prefix", self.short), ("full", self.data)):
            with self.assertRaises(FileValidationError):
                capture(self.store, self.root, key, None, lambda p: p.write_bytes(media))
            self.reconcile()
            with self.assertRaises(FileValidationError):
                capture(self.store, self.root, key, None, self.offline)
            self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.assertEqual(len(list(self.root.rglob("*.part"))), 2)
        mode, path = capture(self.store, self.root, "full", len(self.data), self.offline)
        self.assertEqual(mode, "verified")
        self.assertEqual(path.read_bytes(), self.data)
        _, full = capture(self.store, self.root, "prefix", len(self.data), lambda p: p.write_bytes(self.data))
        self.assertEqual(full.read_bytes(), self.data)
        _, short = capture(self.store, self.root, "short-on-purpose", len(self.short),
                           lambda p: p.write_bytes(self.short))
        self.assertEqual(short.read_bytes(), self.short)
        self.offline.assert_not_called()

    def test_repeated_process_death_and_failed_db_write(self):
        previous, old = capture(self.store, self.root, "old", len(self.short),
                                lambda p: p.write_bytes(self.short))
        self.assertEqual(previous, "downloaded")
        old_hash = checksum(old)
        (self.work / "reference.m4a").write_bytes(self.data)
        for phase in ("transfer_complete", "synced", "decoded", "hashed", "before_validation_commit",
                      "before_validation_commit", "validated", "published", "verified", "verified",
                      "before_cleanup", "stage_released", "stage_released", "cleanup_committed"):
            first_transfer = phase == "transfer_complete"
            result = subprocess.run([sys.executable, "-I", "-B", __file__, "crash" if first_transfer else "offline",
                                     str(self.work), phase], timeout=30)
            self.assertEqual(result.returncode, 41, phase)
            if first_transfer:
                (self.work / "reference.m4a").unlink()
            self.assertEqual(checksum(old), old_hash)
        self.store = ArchiveStore(self.db)
        self.assertEqual(self.store.recover_archive(self.root)["total_files"], 2)
        _, new = capture(self.store, self.root, "candidate", len(self.data), self.offline)
        self.assertEqual(new.read_bytes(), self.data)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TRIGGER stop_validation BEFORE UPDATE ON archive_objects
                WHEN new.status='validated' BEGIN SELECT RAISE(ABORT,'fixture interrupted'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            capture(self.store, self.root, "db-interruption", len(self.data), lambda p: p.write_bytes(self.data))
        self.assertEqual(next(self.root.rglob("*.part")).read_bytes(), self.data)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER stop_validation")
        self.reconcile()
        self.assertEqual(capture(self.store, self.root, "db-interruption", len(self.data), self.offline)[0],
                         "verified")
        self.assertEqual(checksum(old), old_hash)

    def test_late_restored_file_and_validated_stage_reconcile_without_source(self):
        _, prior = capture(self.store, self.root, "old", len(self.short), lambda p: p.write_bytes(self.short))
        (self.work / "reference.m4a").write_bytes(self.data)
        result = subprocess.run([sys.executable, "-I", "-B", __file__, "crash", str(self.work),
                                 "validated"], timeout=30)
        self.assertEqual(result.returncode, 41)
        target = self.work / "restored"
        target.mkdir()
        self.reconcile(target)
        shutil.copytree(self.root, target, dirs_exist_ok=True)
        self.store.scan(target)
        self.reconcile(target)
        self.reconcile(target)
        states = {r["file_id"]: r["status"] for r in self.store.list_objects(target)}
        self.assertEqual(states, {"old": "verified", "candidate": "verified"})
        self.assertEqual(checksum(prior), checksum(target / prior.relative_to(self.root)))
        self.assertFalse(list(target.rglob("*.part")))

    def test_last_local_write_error_recovers_without_provider(self):
        def interrupted_close(stage):
            stage.write_bytes(self.data)
            raise OSError("Fixture failure after local write")
        with self.assertRaises(OSError):
            capture(self.store, self.root, "last-write", len(self.data), interrupted_close)
        self.assertEqual(self.store.recover_archive(self.root)["total_files"], 1)
        _, path = capture(self.store, self.root, "last-write", len(self.data), self.offline)
        self.assertEqual(path.read_bytes(), self.data)

    def test_scan_reports_removed_changed_and_orphaned_files(self):
        _, a = capture(self.store, self.root, "moved", len(self.data), lambda p: p.write_bytes(self.data))
        _, b = capture(self.store, self.root, "changed", len(self.data), lambda p: p.write_bytes(self.data))
        a.rename(self.work / "moved.m4a")
        b.write_bytes(bytes(len(self.data)))
        orphan = self.root / (".zc-" + "1" * 20 + "-" + "2" * 32 + ".part")
        orphan.write_bytes(self.short)
        self.store.scan(self.root)
        stats = self.store.summary(self.root)
        self.assertEqual((stats["physical_count"], stats["total_files"]), (1, 0))
        self.assertIn(orphan.name, [c["path"] for c in self.store.list_recovery(self.root)])
        self.assertEqual(orphan.read_bytes(), self.short)
        self.assertTrue(all(r["error"] for r in self.store.list_objects(self.root)))

    def test_migration_with_old_unknown_size_receipt_preserves_then_revalidates(self):
        _, path = capture(self.store, self.root, "earlier", len(self.data),
                          lambda p: p.write_bytes(self.data))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE archive_objects SET expected_size=NULL WHERE file_id='earlier'")
            db.execute("ALTER TABLE archive_objects DROP COLUMN stage_directory")
            db.execute("DELETE FROM archive_schema WHERE version=2")
        self.reconcile()
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.assertEqual(path.read_bytes(), self.data)
        with self.assertRaises(FileValidationError):
            capture(self.store, self.root, "earlier", None, self.offline)
        self.assertEqual(capture(self.store, self.root, "earlier", len(self.data), self.offline),
                         ("verified", path))

    def test_conflicting_source_evidence_never_falls_back_to_stale_size(self):
        _, path = capture(self.store, self.root, "changed", len(self.data), lambda p: p.write_bytes(self.data))
        self.assertEqual(capture(self.store, self.root, "changed", 0, self.offline), ("verified", path))
        self.store.invalidate_evidence("account", "host", "meeting", "changed")
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        with self.assertRaises(FileValidationError):
            capture(self.store, self.root, "changed", None, self.offline)
        self.assertEqual(path.read_bytes(), self.data)
        self.assertEqual(capture(self.store, self.root, "changed", len(self.data), self.offline),
                         ("verified", path))

    def test_streamhash_versions_require_samples_from_every_mapped_track(self):
        import hashlib
        full = hashlib.sha256(b"decoded samples").hexdigest().encode("ascii")
        empty = hashlib.sha256(b"").hexdigest().encode("ascii")
        v1 = b"0,a,SHA256=" + full + b"\n1,a,SHA256=" + full
        headers = b"#format: stream checksums\n#version: 2\n#hash: SHA256\n#media_type 0: audio\n#media_type 1: audio\n"
        rows = b"0,        28, " + full + b"\n1,        28, " + full
        self.assertTrue(decoded_audio_present(v1))
        self.assertTrue(decoded_audio_present(headers + rows))
        for bad in (v1[:-64] + empty, headers + rows[:-64] + empty, headers + rows.splitlines()[0],
                    headers + rows.replace(b"1,        28", b"1,         0"), v1.replace(b"1,a", b"0,a")):
            self.assertFalse(decoded_audio_present(bad))

    def test_decoder_checks_the_second_audio_track(self):
        self.check_damaged_track(330, 550, 0.2, 1)

    def test_decoder_rejects_the_secondary_packet_that_ffmpeg_6_logs_only(self):
        self.check_damaged_track(440, 880, 0.5, 2)

    def check_damaged_track(self, first_tone, second_tone, duration, packet_index):
        multi = self.damaged_track(first_tone, second_tone, duration, packet_index)
        with self.assertRaises(FileValidationError):
            capture(self.store, self.root, "damaged", multi.stat().st_size, lambda stage: shutil.copyfile(multi, stage))
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        retained, = self.store.list_recovery(self.root)
        self.assertEqual(checksum(self.root / retained["path"]), checksum(multi))

    def damaged_track(self, first_tone, second_tone, duration, packet_index):
        multi = self.work / "two-tracks.m4a"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={first_tone}:duration={duration}",
                        "-f", "lavfi", "-i", f"sine=frequency={second_tone}:duration={duration}", "-map", "0:a", "-map", "1:a",
                        "-c:a", "aac", str(multi)], check=True)
        self.assertTrue(FileManager(self.root).validate_m4a(multi))
        result = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:1", "-show_packets",
                                          "-show_entries", "packet=pos,size", "-of", "json", str(multi)])
        packet = json.loads(result)["packets"][packet_index]
        with multi.open("rb+") as stream:
            stream.seek(int(packet["pos"]))
            stream.write(b"\xff" * int(packet["size"]))
        return multi

    def test_schema_three_upgrade_rechecks_verified_validated_and_published_bytes(self):
        damaged = self.damaged_track(440, 880, 0.5, 2).read_bytes()
        locations = {}
        # Seed real positions on disk and matching SHA-256 receipts produced by
        # an earlier validator that accepted the damaged secondary track.
        for state in ("verified", "validated", "published"):
            for name, data in (("intact", self.data), ("damaged", damaged)):
                fid = name + "-" + state
                def write(stage):
                    stage.write_bytes(data)
                    locations[fid] = stage
                def stop(phase):
                    if state != "verified" and phase == state:
                        raise InterruptedError("Fixture shutdown")
                with patch.object(FileManager, "validate_m4a", return_value=True), patch.object(self.store, "_boundary", stop):
                    if state == "verified":
                        _, locations[fid] = capture(self.store, self.root, fid, len(data), write)
                    else:
                        with self.assertRaises(InterruptedError):
                            capture(self.store, self.root, fid, len(data), write)
                        if state == "published":
                            key = self.store._identity_key(("account", "host", "meeting", fid))
                            locations[fid] = self.root / self.store._row(self.root, key)["destination"]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM archive_schema WHERE version=4")
        closed = ArchiveStore(self.db)
        self.assertEqual(closed.summary(self.root)["total_files"], 0)
        self.assertEqual(closed.scan(self.root), 4)
        self.assertEqual(closed.summary(self.root)["total_files"], 1)
        self.assertEqual(closed.recover_archive(self.root)["total_files"], 3)
        self.assertEqual({r["file_id"] for r in closed.list_objects(self.root) if r["status"] == "verified"},
                         {"intact-verified", "intact-validated", "intact-published"})
        for state in ("verified", "validated", "published"):
            self.assertEqual(locations["damaged-" + state].read_bytes(), damaged)
        self.assertIn(str(locations["damaged-validated"].relative_to(self.root)),
                      [row["path"] for row in closed.list_recovery(self.root)])
        reopened = ArchiveStore(self.db)
        with patch.object(FileManager, "validate_m4a", side_effect=AssertionError("Unexpected repeat decode")):
            self.assertEqual(reopened.summary(self.root)["total_files"], 3)
            for state in ("verified", "validated", "published"):
                outcome, path = capture(reopened, self.root, "intact-" + state, len(self.data), self.offline)
                self.assertEqual((outcome, path.read_bytes()), ("verified", self.data))

    def test_error_output_larger_than_a_pipe_rejects_an_otherwise_successful_decode(self):
        native_run = subprocess.run
        def report_error(command, **options):
            child = ("import sys\nfor _ in range(128):\n"
                     " sys.stderr.buffer.write(b'private-diagnostic' * 4096)\n"
                     "print('0,a,SHA256=' + 'a'*64)")
            options["timeout"] = 15
            return native_run([sys.executable, "-I", "-c", child], **options)
        with patch("file_manager.subprocess.run", side_effect=report_error), self.assertRaises(FileValidationError) as error:
            FileManager(self.root).validate_m4a(self.audio)
        self.assertNotIn("private-diagnostic", str(error.exception))

    def test_schema_three_upgrade_direct_capture_finishes_interrupted_verified_commit(self):
        def interrupt(phase):
            if phase == "verified":
                raise InterruptedError("Fixture stop before private-stage cleanup")
        with patch.object(self.store, "_boundary", interrupt), self.assertRaises(InterruptedError):
            capture(self.store, self.root, "interrupted", len(self.data), lambda p: p.write_bytes(self.data))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM archive_schema WHERE version=4")
        upgraded = ArchiveStore(self.db)
        self.assertEqual(upgraded.summary(self.root)["total_files"], 0)
        outcome, path = capture(upgraded, self.root, "interrupted", len(self.data), self.offline)
        self.assertEqual((outcome, path.read_bytes()), ("verified", self.data))
        self.assertFalse(list(self.root.rglob("*.part")))
        self.offline.assert_not_called()

    def test_dedicated_physical_root_binding_and_paired_copy(self):
        self.assertEqual(self.store.summary(self.root)["total_files"], 0)
        self.assertEqual(list(self.root.iterdir()), [])
        _, original = capture(self.store, self.root, "bound", len(self.data), lambda p: p.write_bytes(self.data))
        other = ArchiveStore(self.work / "other.db")
        with self.assertRaisesRegex(ArchivePathError, "different state"):
            other.recover_archive(self.root)
        # A copied ledger at another location also cannot target the first live archive.
        shutil.copyfile(self.db, self.work / "cloned.db")
        cloned = ArchiveStore(self.work / "cloned.db")
        with self.assertRaisesRegex(ArchivePathError, "different state"):
            cloned.scan(self.root)
        copied = self.work / "copied-archive"
        shutil.copytree(self.root, copied)
        self.assertEqual(cloned.recover_archive(copied)["total_files"], 1)
        self.assertEqual(original.read_bytes(), self.data)
        marker, = self.root.glob(".zoom-capture-owner-*")
        marker.write_bytes(b"")
        with self.assertRaisesRegex(ArchivePathError, "incomplete"):
            self.store.scan(self.root)
        self.assertEqual(marker.read_bytes(), b"")
        self.assertEqual(original.read_bytes(), self.data)

    def test_segment_date_filter_preserves_observed_instants_and_older_rows(self):
        from discovery_state import DiscoveryState
        from stats_manager import StatsManager
        discovery = DiscoveryState(StatsManager(self.db))
        for key in ("new", "older"):
            capture(self.store, self.root, key, len(self.data), lambda p: p.write_bytes(self.data))
        discovery.discovered(("account", "host", "meeting", "new"), date(2026,1,2), date(2026,1,3),
                             "run", "2026-01-02T23:58:00+00:00", "2026-01-03T00:04:00+00:00")
        new, = self.store.list_objects(self.root, segment_day="2026-01-03")
        self.assertEqual((new["file_id"],new["meeting_start"],new["segment_start"]),
                         ("new","2026-01-02T23:58:00+00:00","2026-01-03T00:04:00+00:00"))
        old, = self.store.list_objects(self.root, segment_day="2026-01-02")
        self.assertEqual((old["file_id"],old["segment_start"]), ("older", None))

    def test_hardlinked_restored_names_do_not_become_verified(self):
        _, a = capture(self.store, self.root, "one", len(self.data), lambda p: p.write_bytes(self.data))
        _, b = capture(self.store, self.root, "two", len(self.data), lambda p: p.write_bytes(self.data))
        target = self.work / "deduplicated"
        first, second = [target / path.relative_to(self.root) for path in (a, b)]
        first.parent.mkdir(parents=True)
        shutil.copyfile(a, first)
        try:
            os.link(first, second)
        except PermissionError:
            self.skipTest("Fixture volume denies hard links")
        self.store.scan(target)
        self.reconcile(target)
        self.assertEqual(self.store.summary(target)["total_files"], 0)
        self.assertTrue(all("link" in r["error"].lower() for r in self.store.list_objects(target)))
        self.assertEqual(first.read_bytes(), self.data)
        self.assertTrue(first.samefile(second))

    def test_replaced_attempt_directory_keeps_its_unowned_link(self):
        _, published = capture(self.store, self.root, "one", len(self.data), lambda p: p.write_bytes(self.data))
        key = self.store._identity_key(("account", "host", "meeting", "one"))
        name = ".zc-" + key[:20] + "-" + "1" * 32
        private = published.parent / name / (name + ".part")
        private.parent.mkdir()
        try:
            os.link(published, private)
        except PermissionError:
            self.skipTest("Fixture volume denies hard links")
        self.store._update(self.root, key, stage=str(private.relative_to(self.root)),
                           stage_inode=str(published.stat().st_ino), stage_directory="different directory")
        self.assertEqual(self.store.recover_archive(self.root)["total_files"], 0)
        self.assertTrue(private.samefile(published))
        self.assertEqual(private.read_bytes(), self.data)

    def test_case_alias_cannot_verify_a_second_physical_owner(self):
        _, first = capture(self.store, self.root, "case-one", len(self.data), lambda p: p.write_bytes(self.data))
        capture(self.store, self.root, "case-two", len(self.data), lambda p: p.write_bytes(self.data))
        upper = first.with_name(first.name.upper())
        if not upper.exists():
            self.skipTest("Fixture volume distinguishes these case variants")
        # Model receipts originally made on a case-sensitive volume, then restored
        # to a filesystem on which the two recorded spellings refer to one file.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""UPDATE archive_verified SET destination=? WHERE object_key=(
                SELECT object_key FROM archive_objects WHERE file_id='case-two')""",
                       (str(upper.relative_to(self.root)),))
        target = self.work / "folded"
        restored = target / first.relative_to(self.root)
        restored.parent.mkdir(parents=True)
        shutil.copyfile(first, restored)
        self.reconcile(target)
        self.assertEqual(self.store.summary(target)["total_files"], 1)
        self.assertTrue(any("physical file" in (r["error"] or "") for r in self.store.list_objects(target)))
        self.assertEqual(restored.read_bytes(), self.data)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("crash", "offline"):
        crash(Path(sys.argv[2]), sys.argv[3], offline=sys.argv[1] == "offline")
    else:
        unittest.main()
