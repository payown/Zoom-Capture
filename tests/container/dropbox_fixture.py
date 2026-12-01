"""Drive a local-only Dropbox transfer across Docker SIGKILL, recreation and restore."""
import json
from pathlib import Path
import secrets
import sys
import time
from unittest.mock import patch

sys.path.insert(0, "/app")
from archive_store import ArchiveStore
from config_manager import ConfigManager
from dropbox_api import DropboxError, hashes
from dropbox_archive import DropboxArchive
from worker_runtime import RunLedger


REACHED = Path("/tmp/fixture-dropbox-receipt.json")


class SyntheticDropbox:
    def __init__(self, operation, receipt):
        self.operation = operation
        self.receipt = receipt

    def close(self):
        pass

    def account(self):
        return "fixture-dbx-account"

    def folder_id(self, path):
        return "id:fixture-folder"

    def metadata(self, locator):
        if self.receipt and locator in (self.receipt["id"], self.receipt["path_display"]):
            return self.receipt
        return None

    def call(self, route, arg):
        assert route == "files/list_folder"
        return {"cursor":"fixture-cursor", "entries":[self.receipt] if self.receipt else [], "has_more":False}

    def upload(self, stream, size, path, session, offset, checkpoint, before_commit):
        if self.operation == "pending":
            raise DropboxError("Synthetic provider unavailable.")
        if self.operation != "interrupt" or self.receipt:
            raise AssertionError("Unexpected duplicate Dropbox upload after replacement or restore.")
        before_commit()
        assert path.startswith("id:fixture-folder/")
        path = "/Test recordings" + path[len("id:fixture-folder"):]
        _, digest, observed = hashes(stream)
        assert observed == size
        receipt = {".tag":"file","id":"id:fixture-object","rev":"fixture-revision","content_hash":digest,
                   "size":size,"name":path.rsplit("/",1)[-1],"path_display":path}
        pending = REACHED.with_suffix(".tmp")
        pending.write_text(json.dumps(receipt), encoding="utf-8")
        pending.replace(REACHED)
        # The host saves the synthetic provider response separately, then kills the container.
        time.sleep(300)
        raise AssertionError("The interruption did not occur.")


def exercise(operation, state, receipt=None):
    config = ConfigManager(state / "config.json")
    if operation == "pending":
        grant = secrets.token_urlsafe(32)
        config.update_dropbox(dict(app_key="fixture-app",account_id="fixture-dbx-account",refresh_token=grant,
                                  enabled=True,root="/Test recordings"), revision=config.get_dropbox()["revision"])
        assert grant not in config.config_path.read_text(encoding="utf-8")
    assert config.get_dropbox(secrets=True)["refresh_token"]
    ledger = RunLedger(state / "zoom_capture.db")
    queue = DropboxArchive(config,ledger,ArchiveStore(ledger.path))
    with patch("dropbox_archive.DropboxClient",return_value=SyntheticDropbox(operation,receipt)), patch(
        "requests.sessions.Session.send", side_effect=AssertionError("External HTTP disabled")
    ):
        if operation == "interrupt":
            assert queue.status()["counts"] == {"upload_failed":1}, "Persistent upload queue missing"
            queue.retry()
        if operation in ("recover","restored"):
            queue.reconcile()
        queue.run_once()
    if operation == "pending":
        assert queue.status()["counts"] == {"upload_failed":1}
    elif operation in ("recover","restored"):
        assert queue.status()["counts"] == {"verified":1}
        with ledger.connection() as db:
            row = db.execute("SELECT * FROM dropbox_jobs").fetchone()
            assert (row["remote_id"],row["revision"],row["content_hash"],row["bytes"]) == (
                receipt["id"],receipt["rev"],receipt["content_hash"],receipt["size"])


if __name__ == "__main__":
    operation = sys.argv[1]
    if operation not in ("pending","interrupt","recover","restored"):
        raise SystemExit("Unknown fixture operation")
    exercise(operation,Path("/data/state"),json.loads(sys.argv[2]) if len(sys.argv)>2 else None)
