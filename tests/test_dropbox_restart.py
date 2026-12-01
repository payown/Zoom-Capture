"""Terminate a disposable worker in the remote-commit window with no network access."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from archive_store import ArchiveStore
from config_manager import ConfigManager
from file_manager import FileManager


DRIVER = """
from pathlib import Path
import json, sys
sys.path.insert(0, 'tests/container')
import dropbox_fixture as f
f.REACHED = Path(sys.argv[2])
meta = json.loads(f.REACHED.read_text(encoding='utf-8')) if f.REACHED.exists() else None
f.exercise(sys.argv[1],Path(sys.argv[3]),meta)
"""


class ProviderCommitRestartTests(unittest.TestCase):
    def test_remote_write_survives_abrupt_worker_exit_and_zoom_source_is_unavailable(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            root = state / "archive"
            root.mkdir()
            cfg = ConfigManager(state / "config.json")
            cfg.ensure_config_exists()
            cfg.verify_database(bind=True)
            cfg.update_settings({"base_archive_path":str(root)})
            store = ArchiveStore(state / "zoom_capture.db")
            with patch.object(FileManager,"validate_m4a",return_value=True):
                store.capture("a","h","m","f",root,"Account",date(2026,1,1),"test",4,lambda p: p.write_bytes(b"test"))
            witness = state / "external-fixture-receipt.json"
            def args(mode):
                return [sys.executable,"-B","-c",DRIVER,mode,str(witness),str(state)]
            subprocess.run(args("pending"),cwd=project,check=True,timeout=30)
            child = subprocess.Popen(args("interrupt"),cwd=project)
            try:
                deadline = time.monotonic() + 30
                while not witness.is_file() and child.poll() is None and time.monotonic()<deadline:
                    time.sleep(.05)
                self.assertTrue(witness.is_file(),"Synthetic remote commit was not reached")
                self.assertEqual(json.loads(witness.read_text())["size"],4)
            finally:
                child.kill()
                child.wait(timeout=15)
            subprocess.run(args("recover"),cwd=project,check=True,timeout=30)
            subprocess.run(args("restored"),cwd=project,check=True,timeout=30)
