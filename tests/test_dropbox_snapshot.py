"""Witness and restore local and cloud-only recording receipts with disposable providers."""
from datetime import date
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from archive_store import ArchiveStore
from config_manager import ConfigManager
from container_runtime import bind_archive
from docker_snapshot import TREES, run
from dropbox_archive import DropboxArchive
from file_manager import FileManager
from test_dropbox_archive import Remote
from worker_runtime import RunLedger


class DropboxSnapshotTests(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.mount = work / "data"
        self.backup = work / "backups" / "snapshot"
        self.backup.parent.mkdir(mode=0o700)
        self.prepare()
        self.state = self.mount / "state"
        self.archive = self.mount / "archive"
        self.database = self.state / "zoom_capture.db"
        self.enterContext(patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED":"1"}))
        for key in ("ZOOM_CAPTURE_ENCRYPTION_KEY","FLASK_SECRET_KEY"):
            os.environ.pop(key,None)
        app = create_app(config_path=self.state / "config.json",db_path=self.database,testing=True)
        self.config = app.extensions["config_manager"]
        self.config.update_settings({"base_archive_path":str(self.archive)})
        bind_archive(json.loads(self.config.config_path.read_text())["installation_id"],self.archive)
        app.extensions["scheduler_service"].shutdown()
        app.extensions["stats_manager"].close()
        self.config.update_dropbox(dict(enabled=True, account_id="fixture", app_key="fixture",
                                refresh_token="offline-unit-fixture",root="/Meetings",retention="immediate",
                                delete_authorized=True),revision=self.config.get_dropbox()["revision"])
        self.remote = Remote()
        self.enterContext(patch("dropbox_archive.DropboxClient",return_value=self.remote))
        self.enterContext(patch.object(FileManager,"validate_m4a",return_value=True))

    def prepare(self):
        self.mount.mkdir(mode=0o700)
        for tree in TREES:
            (self.mount / tree).mkdir(mode=0o700)

    def test_verified_cloud_only_and_not_yet_queued_media_survive_restoration(self):
        def store_and_queue():
            store = ArchiveStore(self.database)
            queue = DropboxArchive(ConfigManager(self.state / "config.json"), RunLedger(self.database), store)
            return store, queue

        def capture(store, key):
            return store.capture("tenant","host","meeting",key,self.archive,"account",date(2025,4,1),
                                 "fixture",5,lambda path: path.write_bytes(b"audio"))

        store,queue = store_and_queue()
        _, first = capture(store,"cloud-only")
        queue.run_once()
        self.assertFalse(first.exists())
        _, pending = capture(store,"awaiting-queue")
        self.assertEqual(pending.read_bytes(),b"audio")
        digest = run("create",self.mount,self.backup)
        run("verify",self.mount,self.backup,digest)
        self.mount.rename(self.mount.with_name("offline-original"))
        self.prepare()
        run("restore",self.mount,self.backup,digest)
        self.assertEqual(ConfigManager(self.state / "config.json").get_dropbox(secrets=True)["refresh_token"],
                         "offline-unit-fixture")
        restored,queue = store_and_queue()
        restored.recover_archive(self.archive)
        self.assertEqual(capture(restored,"cloud-only"),("cloud_only",None))
        queue.reconcile()
        for _ in range(3):
            queue.run_once()
        self.assertEqual(queue.status()["counts"],{"verified":1,"action_required":1})
        self.assertEqual(self.remote.uploads,1)
        self.assertEqual(pending.read_bytes(),b"audio")
        self.assertFalse(first.exists())
