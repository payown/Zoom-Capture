"""An additive remote archive with a durable per-recording upload and verification receipt."""

import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from filelock import Timeout

from dropbox_api import DropboxClient, DropboxError, hashes, validate_root
from file_manager import FileManager, STORAGE_RESERVE, checked_path, sync_directory


DAY = 86400
AMBIGUOUS = ("An interrupted commit has no file at its intended path. Reconcile and review moved or deleted "
             "files before explicitly retrying the upload.")
RESTORED = ("This restored installation cannot establish whether Dropbox already received this recording. "
            "Reconcile and review moved or deleted files before authorizing another upload.")
PRIVATE_COPY = ("A private retention candidate needs review. Keep the .zc-retention directory and inspect "
                "the recording and receipt before changing local files.")
SCHEMA = """
CREATE TABLE IF NOT EXISTS dropbox_jobs(
 object_key TEXT PRIMARY KEY, root TEXT NOT NULL, account TEXT NOT NULL, app_key TEXT NOT NULL,
 folder TEXT NOT NULL, folder_id TEXT, destination TEXT NOT NULL,
 bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, content_hash TEXT,
 status TEXT NOT NULL DEFAULT 'queued', error TEXT, attempts INTEGER NOT NULL DEFAULT 0,
 retry_at REAL NOT NULL DEFAULT 0, session_id TEXT, upload_offset INTEGER NOT NULL DEFAULT 0,
 commit_started INTEGER NOT NULL DEFAULT 0, remote_id TEXT, revision TEXT, observed_path TEXT,
 verified_at REAL, cleaned_at REAL);
CREATE INDEX IF NOT EXISTS dropbox_due ON dropbox_jobs(account,app_key,retry_at);
CREATE TABLE IF NOT EXISTS dropbox_restore_hold(object_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS dropbox_restore_policy(id INTEGER PRIMARY KEY CHECK(id=1),through_day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dropbox_folders(
 account TEXT NOT NULL, app_key TEXT NOT NULL, folder TEXT NOT NULL, folder_id TEXT NOT NULL,
 PRIMARY KEY(account,app_key,folder));
CREATE TABLE IF NOT EXISTS dropbox_unknown(
 working INTEGER NOT NULL, remote_id TEXT NOT NULL, path TEXT NOT NULL, path_key TEXT NOT NULL,
 PRIMARY KEY(working,remote_id), UNIQUE(working,path_key));
CREATE TABLE IF NOT EXISTS dropbox_inventory_source(id INTEGER PRIMARY KEY CHECK(id=1),folder TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dropbox_health(id INTEGER PRIMARY KEY CHECK(id=1),
 last_connection REAL, audit_requested INTEGER NOT NULL DEFAULT 0, unknown_remote INTEGER,
 cursor TEXT, audit_folder TEXT, audit_account TEXT, audit_app TEXT, inventory_count INTEGER DEFAULT 0,
 inventory_error TEXT, audit_after REAL NOT NULL DEFAULT 0, service_after REAL NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO dropbox_health(id) VALUES(1);
"""


def mark_restored(db_path):
    """A historical snapshot cannot witness remote writes that happened after its creation."""
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(SCHEMA)
        day = datetime.now(timezone.utc).date().isoformat()
        db.execute("""INSERT INTO dropbox_restore_policy VALUES(1,?) ON CONFLICT(id)
            DO UPDATE SET through_day=max(through_day,excluded.through_day)""", (day,))
        db.execute("INSERT OR IGNORE INTO dropbox_restore_hold SELECT object_key FROM dropbox_jobs WHERE remote_id IS NULL")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='archive_objects' AND type='table'").fetchone():
            db.execute("""INSERT OR IGNORE INTO dropbox_restore_hold SELECT a.object_key FROM archive_objects a
                LEFT JOIN dropbox_jobs j USING(object_key) WHERE j.remote_id IS NULL""")
        db.execute("UPDATE dropbox_jobs SET retry_at=0")
        db.execute("""UPDATE dropbox_health SET cursor=NULL,inventory_count=0,unknown_remote=NULL,
            inventory_error=NULL,audit_requested=1,audit_after=0""")


def remote_path(root, local, key):
    parts = Path(local).parts
    if not parts or not re.fullmatch("[0-9a-f]{64}", key):
        raise DropboxError("The recording lacks a stable archive identity.", "action")
    folders = [FileManager.sanitize_filename(p, 160) for p in parts[:-1]]
    stem = Path(parts[-1]).stem
    stem = re.sub("-" + key[:20] + "(?:-[0-9a-f]{12})?$", "", stem)
    leaf = FileManager.sanitize_filename(stem, 165) + "-" + key + ".m4a"
    return validate_root(root) + "/" + "/".join([*folders, leaf])


def _same_path(a, b):
    return isinstance(a, str) and isinstance(b, str) and unicodedata.normalize("NFC", a).casefold() == unicodedata.normalize("NFC", b).casefold()


class DropboxArchive:
    def __init__(self, config, ledger, archive, stopping=None):
        self.config = config
        self.ledger = ledger
        self.archive = archive
        self.stopping = stopping
        with ledger.connection() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            columns = {r[1] for r in db.execute("PRAGMA table_info(dropbox_jobs)")}
            for column in ("cleanup_slot", "cleanup_directory", "cleanup_phase"):
                if column not in columns:
                    db.execute("ALTER TABLE dropbox_jobs ADD COLUMN " + column + " TEXT")

    def connection_checked(self):
        with self.ledger.connection() as db:
            db.execute("UPDATE dropbox_health SET last_connection=?", (time.time(),))

    def _update(self, key, **fields):
        with self.ledger.connection() as db:
            db.execute("UPDATE dropbox_jobs SET " + ",".join(f"{name}=?" for name in fields) +
                       " WHERE object_key=?", (*fields.values(), key))

    def _check_running(self):
        if self.stopping and self.stopping():
            raise DropboxError("Dropbox transfer paused for service shutdown. Resume from its durable queue.")

    def retry(self):
        with self.ledger.connection() as db:
            return db.execute("""UPDATE dropbox_jobs SET retry_at=0
                WHERE status IN ('upload_failed','verification_failed','action_required','awaiting_retry')
                AND error IS NOT ? AND error IS NOT ?""", (AMBIGUOUS,RESTORED)).rowcount

    def retry_ambiguous(self, object_key):
        cfg = self.config.get_dropbox()
        local = self.archive._root_name(self.config.get_settings()["base_archive_path"])
        with self.ledger.connection() as db:
            changed = db.execute("""UPDATE dropbox_jobs SET commit_started=0,retry_at=0,error=NULL,status='queued'
                WHERE object_key=? AND account=? AND app_key=? AND folder=? AND root=?
                AND remote_id IS NULL AND error IN (?,?)""",
                (object_key,cfg["account_id"],cfg["app_key"],cfg["root"],local,AMBIGUOUS,RESTORED)).rowcount
            if changed:
                db.execute("DELETE FROM dropbox_restore_hold WHERE object_key=?", (object_key,))
            return bool(changed)

    def reconcile(self):
        with self.ledger.connection() as db:
            db.execute("""UPDATE dropbox_jobs SET retry_at=0 WHERE remote_id IS NOT NULL OR commit_started=1 OR
                       object_key IN (SELECT object_key FROM dropbox_restore_hold)""")
            db.execute("""UPDATE dropbox_health SET audit_requested=1,cursor=NULL,inventory_count=0,
                       inventory_error=NULL,audit_after=0""")

    def enqueue(self, cfg, root):
        # A ledger sweep also picks up the publication/queue crash window and older local verified copies.
        with self.ledger.connection() as db:
            rows = db.execute("""SELECT a.* FROM archive_objects a LEFT JOIN dropbox_jobs j USING(object_key)
                WHERE a.root=? AND a.status='verified' AND j.object_key IS NULL LIMIT 512""", (root,)).fetchall()
            for row in rows:
                path = remote_path(cfg["root"], row["destination"], row["object_key"])
                db.execute("""INSERT OR IGNORE INTO dropbox_jobs
                    (object_key,root,account,app_key,folder,destination,bytes,sha256)
                    VALUES(?,?,?,?,?,?,?,?)""", (row["object_key"], root, cfg["account_id"], cfg["app_key"],
                       cfg["root"], path, row["size"], row["sha256"]))
                db.execute("""INSERT OR IGNORE INTO dropbox_restore_hold SELECT ? FROM dropbox_restore_policy
                    WHERE through_day>=?""", (row["object_key"],row["recorded_date"]))

    @staticmethod
    def _wants_cleanup(cfg, verified_at):
        return (cfg.get("enabled") and cfg.get("delete_authorized") is True and
                (cfg.get("retention") == "immediate" or
                 cfg.get("retention") == "days" and verified_at is not None and
                 time.time() >= verified_at + cfg["retention_days"] * DAY))

    def _local(self, job, root):
        row = self.archive._row(root, job["object_key"])
        if (row["status"] not in ("verified", "cloud_only") or row["stage"] or row["sha256"] != job["sha256"]
                or row["size"] != job["bytes"] or row["expected_size"] != job["bytes"]):
            raise DropboxError("The local verification receipt changed. Review the recording before retrying.", "verification")
        path = checked_path(root, row["destination"])
        return row, path

    @staticmethod
    def _owner(info, row):
        return (info.st_nlink == 1 and str(info.st_dev) == row["published_device"]
                and bool(info.st_ino) and str(info.st_ino) == row["published_inode"])

    def _read_local(self, path, row, stream):
        info = os.fstat(stream.fileno())
        if not self._owner(info, row) or not os.path.samestat(info, path.stat()):
            raise DropboxError("Local recording ownership changed. Keep the file for administrator review.", "action")
        sha256, content_hash, size = hashes(stream, check=self._check_running)
        if size != row["size"] or sha256 != row["sha256"]:
            raise DropboxError("The local recording differs from its verification receipt.", "verification")
        stream.seek(0)
        return content_hash

    @staticmethod
    def _verify(job, meta):
        if not meta:
            raise DropboxError("The Dropbox recording is missing. Review deleted or moved items before retrying.", "verification")
        if (meta.get(".tag") != "file" or not isinstance(meta.get("id"), str) or not meta["id"].startswith("id:")
                or not meta.get("rev") or not meta.get("path_display") or not job["content_hash"]
                or meta.get("content_hash") != job["content_hash"] or meta.get("size") != job["bytes"]):
            raise DropboxError("Remote identity, size or content hash does not match. Copies were preserved.", "verification")
        if job["remote_id"] and (meta["id"] != job["remote_id"] or job["revision"] and meta["rev"] != job["revision"]):
            raise DropboxError("Dropbox file identity or revision changed. Review the remote recording.", "verification")

    def _confirm_remote(self, job, client):
        meta = client.metadata(job["remote_id"])
        self._verify(job, meta)
        if not _same_path(meta["path_display"], job["destination"]):
            raise DropboxError("Remote recording moved. Keep the local copy for review.", "verification")

    def _authorized(self, current, cfg, job, verified_at):
        return (self._wants_cleanup(current, verified_at) and current["root"] == job["folder"] and
                all(cfg.get(k) == current.get(k) for k in ("account_id", "app_key", "root", "refresh_token")))

    def _reserve_cleanup(self, root, path, job):
        folder = Path(tempfile.mkdtemp(prefix=".zc-retention-", dir=path.parent))
        sync_directory(path.parent)
        slot = folder / "candidate"
        job.update(cleanup_slot=str(slot.relative_to(root)), cleanup_phase="reserved",
                   cleanup_directory=self.archive._directory_id(folder))
        with self.ledger.connection() as db:
            db.execute("UPDATE dropbox_jobs SET cleanup_slot=?, cleanup_directory=?, cleanup_phase='reserved' "
                       "WHERE object_key=?", (job["cleanup_slot"], job["cleanup_directory"], job["object_key"]))
            db.execute("UPDATE archive_objects SET status='cloud_only',retry_at=NULL WHERE root=? AND object_key=?",
                       (job["root"], job["object_key"]))
        return slot

    @contextmanager
    def _slot_fd(self, slot, job):
        folder = slot.parent
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or not info.st_ino or
                f"{info.st_dev}/{info.st_ino}" != job["cleanup_directory"]):
            raise DropboxError(PRIVATE_COPY, "action")
        if os.name != "posix":
            yield None
            return
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise DropboxError(PRIVATE_COPY, "action")
        fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            if not os.path.samestat(info, os.fstat(fd)):
                raise DropboxError(PRIVATE_COPY, "action")
            yield fd
        finally:
            os.close(fd)

    def _cleanup(self, job, root, client, cfg, verified_at):
        if job["cleaned_at"]:
            return
        if not self._wants_cleanup(cfg, verified_at):
            if job["cleanup_slot"]:
                raise DropboxError(PRIVATE_COPY, "action")
            return
        row, path = self._local(job, root)
        self._confirm_remote(job, client)
        # An atomic rename captures exactly one directory entry before the delete
        # decision. A simultaneous host edit to the public path cannot be unlinked.
        with self.config.dropbox_cleanup_policy() as current:
            if not self._authorized(current, cfg, job, verified_at):
                if job["cleanup_slot"]:
                    raise DropboxError(PRIVATE_COPY, "action")
                return
            if job["cleanup_slot"]:
                slot = checked_path(root, job["cleanup_slot"])
            else:
                with path.open("rb") as stream:
                    self._read_local(path, row, stream)
                slot = self._reserve_cleanup(root, path, job)
            with self._slot_fd(slot, job) as fd:
                if job["cleanup_phase"] == "reserved" and not os.path.lexists(slot):
                    if not self._owner(path.lstat(), row):
                        raise DropboxError(PRIVATE_COPY, "action")
                    if fd is None:
                        os.rename(path, slot)
                    else:
                        os.rename(path, slot.name, dst_dir_fd=fd)
                    sync_directory(slot.parent)
                    sync_directory(path.parent)

        with self._slot_fd(slot, job) as fd:
            leaf = slot if fd is None else slot.name
            try:
                original = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                if job["cleanup_phase"] != "discarding":
                    raise DropboxError(PRIVATE_COPY, "action") from None
            else:
                if not stat.S_ISREG(original.st_mode) or not self._owner(original, row):
                    raise DropboxError(PRIVATE_COPY, "action")
                with os.fdopen(os.open(leaf, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                                       getattr(os, "O_BINARY", 0), dir_fd=fd), "rb") as stream:
                    self._read_local(slot, row, stream)
                    opened = os.fstat(stream.fileno())
                self._confirm_remote(job, client)
                with self.config.dropbox_cleanup_policy() as current:
                    if not self._authorized(current, cfg, job, verified_at):
                        raise DropboxError(PRIVATE_COPY, "action")
                    self._update(job["object_key"], cleanup_phase="discarding")
                    actual = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
                    if (not self._owner(actual, row) or not os.path.samestat(actual, opened)
                            or actual.st_size != opened.st_size or actual.st_mtime_ns != opened.st_mtime_ns):
                        raise DropboxError(PRIVATE_COPY, "action")
                    os.unlink(leaf, dir_fd=fd)
                    sync_directory(slot.parent)
        self._update(job["object_key"], cleaned_at=time.time(), cleanup_slot=None,
                     cleanup_directory=None, cleanup_phase=None)
        slot.parent.rmdir()
        sync_directory(path.parent)

    def _process(self, job, root, client, cfg):
        key = job["object_key"]
        with self.archive._lock(key):
            if job["remote_id"]:
                meta = client.metadata(job["remote_id"])
            else:
                row, path = self._local(job, root)
                if job["folder"] != cfg["root"]:
                    raise DropboxError("This pending recording belongs to a previous destination. Select its folder and retry.", "action")
                folder_id = client.folder_id(job["folder"])
                with self.ledger.connection() as db:
                    binding = (job["account"],job["app_key"],job["folder"])
                    db.execute("INSERT OR IGNORE INTO dropbox_folders VALUES(?,?,?,?)", (*binding,folder_id))
                    saved = db.execute("SELECT folder_id FROM dropbox_folders WHERE account=? AND app_key=? AND folder=?",
                                       binding).fetchone()[0]
                if saved != folder_id:
                    raise DropboxError("The configured folder was replaced. Review the original folder or choose a new destination.", "action")
                if job["folder_id"] and folder_id != job["folder_id"]:
                    raise DropboxError("The destination folder identity changed. Restore the folder and retry.", "action")
                self._update(key, folder_id=folder_id)
                meta = client.metadata(job["destination"])
                if not job["content_hash"] or not meta:
                    with path.open("rb") as stream:
                        digest = self._read_local(path, row, stream)
                        if job["content_hash"] and digest != job["content_hash"]:
                            raise DropboxError("Local content hash changed. Keep all copies for review.", "verification")
                        job["content_hash"] = digest
                        self._update(key, content_hash=digest)
                        if not meta:
                            if job["restore_hold"]:
                                raise DropboxError(RESTORED, "action")
                            if job["commit_started"]:
                                raise DropboxError(AMBIGUOUS, "action")
                            self._update(key, status="uploading")
                            def checkpoint(session, offset):
                                self._update(key, session_id=session, upload_offset=offset)
                                self._check_running()

                            def before_commit():
                                self._check_running()
                                current = self.config.get_dropbox()
                                if not current["enabled"] or any(current[k] != cfg[k] for k in ("account_id","app_key","root")):
                                    raise DropboxError("Dropbox destination changed. Review pending work and retry.", "action")
                                self._update(key, commit_started=1)
                            try:
                                # Dropbox creates missing ancestors for path-based uploads. Anchor the commit to
                                # the verified folder's stable ID so a concurrent rename cannot recreate its old path.
                                target = (folder_id + job["destination"][len(job["folder"]):]
                                          if job["folder"] else job["destination"])
                                result = client.upload(stream, job["bytes"], target, job["session_id"], job["upload_offset"],
                                    checkpoint, before_commit)
                            except DropboxError as exc:
                                if exc.kind in ("action", "missing", "session", "conflict", "throttle"):
                                    self._update(key, commit_started=0)
                                raise
                            if not isinstance(result.get("id"), str) or not result["id"].startswith("id:"):
                                raise DropboxError("Dropbox did not confirm a file identity. Verify the destination on retry.")
                            job["remote_id"] = result["id"]
                            self._update(key, remote_id=result["id"], status="awaiting_verification")
                            meta = client.metadata(result["id"])
                # For a lost response, the full recording identity in the reserved path and
                # the recorded local digest prove the object. Filename alone is never sufficient.
                if not job["remote_id"] and meta and not _same_path(meta.get("path_display"), job["destination"]):
                    raise DropboxError("Unexpected remote path. Preserve both copies for review.", "verification")
            try:
                self._verify(job, meta)
            except DropboxError:
                if job["cleaned_at"]:
                    self._request_local_recovery(job)
                raise
            with self.ledger.connection() as db:
                source = db.execute("SELECT sha256,expected_size,status FROM archive_objects WHERE root=? AND object_key=?",
                                    (job["root"],key)).fetchone()
                if not source or source["sha256"] != job["sha256"] or source["expected_size"] != job["bytes"]:
                    raise DropboxError("Remote content matches its prior receipt, but local source evidence changed. Review both.", "verification")
            verified_at = job["verified_at"] or time.time()
            moved = not _same_path(meta["path_display"], job["destination"])
            self._update(key, remote_id=meta["id"], revision=meta["rev"], observed_path=meta["path_display"],
                         verified_at=verified_at, status="moved" if moved else "verified", retry_at=time.time() + DAY,
                         session_id=None, upload_offset=0, attempts=0,
                         error="Recording moved or renamed in Dropbox. Its stable identity and content still match." if moved else None)
            job.update(remote_id=meta["id"], revision=meta["rev"])
            if not moved:
                self._cleanup(job, root, client, cfg, verified_at)

    def _request_local_recovery(self, job):
        # A previously retained cloud-only recording can lose its remote copy later.
        # Re-admit the original Zoom identity locally. Its remote receipt remains bound to the original Dropbox ID.
        with self.ledger.connection() as db:
            row = db.execute("SELECT * FROM archive_objects WHERE root=? AND object_key=? AND status='cloud_only'",
                             (job["root"],job["object_key"])).fetchone()
            if not row:
                return
            why = "Dropbox receipt failed after local cleanup. Reacquire a verified local copy if Zoom still has it."
            db.execute("UPDATE archive_objects SET status='retry',retry_at=0,error=? WHERE root=? AND object_key=?",
                       (why,job["root"],job["object_key"]))
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='provider_files' AND type='table'").fetchone():
                db.execute("""UPDATE provider_files SET status='retry',error=?,retry_at=0
                    WHERE account=? AND host=? AND meeting=? AND file=?""",
                    (why,row["account_id"],row["host_id"],row["meeting_id"],row["file_id"]))

    def _inventory(self, client, cfg, health):
        folder = cfg["root"]
        continuing = (health["cursor"] and (health["audit_folder"], health["audit_account"], health["audit_app"]) ==
                      (folder, cfg["account_id"], cfg["app_key"]))
        if continuing:
            page = client.call("files/list_folder/continue", {"cursor": health["cursor"]})
        else:
            page = client.call("files/list_folder", {"path": folder, "recursive": True, "limit": 500})
        if not isinstance(page.get("entries"), list) or not isinstance(page.get("has_more"), bool) or not page.get("cursor"):
            raise DropboxError("Dropbox did not return a complete folder inventory.")
        if continuing and page["has_more"] and page["cursor"] == health["cursor"]:
            raise DropboxError("Dropbox repeated its inventory cursor. The previous inventory was retained.")
        with self.ledger.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT cursor,audit_after,audit_requested FROM dropbox_health").fetchone()
            if tuple(state) != (health["cursor"],health["audit_after"],health["audit_requested"]):
                return  # A newer administrator request superseded this page during the network read.
            # Keep the completed inventory visible while building an independent paginated snapshot.
            if not continuing:
                db.execute("DELETE FROM dropbox_unknown WHERE working=1")
            for entry in page["entries"]:
                if not isinstance(entry,dict):
                    raise DropboxError("Dropbox returned an incomplete folder inventory.")
                kind = entry.get(".tag")
                if kind == "folder":
                    continue
                path = entry.get("path_display") or (entry.get("path_lower") if kind == "deleted" else None)
                if not isinstance(path,str) or not path.startswith("/"):
                    raise DropboxError("Dropbox did not identify an inventory item. The previous inventory was retained.")
                path_key = entry.get("path_lower") or path.casefold()
                if kind == "deleted":
                    db.execute("""DELETE FROM dropbox_unknown WHERE working=1
                        AND (path_key=? OR substr(path_key,1,length(?)+1)=?||'/')""", (path_key,path_key,path_key))
                    continue
                identifier = entry.get("id")
                if kind != "file" or not isinstance(identifier,str) or not identifier.startswith("id:"):
                    raise DropboxError("Dropbox did not identify an inventory item. The previous inventory was retained.")
                db.execute("DELETE FROM dropbox_unknown WHERE working=1 AND (remote_id=? OR path_key=?)",
                           (identifier,path_key))
                known = db.execute("SELECT 1 FROM dropbox_jobs WHERE account=? AND app_key=? AND remote_id=?",
                                   (cfg["account_id"], cfg["app_key"], identifier)).fetchone()
                if known:
                    continue
                # A commit may have reached Dropbox before SQLite captured its stable ID.
                # Match the full embedded identity plus receipt. Never adopt by size or audio hash alone.
                suffix = re.search(r"-([a-f0-9]{64})\.m4a$", path.rsplit("/",1)[-1], re.I)
                candidate = None
                if suffix:
                    candidate = db.execute("""SELECT * FROM dropbox_jobs WHERE object_key=? AND account=?
                        AND app_key=? AND remote_id IS NULL AND folder=?""",
                        (suffix[1].lower(),cfg["account_id"],cfg["app_key"],folder)).fetchone()
                if (candidate and candidate["content_hash"] and entry.get("content_hash") == candidate["content_hash"]
                        and entry.get("size") == candidate["bytes"] and str(entry.get("id","")).startswith("id:")):
                    db.execute("""UPDATE dropbox_jobs SET remote_id=?,retry_at=0,status='awaiting_verification'
                        WHERE object_key=?""", (entry["id"], candidate["object_key"]))
                else:
                    db.execute("INSERT INTO dropbox_unknown VALUES(1,?,?,?)", (identifier,path,path_key))
            more = page["has_more"]
            unknown = db.execute("SELECT count(*) FROM dropbox_unknown WHERE working=1").fetchone()[0]
            if not more:
                db.execute("DELETE FROM dropbox_unknown WHERE working=0")
                db.execute("UPDATE dropbox_unknown SET working=0 WHERE working=1")
                db.execute("INSERT OR REPLACE INTO dropbox_inventory_source VALUES(1,?)",(folder,))
            db.execute("""UPDATE dropbox_health SET cursor=?,audit_folder=?,audit_account=?,audit_app=?,
                inventory_count=?,unknown_remote=CASE WHEN ? THEN unknown_remote ELSE ? END,
                audit_requested=?,inventory_error=NULL,audit_after=?""",
                (page["cursor"] if more else None,folder,cfg["account_id"],cfg["app_key"],unknown,more,
                 unknown,more,0 if more else time.time()+DAY))

    def run_once(self):
        cfg = self.config.get_dropbox(secrets=True)
        if not cfg.get("enabled") or not cfg.get("connected"):
            return
        try:
            lock = self.ledger.acquire("dropbox")
        except Timeout:
            return
        try:
            self._drain(cfg)
        finally:
            lock.release()

    def _drain(self, cfg):
        path = self.config.get_settings()["base_archive_path"]
        root = self.archive._root(path)
        local = self.archive._root_name(root)
        self.enqueue(cfg, local)
        with self.ledger.connection() as db:
            job = db.execute("""SELECT *, EXISTS(SELECT 1 FROM dropbox_restore_hold h
                WHERE h.object_key=j.object_key) AS restore_hold FROM dropbox_jobs j
                WHERE account=? AND app_key=? AND root=? AND retry_at<=?
                ORDER BY retry_at, rowid LIMIT 1""", (cfg["account_id"],cfg["app_key"],local,time.time())).fetchone()
            health = db.execute("SELECT * FROM dropbox_health").fetchone()
        changed = (health["audit_folder"],health["audit_account"],health["audit_app"]) != (
            cfg["root"],cfg["account_id"],cfg["app_key"])
        audit = health["audit_after"] <= time.time() or changed and not health["inventory_error"]
        if health["service_after"] > time.time() or not job and not audit:
            return
        current = dict(job) if job else None
        with closing(DropboxClient(cfg["app_key"], cfg["refresh_token"])) as client:
            try:
                if client.account() != cfg["account_id"]:
                    raise DropboxError("Dropbox account identity changed. Reconnect the intended account.", "action")
                self.connection_checked()
            except (DropboxError, OSError, KeyError, Timeout) as failure:
                self._failure(current, failure)
                return
            if current:
                try:
                    self._process(current,root,client,cfg)
                except (DropboxError,OSError,KeyError,Timeout) as failure:
                    self._failure(current,failure)
                    if isinstance(failure,DropboxError) and failure.kind == "throttle":
                        return
            if audit:
                try:
                    self._inventory(client,cfg,health)
                except (DropboxError,OSError,KeyError,Timeout) as failure:
                    self._failure(None,failure)

    def _failure(self, job, exc):
        error = exc if isinstance(exc, DropboxError) else DropboxError("Local archive or Dropbox metadata unavailable. Check storage and retry.")
        if error.kind == "throttle":
            with self.ledger.connection() as db:
                db.execute("UPDATE dropbox_health SET service_after=?", (time.time() + error.delay,))
        if not job:
            with self.ledger.connection() as db:
                db.execute("UPDATE dropbox_health SET inventory_error=?,audit_after=?,cursor=NULL,inventory_count=0",
                           (str(error), time.time() + max(300, error.delay)))
            return
        key = job["object_key"]
        attempts = job["attempts"] + 1
        status = {"action": "action_required", "verification": "verification_failed",
                  "conflict": "action_required"}.get(error.kind, "upload_failed")
        delay = max(error.delay, min(3600, 30 * 2 ** min(10, attempts)))
        if error.kind in ("missing", "session"):
            self._update(key, session_id=None, upload_offset=0)
        self._update(key, status=status, attempts=attempts, error=str(error),
                     retry_at=time.time() + (max(DAY, delay) if status in ("verification_failed", "action_required") else delay))

    def status(self, offset=0):
        root = self.config.get_settings()["base_archive_path"]
        cfg = self.config.get_dropbox()
        with self.ledger.connection() as db:
            db.execute("BEGIN")
            counts = dict(db.execute("SELECT status,count(*) FROM dropbox_jobs GROUP BY status"))
            rows = [dict(r) for r in db.execute("""SELECT object_key,destination,observed_path,status,error,bytes,retry_at,
                (error IS ? OR error IS ?) AS ambiguous FROM dropbox_jobs ORDER BY (status='verified'),retry_at DESC,object_key
                LIMIT 100 OFFSET ?""",(AMBIGUOUS,RESTORED,max(0,offset)))]
            pending, last = db.execute("""SELECT coalesce(sum(CASE WHEN status NOT IN ('verified','moved') THEN bytes END),0),
                max(verified_at) FROM dropbox_jobs""").fetchone()
            health = dict(db.execute("SELECT last_connection,unknown_remote,inventory_error FROM dropbox_health").fetchone())
            unknown_rows = [dict(r) for r in db.execute(
                "SELECT path FROM dropbox_unknown WHERE working=0 ORDER BY path_key,remote_id LIMIT 100 OFFSET ?",
                (max(0,offset),))]
            unknown_total = db.execute("SELECT count(*) FROM dropbox_unknown WHERE working=0").fetchone()[0]
            source = db.execute("SELECT folder FROM dropbox_inventory_source WHERE id=1").fetchone()
            local = self.archive._root_name(root) if root else ""
            downloaded, verified = db.execute("""SELECT count(*),coalesce(sum(status='verified'),0)
                FROM archive_objects WHERE root=? AND last_verified IS NOT NULL""", (local,)).fetchone()
            detached = db.execute("""SELECT count(*) FROM dropbox_jobs WHERE account<>? OR app_key<>?
                OR root<>? OR (remote_id IS NULL AND folder<>?)""",
                (cfg["account_id"],cfg["app_key"],local,cfg["root"])).fetchone()[0]
        try:
            usage = shutil.disk_usage(root) if root else None
        except OSError:
            usage = None
        return dict(counts=counts, total_rows=sum(counts.values()), rows=rows, pending_bytes=pending, last_upload=last, **health,
                    unknown_rows=unknown_rows,unknown_total_rows=unknown_total,unknown_folder=source[0] if source else None,
                    local_free=usage.free if usage else None, local_used=usage.used if usage else None,
                    storage_low=usage is not None and usage.free < STORAGE_RESERVE,
                    connection_warning=(f"{detached} recording(s) are bound to a different archive or Dropbox connection."
                                        if detached else None), local_verified=verified, downloaded=downloaded)
