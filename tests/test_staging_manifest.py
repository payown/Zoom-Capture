"""Offline acceptance-report privacy, set comparison and independent media decoding."""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from tools.compare_staging_manifest import audio_decodes, clean_media_report, compare


class StagingManifestTests(unittest.TestCase):
    def test_known_tone_and_missing_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "archive"
            root.mkdir()
            media = root / "fixture.m4a"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=duration=0.1",
                            "-c:a","aac",str(media)],check=True)
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            size = media.stat().st_size
            data = {"accounts":{"A":"local-id"},"files":[{"account":"A","host":"private-host",
                    "meeting":"private-occurrence","file":"private-file","size":size,"ready":True,"sha256":digest}]}
            db = root.parent / "backup.sqlite"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE worker_runs(job_id,state,success);
                    CREATE TABLE run_files(job_id,account,host,meeting,file,outcome);
                    CREATE TABLE archive_roots(root,device,inode);
                    CREATE TABLE archive_objects(root,account_id,host_id,meeting_id,file_id,destination,size,sha256,status);
                    INSERT INTO worker_runs VALUES('run','success',1);
                    INSERT INTO run_files VALUES('run','local-id','private-host','private-occurrence','private-file','verified');
                """)
                conn.execute("INSERT INTO archive_objects VALUES(?,?,?,?,?,?,?,?,?)",
                             (os.path.normcase(str(root)), "local-id","private-host","private-occurrence",
                              "private-file",media.name,size,digest,"verified"))
                info = root.stat()
                conn.execute("INSERT INTO archive_roots VALUES(?,?,?)",
                             (os.path.normcase(str(root)),str(info.st_dev),str(info.st_ino)))
            key = b"test" * 8
            matched = compare(data,db,root,"run",key)
            self.assertTrue(matched["passed"])
            self.assertEqual(matched["source_checksums_compared"],1)
            with self.subTest("independent reference missing"):
                unsupported = {**data, "files":[{**data["files"][0], "sha256":None, "size":None}]}
                result = compare(unsupported,db,root,"run",key)
                self.assertFalse(result["passed"])
                self.assertIn("independent completeness evidence unavailable", [i["issue"] for i in result["issues"]])
            with self.subTest("one unlisted physical owner"):
                duplicate = root / "unlisted.m4a"
                os.link(media,duplicate)
                try:
                    result = compare(data,db,root,"run",key)
                    self.assertFalse(result["passed"])
                    self.assertIn("physical file has additional links", [i["issue"] for i in result["issues"]])
                finally:
                    duplicate.unlink()
            with self.subTest("different storage mounted at the same name"):
                retained = root.with_name("retained")
                root.rename(retained)
                root.mkdir()
                try:
                    shutil.copyfile(retained / media.name,media)
                    with self.assertRaisesRegex(ValueError,"storage identity"):
                        compare(data,db,root,"run",key)
                finally:
                    media.unlink()
                    root.rmdir()
                    retained.rename(root)
            data["files"].append(dict(data["files"][0], file="private-missing"))
            media.write_bytes(b"unplayable")
            mismatched = compare(data,db,root,"run",key)
            self.assertFalse(mismatched["passed"])
            reasons = [issue["issue"] for issue in mismatched["issues"]]
            self.assertIn("missing discovery", reasons)
            self.assertIn("receipt checksum mismatch", reasons)
            self.assertIn("cannot decode nonempty audio through end of file", reasons)
            self.assertNotIn("private-", json.dumps(mismatched))

    def test_damage_to_a_secondary_audio_track_fails_comparison(self):
        with tempfile.TemporaryDirectory() as folder:
            media = Path(folder) / "two-tracks.m4a"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=0.5",
                "-f","lavfi","-i","sine=frequency=880:duration=0.5","-map","0:a","-map","1:a","-c:a","aac",str(media)],check=True)
            self.assertTrue(audio_decodes(media))
            packets = subprocess.run(["ffprobe","-v","error","-select_streams","a:1","-show_packets",
                "-show_entries","packet=pos,size","-of","json",str(media)],capture_output=True,check=True)
            packet = json.loads(packets.stdout)["packets"][2]
            with media.open("r+b") as stream:
                stream.seek(int(packet["pos"]))
                stream.write(bytes([255]) * int(packet["size"]))
            self.assertFalse(audio_decodes(media))

    def test_short_silent_and_sparse_audio_with_real_edit_lists(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, source, filters in (
                ("short", "sine=duration=0.004", []),
                ("silence", "anullsrc=r=48000:cl=mono:d=0.5", []),
                ("gapped", "sine=duration=1", ["-af", "aselect='lt(t,0.2)+gt(t,0.7)'"]),
            ):
                with self.subTest(name=name):
                    path = Path(folder) / (name + ".m4a")
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                    source, *filters, "-use_editlist", "1", "-c:a", "aac", str(path)], check=True)
                    self.assertTrue(audio_decodes(path))
                    if name == "gapped":
                        metadata = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_packets", "-show_entries", "packet=duration_time", "-of", "json", str(path)])
                        self.assertGreater(max(float(p["duration_time"]) for p in json.loads(metadata)["packets"]), 0.4)

    def test_decoder_reports_require_clean_stderr_and_bounded_stdout(self):
        python = [sys.executable, "-I", "-B", "-c"]
        self.assertEqual(clean_media_report(python + ["print('ok',end='')"], 2), b"ok")
        for script in ("import sys; print('ok',end=''); sys.stderr.write('decoder reported an error')",
                       "import sys; sys.stdout.buffer.write(b'x' * 1000000)",
                       "import sys; sys.stderr.buffer.write(b'x' * 1000000)"):
            self.assertEqual(clean_media_report(python + [script], 2), b"")
