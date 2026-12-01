"""Restore a witnessed installation onto fresh physical directories at its original mount path."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from archive_store import ArchiveStore
from config_manager import ConfigManager
from container_runtime import bind_archive
from docker_snapshot import INCOMPLETE, LOCK, TREES, run
from filelock import FileLock, Timeout


class DockerSnapshotTests(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.data, self.backups = work / "data", work / "backup"
        self.backups.mkdir(mode=0o700)
        self.snapshot = self.backups / "copy"
        self.prepare()
        self.state = self.data / "state"
        self.db = self.state / "zoom_capture.db"
        self.archive = self.data / "archive"
        self.enterContext(patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED": "1"}))
        for name in ("ZOOM_CAPTURE_ENCRYPTION_KEY", "FLASK_SECRET_KEY"):
            os.environ.pop(name, None)
        app = create_app(config_path=self.state / "config.json", db_path=self.db, testing=True)
        cfg = app.extensions["config_manager"]
        cfg.add_account("Fixture", "tenant", "app", "synthetic", host_mode="selected", host_ids=["host"])
        import json
        bind_archive(json.loads(cfg.config_path.read_text())["installation_id"], self.archive)
        app.extensions["scheduler_service"].shutdown()
        app.extensions["stats_manager"].close()
        (self.archive / "private.part").write_bytes(b"unverified private fixture")
        ArchiveStore(self.db).scan(self.archive)

    def prepare(self):
        self.data.mkdir(mode=0o700)
        for name in TREES:
            (self.data / name).mkdir(mode=0o700)

    def test_snapshot_restore_and_witnessed_root_change(self):
        digest = run("create", self.data, self.snapshot)
        run("verify", self.data, self.snapshot, digest)
        with self.assertRaisesRegex(ValueError, "empty"):
            run("restore", self.data, self.snapshot, digest)
        self.data.rename(self.data.with_name("previous"))
        self.prepare()
        run("restore", self.data, self.snapshot, digest)
        ArchiveStore(self.db).recover_archive(self.archive)
        self.assertEqual((self.archive / "private.part").read_bytes(), b"unverified private fixture")
        self.assertEqual(ConfigManager(self.state / "config.json").get_accounts()[0]["client_secret"], "synthetic")
        self.assertFalse((self.state / INCOMPLETE).exists())

    def test_wrong_key_and_tampered_snapshot(self):
        digest = run("create", self.data, self.snapshot)
        (self.snapshot / "archive/private.part").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Contents"):
            run("verify", self.data, self.snapshot, digest)
        from cryptography.fernet import Fernet
        (self.state / ".zoom-capture-secrets/credentials.key").write_bytes(Fernet.generate_key())
        with self.assertRaisesRegex(ValueError, "decrypt"):
            run("create", self.data, self.backups / "mixed")

    def test_live_writer_and_incomplete_copy_refused(self):
        with FileLock(str(self.state / LOCK), timeout=0), self.assertRaises(Timeout):
            run("create", self.data, self.snapshot)

    def test_mismatched_archive_cannot_be_sealed(self):
        (self.archive / ".zoom-capture-installation").write_text("different")
        with self.assertRaisesRegex(ValueError, "different installations"):
            run("create", self.data, self.snapshot)
        self.assertFalse((self.snapshot / "zoom-capture-snapshot.json").exists())
        (self.state / INCOMPLETE).touch()
        with self.assertRaisesRegex(ValueError, "Incomplete restore"):
            run("create", self.data, self.snapshot)
