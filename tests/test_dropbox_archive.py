"""Durable upload, reconciliation and retention against a synthetic, case-insensitive Dropbox."""
import io
import shutil
import tempfile
import time
import unittest
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from archive_store import ArchiveStore
from dropbox_api import DropboxError, hashes
from dropbox_archive import DropboxArchive, mark_restored
from file_manager import ArchivePathError, FileManager
from worker_runtime import RunLedger


class Config:
    def __init__(self, root):
        self.local = root
        self.cfg = dict(enabled=True, connected=True, account_id="fixture", app_key="fixture",
                        root="/Meetings", refresh_token="fixture", retention="keep", delete_authorized=False)

    def get_dropbox(self, *, secrets=False):
        return dict(self.cfg)

    def get_settings(self):
        return {"base_archive_path":str(self.local)}

    @contextmanager
    def dropbox_cleanup_policy(self):
        yield self.get_dropbox(secrets=True)


class Remote:
    def __init__(self):
        self.objects = {}
        self.uploads = 0
        self.fail = None
        self.after_upload = None
        self.account_id = "fixture"
        self.folder = "id:folder"
        self.folder_path = "/Meetings"
        self.commit_paths = []

    def close(self):
        pass

    def account(self):
        return self.account_id

    def folder_id(self, name):
        return self.folder

    def metadata(self, lookup):
        for entry in self.objects.values():
            if entry["id"] == lookup or entry["path_display"].casefold() == lookup.casefold():
                return dict(entry)
        return None

    def add(self, path, data):
        id_ = "id:item-" + str(len(self.objects))
        entry = {".tag":"file","id":id_,"rev":"revision1","size":len(data),"name":path.rsplit("/",1)[-1],
                 "content_hash":hashes(io.BytesIO(data))[1],"path_display":path}
        self.objects[id_] = entry
        return entry

    def upload(self, stream, size, path, session, offset, checkpoint, before_commit):
        if self.fail:
            raise self.fail
        before_commit()
        self.commit_paths.append(path)
        if path.startswith(self.folder + "/"):
            path = self.folder_path + path[len(self.folder):]
        if self.metadata(path):
            raise AssertionError("Unexpected attempt to overwrite an existing remote file")
        entry = self.add(path,stream.read())
        self.uploads += 1
        if self.after_upload:
            self.after_upload(entry)
        return dict(entry)

    def call(self, route, arg):
        assert route == "files/list_folder"
        return {"cursor":"end","has_more":False,"entries":list(self.objects.values())}


class DropboxFixture(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = base / "archive"
        self.root.mkdir()
        self.ledger = RunLedger(base / "ledger.db")
        self.store = ArchiveStore(self.ledger.path)
        self.cfg = Config(self.root)
        self.queue = DropboxArchive(self.cfg,self.ledger,self.store)
        self.remote = Remote()
        self.enterContext(patch("dropbox_archive.DropboxClient",return_value=self.remote))
        self.enterContext(patch.object(FileManager,"validate_m4a",return_value=True))
        self.audio = b"synthetic local verification fixture"

    def capture(self, file="first", account="a", title="Topic"):
        return self.store.capture(account,"host","occurrence",file,self.root,"Account",date(2026,1,3),
                                  title,len(self.audio),lambda p: p.write_bytes(self.audio))

    def job(self):
        with self.ledger.connection() as db:
            return dict(db.execute("SELECT * FROM dropbox_jobs ORDER BY rowid LIMIT 1").fetchone())

    def process(self):
        self.queue.run_once()
        return self.job()


class DropboxArchiveTests(DropboxFixture):
    def test_verified_readback_quota_status_and_distinct_paths(self):
        self.capture(title="Ü"*400)
        self.capture(account="b",title="ü"*400)
        for _ in range(2):
            self.process()
        self.assertEqual(self.queue.status()["counts"], {"verified":2})
        self.assertEqual(self.queue.status()["pending_bytes"], 0)
        self.assertEqual(len({r["path_display"].casefold() for r in self.remote.objects.values()}),2)
        self.assertEqual(self.queue.status()["local_verified"],2)
        self.assertTrue(all(len(r["name"].encode())<=255 for r in self.remote.objects.values()))
        self.assertTrue(self.job()["remote_id"] and self.job()["revision"] and self.job()["content_hash"])

    def test_case_insensitive_conflict_preserves_unrelated_object(self):
        _, local = self.capture()
        self.queue.enqueue(self.cfg.cfg,self.store._root_name(self.root))
        foreign = self.remote.add(self.job()["destination"].upper(), b"unrelated data")
        self.assertEqual(self.process()["status"], "verification_failed")
        self.assertEqual(self.remote.objects[foreign["id"]],foreign)
        self.assertEqual(local.read_bytes(),self.audio)
        self.assertEqual(self.remote.uploads,0)

    def test_hash_and_size_mismatch_retain_only_local_copy(self):
        _, local = self.capture()
        self.cfg.cfg.update(retention="immediate",delete_authorized=True)
        self.remote.after_upload = lambda meta: meta.update(content_hash="e"*64)
        self.assertEqual(self.process()["status"],"verification_failed")
        meta = next(iter(self.remote.objects.values()))
        meta.update(content_hash=hashes(io.BytesIO(self.audio))[1],size=len(self.audio)+1)
        self.queue.retry()
        self.assertEqual(self.process()["status"],"verification_failed")
        self.assertEqual(local.read_bytes(),self.audio)
        self.assertEqual(self.remote.uploads,1)

    def test_lost_commit_reply_database_restart_and_zoom_gone(self):
        self.capture()
        def terminate(meta):
            raise SystemExit(21)
        self.remote.after_upload = terminate
        with self.assertRaises(SystemExit):
            self.process()
        self.assertEqual(self.job()["commit_started"],1)
        self.queue = DropboxArchive(self.cfg,RunLedger(self.ledger.path),ArchiveStore(self.ledger.path))
        self.assertEqual(self.process()["status"],"verified")
        self.assertEqual(self.remote.uploads,1)

    def test_local_cleanup_explicit_stable_and_preserved_across_discovery(self):
        _, local = self.capture()
        self.cfg.cfg.update(retention="immediate",delete_authorized=False)
        self.assertEqual(self.process()["status"],"verified")
        self.assertTrue(local.exists())
        self.cfg.cfg.update(delete_authorized=True,retention="days",retention_days=2)
        self.queue.reconcile()
        self.process()
        self.assertTrue(local.exists())
        self.queue._update(self.job()["object_key"],verified_at=time.time()-3*86400)
        self.queue.reconcile()
        self.process()
        self.assertFalse(local.exists())
        self.store.recover_archive(self.root)
        self.assertEqual(self.capture(),("cloud_only",None))
        self.assertEqual(self.store.retry_dates(self.root,"a","host"),[])
        self.assertEqual(self.remote.uploads,1)

    def test_cleanup_rechecks_policy_and_file_ownership_after_verification(self):
        _, local = self.capture()
        self.cfg.cfg.update(retention="immediate",delete_authorized=True)
        @contextmanager
        def revoked():
            yield self.cfg.cfg | {"delete_authorized":False}
        with patch.object(self.cfg,"dropbox_cleanup_policy",revoked):
            self.process()
        self.assertTrue(local.exists())
        local.rename(local.with_suffix(".saved"))
        local.write_bytes(self.audio)
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"action_required")
        self.assertTrue(local.exists())

    def test_missing_moved_modified_files_are_reported_without_recreation(self):
        _, local = self.capture()
        initial = self.process()
        meta = self.remote.objects[initial["remote_id"]]
        meta["path_display"] = "/Elsewhere/Intentionally moved.m4a"
        self.cfg.cfg.update(retention="immediate",delete_authorized=True)
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"moved")
        meta.update(rev="revision2")
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"verification_failed")
        self.remote.objects.clear()
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"verification_failed")
        self.assertTrue(local.exists())
        self.assertEqual(self.remote.uploads,1)

    def test_lost_cloud_only_receipt_readmits_local_zoom_identity_without_republishing(self):
        _, local = self.capture()
        self.cfg.cfg.update(retention="immediate", delete_authorized=True)
        self.process()
        self.assertFalse(local.exists())
        self.remote.objects.clear()
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"verification_failed")
        self.assertEqual(self.capture()[0],"downloaded")
        self.queue.reconcile()
        self.assertEqual(self.process()["status"],"verification_failed")
        self.assertEqual(self.remote.uploads,1)

    def test_outage_rate_limit_and_resume_after_restart(self):
        self.capture()
        self.remote.fail = DropboxError("temporary fixture outage")
        self.assertEqual(self.process()["status"],"upload_failed")
        self.assertGreater(self.job()["retry_at"],time.time())
        self.assertEqual(self.queue.status()["pending_bytes"],len(self.audio))
        self.queue = DropboxArchive(self.cfg,self.ledger,self.store)
        self.queue.retry()
        self.remote.fail = None
        self.assertEqual(self.process()["status"],"verified")

    def test_service_shutdown_leaves_queue_and_local_verified_bytes(self):
        _, local = self.capture()
        self.queue.stopping = lambda: True
        self.assertEqual(self.process()["status"],"upload_failed")
        self.assertEqual(local.read_bytes(),self.audio)
        self.assertEqual(self.remote.uploads,0)
        self.queue.stopping = None
        self.queue.retry()
        self.assertEqual(self.process()["status"],"verified")

    def test_folder_replacement_account_mismatch_and_interrupted_session(self):
        self.capture()
        self.remote.fail = DropboxError("Session expired","missing")
        self.assertEqual(self.process()["status"],"upload_failed")
        self.queue.retry()
        self.remote.folder = "id:replacement"
        self.assertEqual(self.process()["status"],"action_required")
        self.remote.account_id = "different account"
        self.queue.retry()
        self.assertIn("identity",self.process()["error"])
        self.assertEqual(self.remote.uploads,0)

    def test_folder_renamed_at_upload_commits_within_original_folder_identity(self):
        _, local = self.capture()
        self.remote.folder_path = "/Renamed"
        job = self.process()
        self.assertTrue(self.remote.commit_paths[0].startswith("id:folder/"))
        self.assertEqual(job["status"],"moved")
        self.assertTrue(job["observed_path"].startswith("/Renamed/"))
        self.assertEqual(local.read_bytes(),self.audio)

    def test_unknown_remote_inventory_count_and_low_space_download_admission(self):
        self.remote.add("/Meetings/unowned.m4a",b"other")
        self.capture()
        self.process()
        self.assertEqual(self.queue.status()["unknown_remote"],1)
        with patch("file_manager.shutil.disk_usage",return_value=shutil._ntuple_diskusage(1024,512,512)):
            with self.assertRaisesRegex(ArchivePathError,"free space"):
                self.capture(file="next")
            self.assertTrue(self.queue.status()["storage_low"])
        self.assertEqual(self.capture(file="next")[0],"downloaded")

    def test_unmatched_inventory_preserves_last_complete_paths_across_partial_listing(self):
        self.remote.add("/Meetings/prior.m4a",b"prior")
        self.queue.run_once()
        self.assertEqual(self.queue.status()["unknown_rows"],[{"path":"/Meetings/prior.m4a"}])
        self.queue.reconcile()
        first = self.remote.add("/Meetings/current.m4a",b"current")
        with patch.object(self.remote,"call",side_effect=[
            {"entries":[first],"cursor":"page1","has_more":True},
            {"entries":[],"cursor":"page1","has_more":True}
        ]):
            self.queue.run_once()
            self.queue.run_once()
        report = self.queue.status()
        self.assertIn("cursor",report["inventory_error"])
        self.assertEqual(report["unknown_rows"],[{"path":"/Meetings/prior.m4a"}])
        self.queue.reconcile()
        renamed = first | {"path_display":"/Meetings/renamed.m4a"}
        with patch.object(self.remote,"call",side_effect=[
            {"entries":[first],"cursor":"page1","has_more":True},
            {"entries":[renamed],"cursor":"end","has_more":False}
        ]):
            self.queue.run_once()
            self.queue.run_once()
        report = self.queue.status()
        self.assertEqual(report["unknown_total_rows"],1)
        self.assertEqual(report["unknown_rows"],[{"path":"/Meetings/renamed.m4a"}])
        self.assertEqual(self.queue.status(offset=100)["unknown_rows"],[])

    def test_failed_job_does_not_starve_inventory(self):
        self.capture()
        self.remote.add("/Meetings/orphan.m4a",b"orphan")
        self.remote.fail = DropboxError("No storage capacity","action")
        self.assertEqual(self.process()["status"],"action_required")
        self.assertEqual(self.queue.status()["unknown_rows"],[{"path":"/Meetings/orphan.m4a"}])

    def test_interrupted_commit_with_missing_path_is_held(self):
        self.capture()
        def uncertain(entry):
            self.remote.objects.clear()
            raise SystemExit
        self.remote.after_upload = uncertain
        with self.assertRaises(SystemExit):
            self.process()
        self.assertEqual(self.process()["status"],"action_required")
        self.assertEqual(self.remote.uploads,1)
        self.remote.after_upload = None
        self.queue.retry()
        self.assertEqual(self.process()["status"],"action_required")
        self.assertTrue(self.queue.status()["rows"][0]["ambiguous"])
        self.assertFalse(self.queue.retry_ambiguous("unrelated"))
        self.assertTrue(self.queue.retry_ambiguous(self.job()["object_key"]))
        self.assertEqual(self.process()["status"],"verified")

    def test_old_snapshot_holds_pending_unqueued_and_late_discoveries_after_untraceable_move(self):
        self.capture(file="in-queue")
        self.queue.enqueue(self.cfg.cfg,self.store._root_name(self.root))
        self.capture(file="not-yet-enqueued")
        # A subsequent provider upload and intentional rename are outside the old snapshot's evidence.
        self.remote.add("/Elsewhere/renamed independently.m4a",self.audio)
        mark_restored(self.ledger.path)
        self.capture(file="late-discovery")
        for _ in range(4):
            self.process()
        self.assertEqual(self.queue.status()["counts"],{"action_required":3})
        self.assertTrue(all(row["ambiguous"] for row in self.queue.status()["rows"]))
        self.queue.retry()
        self.queue.reconcile()
        for _ in range(4):
            self.process()
        self.assertEqual(self.remote.uploads,0)
        key = self.job()["object_key"]
        self.assertTrue(self.queue.retry_ambiguous(key))
        self.process()
        self.assertEqual(self.remote.uploads,1)
        self.assertEqual(self.queue.status()["counts"],{"verified":1,"action_required":2})
        self.store.capture("a","host","later","new",self.root,"Account",date.today()+timedelta(days=3),
                           "New recording",len(self.audio),lambda path: path.write_bytes(self.audio))
        self.process()
        self.assertEqual(self.remote.uploads,2)
