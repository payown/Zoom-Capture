"""Offline acceptance-report privacy, set comparison and independent media decoding."""
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from tools.compare_staging_manifest import compare


class StagingManifestTests(unittest.TestCase):
    def test_known_tone_and_missing_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            media = root / "fixture.m4a"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=duration=0.1",
                            "-c:a","aac",str(media)],check=True)
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            size = media.stat().st_size
            data = {"accounts":{"A":"local-id"},"files":[{"account":"A","host":"private-host",
                    "meeting":"private-occurrence","file":"private-file","size":size,"ready":True,"sha256":digest}]}
            db = root / "backup.sqlite"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE worker_runs(job_id,state,success);
                    CREATE TABLE run_files(job_id,account,host,meeting,file,outcome);
                    CREATE TABLE archive_objects(root,account_id,host_id,meeting_id,file_id,destination,size,sha256,status);
                    INSERT INTO worker_runs VALUES('run','success',1);
                    INSERT INTO run_files VALUES('run','local-id','private-host','private-occurrence','private-file','verified');
                """)
                conn.execute("INSERT INTO archive_objects VALUES(?,?,?,?,?,?,?,?,?)",
                             (os.path.normcase(str(root)), "local-id","private-host","private-occurrence",
                              "private-file",media.name,size,digest,"verified"))
            key = b"test" * 8
            matched = compare(data,db,root,"run",key)
            self.assertTrue(matched["passed"])
            self.assertEqual(matched["source_checksums_compared"],1)
            data["files"].append(dict(data["files"][0], file="private-missing"))
            media.write_bytes(b"unplayable")
            mismatched = compare(data,db,root,"run",key)
            self.assertFalse(mismatched["passed"])
            reasons = [issue["issue"] for issue in mismatched["issues"]]
            self.assertIn("missing discovery", reasons)
            self.assertIn("receipt checksum mismatch", reasons)
            self.assertIn("cannot decode nonempty audio through end of file", reasons)
            self.assertNotIn("private-", json.dumps(mismatched))
