"""Crash-recoverable recording publication. A destination is always created without replacement."""
import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
import uuid
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from filelock import FileLock

from file_manager import (ArchivePathError, FileManager, FileValidationError,
                          checked_path, checked_root, checksum, is_alias, require_download_space, sync_directory)


SCHEMA = """
CREATE TABLE IF NOT EXISTS archive_roots (
    root TEXT PRIMARY KEY, device TEXT NOT NULL, inode TEXT NOT NULL, scanned REAL);
CREATE TABLE IF NOT EXISTS archive_objects (
    root TEXT NOT NULL, object_key TEXT NOT NULL, account_id TEXT NOT NULL, host_id TEXT NOT NULL,
    meeting_id TEXT NOT NULL, file_id TEXT NOT NULL, recorded_date TEXT NOT NULL, topic TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ready', attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL,
    expected_size INTEGER, destination TEXT, stage TEXT, stage_inode TEXT, size INTEGER, sha256 TEXT,
    last_verified REAL, error TEXT, legacy_note TEXT,
    PRIMARY KEY(root, object_key), UNIQUE(root, destination));
CREATE INDEX IF NOT EXISTS archive_host ON archive_objects(root, account_id, host_id, status);
CREATE INDEX IF NOT EXISTS archive_identity ON archive_objects(object_key, status);
CREATE TABLE IF NOT EXISTS archive_inventory (
    root TEXT NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL, PRIMARY KEY(root,path));
CREATE INDEX IF NOT EXISTS archive_sizes ON archive_inventory(root,size);
CREATE TABLE IF NOT EXISTS archive_verified (
    root TEXT NOT NULL, object_key TEXT NOT NULL, destination TEXT NOT NULL, size INTEGER NOT NULL,
    sha256 TEXT NOT NULL, PRIMARY KEY(root,object_key));
CREATE INDEX IF NOT EXISTS archive_verified_hash ON archive_verified(root,sha256);
CREATE TABLE IF NOT EXISTS archive_candidates (
    root TEXT NOT NULL, path TEXT NOT NULL, object_key TEXT, reason TEXT NOT NULL,
    PRIMARY KEY(root,path));
CREATE TABLE IF NOT EXISTS archive_schema (version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS archive_installation (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), id TEXT NOT NULL);
"""


class ArchiveStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path).absolute()
        with self._db() as conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT OR IGNORE INTO archive_installation VALUES(1,?)", (uuid.uuid4().hex,))
            install_id = conn.execute("SELECT id FROM archive_installation WHERE singleton=1").fetchone()[0]
            owner = f"{install_id}\n{os.path.normcase(str(self.db_path.resolve()))}".encode("utf-8")
            self._owner = hashlib.sha256(owner).hexdigest().encode("ascii")
            if conn.execute("INSERT OR IGNORE INTO archive_schema VALUES(1)").rowcount:
                conn.execute("""INSERT OR IGNORE INTO archive_verified
                    SELECT root,object_key,destination,size,sha256 FROM archive_objects
                    WHERE status='verified' AND sha256 IS NOT NULL""")
            if conn.execute("INSERT OR IGNORE INTO archive_schema VALUES(2)").rowcount:
                conn.execute("ALTER TABLE archive_objects ADD COLUMN stage_directory TEXT")
                conn.execute("""UPDATE archive_objects SET status='unverified',retry_at=0,
                    error='Confirm the provider file size to verify this earlier local copy.'
                    WHERE status IN ('verified','validated') AND expected_size IS NULL""")
                conn.execute("""UPDATE archive_objects SET status='recheck',retry_at=0,
                    error='Recheck audio tracks and physical ownership from the prior installation.'
                    WHERE status='verified'""")
                conn.execute("""UPDATE archive_objects SET status='recheck_stage',retry_at=0
                    WHERE status='validated'""")
            if conn.execute("INSERT OR IGNORE INTO archive_schema VALUES(3)").rowcount:
                conn.execute("ALTER TABLE archive_objects ADD COLUMN published_device TEXT")
                conn.execute("ALTER TABLE archive_objects ADD COLUMN published_inode TEXT")
                conn.execute("""CREATE UNIQUE INDEX archive_physical_identity
                    ON archive_objects(root,published_device,published_inode) WHERE status='verified'""")
            if conn.execute("INSERT OR IGNORE INTO archive_schema VALUES(4)").rowcount:
                # A matching hash can describe audio accepted by an older decoder
                # despite reported errors. Withdraw those receipts before serving counts.
                conn.execute("""UPDATE archive_objects SET status=CASE
                    WHEN coalesce(expected_size,0)<=0 THEN 'unverified'
                    WHEN status='validated' THEN 'recheck_stage' ELSE 'recheck' END,
                    retry_at=0, error=CASE WHEN coalesce(expected_size,0)<=0
                    THEN 'Confirm the provider file size before verifying this earlier copy.'
                    ELSE 'Recheck this earlier copy for decoder errors.' END
                    WHERE status IN ('verified','validated')""")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.db_path, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                yield conn

    @staticmethod
    def _root_name(root):
        return os.path.normcase(str(Path(root).absolute()))

    def _root(self, root):
        path = checked_root(root)
        info = path.stat()
        marker = (str(info.st_dev), str(info.st_ino))
        with self._db() as conn:
            name = self._root_name(path)
            conn.execute("INSERT OR IGNORE INTO archive_roots(root,device,inode) VALUES(?,?,?)",
                         (name, *marker))
            bound = conn.execute("SELECT device,inode FROM archive_roots WHERE root=?", (name,)).fetchone()
            if tuple(bound) != marker:
                raise ArchivePathError("Archive storage identity changed; verify the mounted volume")
        if not info.st_ino:
            raise ArchivePathError("Archive storage must expose a stable root directory ID.")
        # A copy of the archive has a new physical root, including when old binding
        # files came along in the copy. Independent DBs targeting one root must agree.
        identity = hashlib.sha256("/".join(marker).encode("ascii")).hexdigest()
        binding = checked_path(path, ".zoom-capture-owner-" + identity)
        if binding.is_file() and binding.stat().st_size == len(self._owner):
            with binding.open("rb") as stream:
                digest = stream.read(len(self._owner) + 1)
            if digest == self._owner and binding.stat().st_nlink == 1:
                return path
        # Serialize first use by multiple jobs in one state. Across independent
        # installations exclusive creation still refuses to replace a competing file.
        with FileLock(str(self.db_path) + ".archive-binding.lock", timeout=60, mode=0o600):
            self._claim_binding(binding)
        return path

    def _claim_binding(self, binding):
        try:
            fd = os.open(binding, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if not binding.is_file() or binding.stat().st_nlink != 1 or binding.stat().st_size != len(self._owner):
                raise ArchivePathError("Archive owner binding is incomplete. Recover using a separate archive copy.") from None
            if binding.read_bytes() != self._owner:
                raise ArchivePathError("Archive belongs to a different state database or state location. Use a dedicated archive.")
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(self._owner)
                stream.flush()
                os.fsync(stream.fileno())
            sync_directory(binding.parent)

    def _lock(self, key):
        # Kernel-backed locks release on process death. Sharding bounds the number of lock files.
        return FileLock(str(self.db_path) + ".archive-" + key[:2] + ".lock", timeout=60, mode=0o600)

    @staticmethod
    def _identity_key(ids):
        if not all(isinstance(i, str) and i.strip() for i in ids):
            raise ValueError("Stable tenant, host, meeting and recording identifiers are required")
        return hashlib.sha256(json.dumps(ids, ensure_ascii=True).encode()).hexdigest()

    def invalidate_evidence(self, account_id, host_id, meeting_id, file_id):
        """Conflicting authoritative sizes retire the proof, while keeping the bytes and digest."""
        key = self._identity_key((account_id, host_id, meeting_id, file_id))
        with self._lock(key), self._db() as conn:
            conn.execute("""UPDATE archive_objects SET expected_size=NULL,status='unverified',retry_at=0,
                error='Conflicting Zoom file sizes. Refresh authoritative metadata before verifying these bytes.'
                WHERE object_key=?""", (key,))

    @staticmethod
    def _boundary(phase):
        """Fault-injection point at a durable filesystem/SQLite boundary."""

    def _update(self, root, key, **fields):
        with self._db() as conn:
            conn.execute("UPDATE archive_objects SET " + ", ".join(f"{field}=?" for field in fields)
                         + " WHERE root=? AND object_key=?", (*fields.values(), self._root_name(root), key))

    def _row(self, root, key):
        with self._db() as conn:
            row = conn.execute("SELECT * FROM archive_objects WHERE root=? AND object_key=?",
                               (self._root_name(root), key)).fetchone()
            return dict(row)

    def _stage(self, root, row):
        if not row["stage"]:
            return None
        path = checked_path(root, row["stage"])
        pattern = r"\.zc-" + row["object_key"][:20] + r"-[a-f0-9]{32}\.part"
        if not re.fullmatch(pattern, path.name):
            raise ArchivePathError("Unexpected stage ownership in archive state")
        return path

    @staticmethod
    def _directory_id(directory):
        info = directory.stat()
        return f"{info.st_dev}/{info.st_ino}" if info.st_ino else None

    def _retire_candidate(self, root, row, reason, *, owner=True):
        """Release the active slot and retain previously written bytes for review."""
        stage = self._stage(root, row)
        with self._db() as conn:
            if stage and stage.is_file():
                conn.execute("INSERT OR REPLACE INTO archive_candidates VALUES(?,?,?,?)",
                             (row["root"], row["stage"], row["object_key"] if owner else None, reason))
            conn.execute("""UPDATE archive_objects SET stage=NULL,stage_inode=NULL,stage_directory=NULL,
                         status='retry',retry_at=0,error=? WHERE root=? AND object_key=?""",
                         (reason, row["root"], row["object_key"]))
        if stage:
            self._remove_empty_attempt(stage, row)

    def _remove_empty_attempt(self, stage, row):
        directory = stage.parent
        if (row["stage_directory"] and directory.name == stage.stem and directory.is_dir()
                and self._directory_id(directory) == row["stage_directory"] and not any(directory.iterdir())):
            directory.rmdir()
            sync_directory(directory.parent)

    def _owned_publication_link(self, stage, row, dest):
        return bool(os.name == "posix" and stage and stage.is_file() and stage.samefile(dest)
                    and row["stage_inode"] == str(dest.stat().st_ino)
                    and (not row["stage_directory"]
                         or row["stage_directory"] == self._directory_id(stage.parent)))

    def _clear_committed_stage(self, root, row, dest):
        stage = self._stage(root, row)
        if stage is None:
            return
        self._boundary("before_cleanup")
        if stage.is_file():
            if not self._owned_publication_link(stage, row, dest):
                # A restored or replaced candidate may have independent value.
                with self._db() as conn:
                    conn.execute("INSERT OR REPLACE INTO archive_candidates VALUES(?,?,?,?)",
                                 (row["root"], row["stage"], None, "Separate private file retained after publication."))
            else:
                stage.unlink()
                sync_directory(stage.parent)
        self._remove_empty_attempt(stage, row)
        self._boundary("stage_released")
        self._update(root, row["object_key"], stage=None, stage_inode=None, stage_directory=None)
        if not stage.exists():
            with self._db() as conn:
                conn.execute("DELETE FROM archive_candidates WHERE root=? AND path=?", (row["root"], row["stage"]))
        self._boundary("cleanup_committed")

    def _complete(self, root, row, dest, *, cleanup=True):
        if not row["expected_size"]:
            raise FileValidationError("A positive provider file size is required for verified status.")
        stage = self._stage(root, row)
        info = dest.stat()
        linked_stage = self._owned_publication_link(stage, row, dest)
        if info.st_nlink != (2 if linked_stage else 1):
            self._update(root, row["object_key"], status="retry", retry_at=0,
                         error="Shared physical file. Restore independent copies for each recording.")
            raise FileValidationError("Archive ownership is ambiguous because this file has other hard links.")
        if not info.st_ino:
            raise ArchivePathError("Storage does not expose a stable physical file ID for this recording.")
        with self._db() as conn:
            key = (row["root"], row["object_key"])
            physical = (str(info.st_dev), str(info.st_ino))
            relative = str(dest.relative_to(root))
            conn.execute("BEGIN IMMEDIATE")
            occupied = conn.execute("""SELECT 1 FROM archive_objects WHERE root=? AND object_key<>?
                AND (destination=? OR (status='verified' AND published_device=? AND published_inode=?))""",
                (*key, relative, *physical)).fetchone()
            if occupied:
                conn.execute("""UPDATE archive_objects SET status='retry',retry_at=0,
                    error='Another recording owns this physical file. Restore independent copies.'
                    WHERE root=? AND object_key=?""", key)
            else:
                conn.execute("""UPDATE archive_objects SET status='verified',error=NULL,retry_at=NULL,
                    last_verified=?,destination=?,published_device=?,published_inode=? WHERE root=? AND object_key=?""",
                    (time.time(), relative, *physical, *key))
                conn.execute("""INSERT INTO archive_verified(root,object_key,destination,size,sha256)
                    SELECT root,object_key,destination,size,sha256 FROM archive_objects WHERE root=? AND object_key=?
                    ON CONFLICT(root,object_key) DO UPDATE SET destination=excluded.destination,
                    size=excluded.size,sha256=excluded.sha256""", key)
        if occupied:
            raise FileValidationError("Another recording owns this physical file. Restore independent copies.")
        self._boundary("verified")
        if cleanup:
            self._clear_committed_stage(root, row, dest)

    @staticmethod
    def _matches(path, row, expected_size=None):
        return bool(path and row["sha256"] and path.is_file() and
                    (expected_size is None or row["size"] == expected_size) and
                    path.stat().st_size == row["size"] and checksum(path) == row["sha256"])

    def _publish(self, root, row):
        try:
            return self._publish_validated(root, row)
        except OSError as exc:
            self._update(root, row["object_key"], retry_at=time.time() + 60, error=type(exc).__name__)
            raise

    def _publish_validated(self, root, row):
        stage = self._stage(root, row)
        dest = checked_path(root, row["destination"])
        if (os.name == "nt" and stage is not None and not stage.exists()
                and self._matches(dest, row, row["expected_size"])):
            if row["stage_inode"] == str(dest.stat().st_ino) and dest.stat().st_ino:
                self._complete(root, row, dest)
                return dest
        if self._matches(stage, row, row["expected_size"]):
            if stage.stat().st_nlink != 1 and not (
                    dest.is_file() and dest.samefile(stage) and stage.stat().st_nlink == 2):
                self._retire_candidate(root, row, "Shared stage retained for ownership review.")
                return None
            # A new file appearing in a previously reserved slot must never be overwritten.
            while True:
                try:
                    if os.name == "nt":
                        # Windows rename is atomic on-volume and always refuses an existing target.
                        os.rename(stage, dest)
                    else:
                        os.link(stage, dest)
                except FileExistsError:
                    if os.path.samefile(stage, dest):
                        break
                    stem = FileManager.sanitize_filename(dest.stem, 205)
                    dest = dest.with_name(f"{stem}-{uuid.uuid4().hex[:12]}.m4a")
                    self._update(root, row["object_key"], destination=str(dest.relative_to(root)),
                                 legacy_note="An occupied archive destination was preserved")
                else:
                    break
            sync_directory(dest.parent)
            self._boundary("published")
            if not self._matches(dest, row, row["expected_size"]):
                self._retire_candidate(root, row, "Published readback differs from the validated candidate. Inspect storage.")
                return None
            self._complete(root, row, dest)
            return dest
        self._retire_candidate(root, row, "Staged audio is missing or damaged. Inspect retained candidates.")

    def _validate_private(self, root, row):
        """Repeatable before any receipt write. Never delete a stage on failure."""
        stage = self._stage(root, row)
        if not stage or not stage.is_file():
            self._retire_candidate(root, row, "Transfer interrupted before a local candidate was available.")
            return None
        previous_hash_matches = bool(row["sha256"] and self._matches(stage, row, row["expected_size"]))
        if row["sha256"] and not previous_hash_matches:
            self._retire_candidate(root, row, "Candidate differs from the saved digest or provider byte count. Retained for review.")
            return None
        if not previous_hash_matches and (
                row["stage_directory"] != self._directory_id(stage.parent) or not row["stage_directory"]):
            self._retire_candidate(root, row, "Unconfirmed private file ownership. Inspect the retained bytes.", owner=False)
            return None
        size = stage.stat().st_size
        if stage.stat().st_nlink != 1 or row["expected_size"] is not None and size != row["expected_size"]:
            self._retire_candidate(root, row, "Candidate size or physical ownership differs. Retained for review.")
            return None
        with stage.open("rb+") as stream:
            os.fsync(stream.fileno())
        sync_directory(stage.parent)
        self._boundary("synced")
        try:
            FileManager(root).validate_m4a(stage)
        except FileValidationError as exc:
            self._retire_candidate(root, row, str(exc))
            return None
        self._boundary("decoded")
        digest = checksum(stage)
        self._boundary("hashed")
        fields = dict(size=size, sha256=digest, stage_inode=str(stage.stat().st_ino),
                      stage_directory=self._directory_id(stage.parent))
        if not row["expected_size"]:
            self._update(root, row["object_key"], status="unverified", retry_at=time.time() + 900,
                         error="Private audio retained. Refresh Zoom file details to confirm its byte count.", **fields)
            with self._db() as conn:
                conn.execute("INSERT OR REPLACE INTO archive_candidates VALUES(?,?,?,?)",
                             (row["root"],row["stage"],row["object_key"],"Awaiting the provider's file size."))
            return None
        self._boundary("before_validation_commit")
        self._update(root, row["object_key"], status="validated", **fields)
        self._boundary("validated")
        return self._publish(root, self._row(root, row["object_key"]))

    def _recover(self, root, row):
        key = row["object_key"]
        if row["status"] in ("verified", "recheck"):
            dest = checked_path(root, row["destination"])
            if self._matches(dest, row, row["expected_size"]):
                if row["status"] == "recheck":
                    return self._adopt(root, row, dest, row)
                try:
                    self._complete(root, row, dest)
                except FileValidationError:
                    return None
                else:
                    return dest
            self._update(root, key, status="retry", error="Published audio is missing or damaged", retry_at=0)
            if row["stage"] and self._stage(root, row).is_file():
                return self._validate_private(root, row)
        elif row["status"] == "validated":
            return self._publish(root, row)
        elif row["stage"]:
            if row["status"] == "unverified" and not row["expected_size"]:
                if not self._stage(root, row).is_file() and not checked_path(root, row["destination"]).is_file():
                    self._retire_candidate(root, row, "Private candidate is missing. Restore it or retry transfer.")
                return None
            if row["status"] in ("recheck_stage", "unverified"):
                dest = checked_path(root, row["destination"])
                stage = self._stage(root, row)
                if self._matches(dest, row, row["expected_size"]) and (
                    stage.is_file() and stage.samefile(dest) or
                    not stage.exists() and row["stage_inode"] == str(dest.stat().st_ino)
                ):
                    return self._adopt(root, row, dest, row)
            return self._validate_private(root, row)
        elif row["status"] == "unverified" and not row["expected_size"]:
            return None
        if row["last_verified"] is not None:
            return self._find_moved(root, row)

    def _adopt(self, root, row, dest, receipt, *, cleanup=True):
        """A restored or earlier-version receipt must pass the current decoder."""
        try:
            FileManager(root).validate_m4a(dest)
        except FileValidationError as exc:
            self._update(root, row["object_key"], status="retry", retry_at=0, error=str(exc))
            return None
        self._update(root, row["object_key"], size=receipt["size"], sha256=receipt["sha256"])
        try:
            self._complete(root, row, dest, cleanup=cleanup)
        except FileValidationError:
            return None
        return dest

    def _find_moved(self, root, row):
        # Verified identity + unambiguous content. Never choose another object's file.
        with self._db() as conn:
            verified = conn.execute("SELECT destination,size,sha256 FROM archive_verified WHERE root=? AND object_key=?",
                                    (row["root"], row["object_key"])).fetchone()
            if not verified or not row["expected_size"] or verified["size"] != row["expected_size"]:
                return None
            dest = checked_path(root, verified["destination"])
            if self._matches(dest, verified) and dest.stat().st_nlink == 1:
                return self._adopt(root, row, dest, verified)
            other = conn.execute("""SELECT 1 FROM archive_verified WHERE root=? AND sha256=?
                AND object_key<>? LIMIT 1""", (row["root"], verified["sha256"], row["object_key"])).fetchone()
            if other:
                return None
            candidates = conn.execute("""SELECT i.path FROM archive_inventory i
                WHERE i.root=? AND i.size=? AND NOT EXISTS (SELECT 1 FROM archive_objects a
                WHERE a.root=i.root AND a.destination=i.path AND a.object_key<>?)""",
                (row["root"], verified["size"], row["object_key"])).fetchall()
        match = None
        for candidate in candidates:
            path = checked_path(root, candidate[0])
            if self._matches(path, verified) and path.stat().st_nlink == 1:
                if match:
                    return None
                match = path
        if match:
            return self._adopt(root, row, match, verified)

    def _previous_root_copy(self, root, row):
        if not row["expected_size"]:
            return None
        with self._db() as conn:
            copies = conn.execute("""SELECT destination,size,sha256 FROM archive_verified
                WHERE object_key=? AND root<>?
                AND destination NOT IN (SELECT destination FROM archive_objects WHERE root=?
                AND destination IS NOT NULL AND object_key<>?)""",
                (row["object_key"], row["root"], row["root"], row["object_key"])).fetchall()
        for old in copies:
            dest = checked_path(root, old["destination"])
            if self._matches(dest, old, row["expected_size"]):
                if dest.stat().st_nlink != 1:
                    self._update(root, row["object_key"], status="retry", retry_at=0,
                                 error="Restored file has other hard links. Restore independent copies for each recording.")
                    continue
                return self._adopt(root, row, dest, old)

    def _recover_identity(self, root, key):
        row = self._row(root, key)
        if row["status"] == "cloud_only":
            return None
        existing = self._recover(root, row)
        if existing:
            return existing
        row = self._row(root, key)
        if not row["stage"]:
            return self._previous_root_copy(root, row) or self._restored_candidate(root, row)

    def capture(self, account_id, host_id, meeting_id, file_id, archive_root, account_name,
                recorded_date, topic, expected_size, download):
        ids = (account_id, host_id, meeting_id, file_id)
        key = self._identity_key(ids)
        if expected_size is not None and (type(expected_size) is not int or expected_size < 0):
            raise ValueError("Invalid recording size")
        expected_size = expected_size or None
        root = self._root(archive_root)
        with self._lock(key):
            with self._db() as conn:
                if expected_size is None:
                    known = conn.execute("""SELECT expected_size FROM archive_objects WHERE object_key=?
                        AND expected_size IS NOT NULL ORDER BY last_verified DESC LIMIT 1""", (key,)).fetchone()
                    expected_size = known[0] if known else None
                else:
                    # A changed source supersedes historical receipts at every previously used root.
                    conn.execute("""UPDATE archive_objects SET status='retry',error='Source size changed',
                        retry_at=0 WHERE object_key=? AND status IN ('verified','cloud_only') AND size<>?""", (key, expected_size))
                    conn.execute("""UPDATE archive_objects SET expected_size=?
                        WHERE object_key=? AND expected_size IS NOT ?""", (expected_size, key, expected_size))
                conn.execute("""INSERT INTO archive_objects
                    (root,object_key,account_id,host_id,meeting_id,file_id,recorded_date,topic,expected_size)
                    VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(root,object_key)
                    DO UPDATE SET expected_size=excluded.expected_size,topic=excluded.topic""",
                    (self._root_name(root), key, *ids, recorded_date.isoformat(), topic, expected_size))
                retained = conn.execute("SELECT status FROM archive_objects WHERE root=? AND object_key=?",
                                        (self._root_name(root), key)).fetchone()
                if retained[0] == "cloud_only":
                    return "cloud_only", None
            existing = self._recover_identity(root, key)
            if existing:
                if expected_size is None or expected_size == existing.stat().st_size:
                    return "verified", existing
                self._update(root, key, status="retry", retry_at=0, error="Source size changed")
            # Re-read because recovery may have retired or completed a stage.
            row = self._row(root, key)
            if row["status"] == "unverified" and not expected_size:
                raise FileValidationError(row["error"])
            require_download_space(root, expected_size)
            manager = FileManager(str(root))
            legacy = manager.get_target_path(recorded_date, account_name, topic)
            destination = legacy.with_name(f"{legacy.stem}-{key[:20]}.m4a")
            note = row["legacy_note"]
            if os.path.lexists(legacy):
                note = "A pre-existing filename without verified ownership was preserved"
            if os.path.lexists(destination):
                destination = destination.with_name(f"{destination.stem}-{uuid.uuid4().hex[:12]}.m4a")
                note = "A pre-existing archive destination was preserved"
            # Reserve a private namespace before allowing the transfer to create its file.
            # A prior release recorded only its intended filename before the exclusive open.
            attempt = f".zc-{key[:20]}-{uuid.uuid4().hex}"
            directory = destination.parent / attempt
            directory.mkdir(mode=0o700)
            sync_directory(directory.parent)
            stage = directory / (attempt + ".part")
            directory_id = self._directory_id(directory)
            if not directory_id:
                raise ArchivePathError("Archive storage must supply stable file identifiers for recovery.")
            self._update(root, key, status="downloading", attempts=row["attempts"] + 1, retry_at=None,
                         destination=str(destination.relative_to(root)), stage=str(stage.relative_to(root)),
                         stage_directory=directory_id, stage_inode=None, sha256=None, size=None,
                         error=None, legacy_note=note)
            try:
                self._boundary("writing")
                download(stage)
            except Exception as exc:
                # A local writer can fail on its final flush after all bytes reached
                # the file. Keep the owned slot so a restart can sync and revalidate.
                local_failure = isinstance(exc, OSError) and not isinstance(exc, FileExistsError)
                if not (local_failure and expected_size and stage.is_file()
                        and stage.stat().st_size == expected_size):
                    self._retire_candidate(root, self._row(root, key), type(exc).__name__,
                                           owner=not isinstance(exc, FileExistsError))
                delay = max(60, getattr(exc, "retry_after", 0))
                self._update(root, key, retry_at=time.time() + delay, error=type(exc).__name__)
                raise
            self._boundary("transfer_complete")
            final = self._validate_private(root, self._row(root, key))
            if final is None:
                raise FileValidationError(self._row(root, key)["error"] or "Audio could not be verified.")
            return "downloaded", final

    def _restored_candidate(self, root, row):
        with self._db() as conn:
            prior = conn.execute("""SELECT * FROM archive_objects WHERE root<>? AND object_key=?
                AND stage IS NOT NULL ORDER BY (status='validated') DESC""",
                (row["root"], row["object_key"])).fetchall()
        for old in prior:
            stage = self._stage(root, old)
            dest = checked_path(root, old["destination"])
            with self._db() as conn:
                occupied = conn.execute("""SELECT 1 FROM archive_objects WHERE root=? AND destination=?
                    AND object_key<>?""", (row["root"], old["destination"], row["object_key"])).fetchone()
            attested = (old["status"] in {"validated", "unverified", "recheck_stage"} and row["expected_size"]
                        and row["expected_size"] == old["size"] and old["sha256"])
            if not stage.is_file():
                if not occupied and attested and self._matches(dest, old, row["expected_size"]) and dest.stat().st_nlink == 1:
                    return self._adopt(root, row, dest, old)
                continue
            directory_id = self._directory_id(stage.parent)
            same_directory = bool(directory_id and old["stage_directory"] == directory_id)
            if not same_directory and not (attested and self._matches(stage, old, row["expected_size"])):
                continue
            # Only a stable private directory or a previously validated hash can bind restored bytes.
            if occupied:
                stem = FileManager.sanitize_filename(dest.stem, 205)
                dest = dest.with_name(f"{stem}-{uuid.uuid4().hex[:12]}.m4a")
            self._update(root, row["object_key"], status="recheck_stage" if attested else "downloading",
                         destination=str(dest.relative_to(root)), stage=old["stage"], stage_directory=directory_id,
                         stage_inode=str(stage.stat().st_ino), size=old["size"], sha256=old["sha256"])
            return self._recover(root, self._row(root, row["object_key"]))

    def reconcile(self, archive_root, account_id, host_id):
        root = self._root(archive_root)
        name = self._root_name(root)
        with self._db() as conn:
            keys = conn.execute("""SELECT object_key FROM archive_objects WHERE root=?
                AND account_id=? AND host_id=?""", (name, account_id, host_id)).fetchall()
            moved_roots = conn.execute("""SELECT a.* FROM archive_objects a WHERE a.root<>?
                AND a.account_id=? AND a.host_id=?
                AND NOT EXISTS (SELECT 1 FROM archive_objects b WHERE b.root=? AND b.object_key=a.object_key)
                GROUP BY a.object_key""", (name, account_id, host_id, name)).fetchall()
        for prior in moved_roots:
            key = prior["object_key"]
            with self._lock(key):
                with self._db() as conn:
                    conn.execute("""INSERT OR IGNORE INTO archive_objects
                        (root,object_key,account_id,host_id,meeting_id,file_id,recorded_date,topic,
                         expected_size,status,retry_at,error) VALUES(?,?,?,?,?,?,?,?,?,'retry',0,?)""",
                        (name,key,account_id,host_id,prior["meeting_id"],prior["file_id"],
                         prior["recorded_date"],prior["topic"],prior["expected_size"],"Archive root changed"))
                keys.append((key,))
        counts = {}
        for (key,) in keys:
            with self._lock(key):
                self._recover_identity(root, key)
                state = self._row(root, key)["status"]
                counts[state] = counts.get(state, 0) + 1
        return counts

    def retry_dates(self, archive_root, account_id, host_id):
        with self._db() as conn:
            rows = conn.execute("""SELECT DISTINCT recorded_date FROM archive_objects WHERE root=?
                AND account_id=? AND host_id=? AND status NOT IN ('verified','cloud_only') AND COALESCE(retry_at,0)<=?
                ORDER BY recorded_date""", (self._root_name(archive_root), account_id, host_id, time.time()))
            return [date.fromisoformat(r[0]) for r in rows]

    def recover_known(self, archive_root):
        """Reconcile local identities using the most recent inventory, even when Zoom is offline."""
        with self._db() as conn:
            hosts = conn.execute("SELECT DISTINCT account_id,host_id FROM archive_objects").fetchall()
        for account_id, host_id in hosts:
            self.reconcile(archive_root, account_id, host_id)

    def recover_archive(self, archive_root):
        """Reconcile all known local identities and refresh physical counts before returning."""
        self.scan(archive_root)
        self.recover_known(archive_root)
        self.scan(archive_root)
        return self.summary(archive_root)

    def list_objects(self, archive_root, limit=50, offset=0, segment_day=None):
        with self._db() as conn:
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(provider_files)")}
            join = ""
            times = "NULL AS meeting_start, NULL AS segment_start"
            reported_day = "a.recorded_date"
            if {"meeting_start", "segment_start"} <= columns:
                join = """LEFT JOIN provider_files f ON f.account=a.account_id AND f.host=a.host_id
                           AND f.meeting=a.meeting_id AND f.file=a.file_id"""
                times = "f.meeting_start, f.segment_start"
                reported_day = "COALESCE(substr(f.segment_start,1,10),a.recorded_date)"
            return [dict(row) for row in conn.execute(f"""SELECT a.account_id,a.host_id,a.meeting_id,a.file_id,
                a.recorded_date,a.topic,a.destination,a.status,a.size,a.expected_size,a.last_verified,a.error,a.legacy_note,
                a.attempts,a.retry_at,{times}
                FROM archive_objects a {join} WHERE a.root=? AND (? IS NULL OR {reported_day}=?)
                ORDER BY a.recorded_date DESC,a.object_key LIMIT ? OFFSET ?""",
                (self._root_name(archive_root), segment_day, segment_day, min(max(1, limit), 200), max(0, offset)))]

    def list_recovery(self, archive_root, limit=50, offset=0):
        with self._db() as conn:
            return [dict(row) for row in conn.execute("""SELECT path,reason FROM archive_candidates
                WHERE root=? ORDER BY path LIMIT ? OFFSET ?""",
                (self._root_name(archive_root), min(max(1, limit), 200), max(0, offset)))]

    def list_legacy(self, archive_root, limit=50, offset=0):
        with self._db() as conn:
            return [dict(row) for row in conn.execute("""SELECT path,size FROM archive_inventory i
                WHERE root=? AND NOT EXISTS (SELECT 1 FROM archive_objects a
                WHERE a.root=i.root AND a.destination=i.path AND a.status='verified')
                ORDER BY path LIMIT ? OFFSET ?""",
                (self._root_name(archive_root), min(max(1, limit), 200), max(0, offset)))]

    def scan(self, archive_root):
        """Inventory on operator/worker request and check each tracked public receipt."""
        root = self._root(archive_root)
        name = self._root_name(root)
        entries = []
        private = set()
        spellings = {}
        root_device = root.stat().st_dev
        def folded(text):
            return unicodedata.normalize("NFC", text).casefold()
        def failed(error):
            raise error
        for current, dirs, names in os.walk(root, followlinks=False, onerror=failed):
            directory = Path(current)
            dirs[:] = [d for d in dirs if not is_alias(directory / d)
                       and (directory / d).stat().st_dev == root_device]
            for filename in names:
                path = directory / filename
                if filename.lower().endswith(".m4a") and not is_alias(path) and path.is_file():
                    relative = str(path.relative_to(root))
                    entries.append((name, relative, path.stat().st_size))
                    spellings.setdefault(folded(relative), []).append(relative)
                elif (re.fullmatch(r"\.zc-[0-9a-f]{20}-[0-9a-f]{32}\.part", filename)
                      and not is_alias(path) and path.is_file()):
                    private.add(str(path.relative_to(root)))
        with self._db() as conn:
            keys = conn.execute("""SELECT object_key FROM archive_objects
                WHERE root=? AND status IN ('verified','recheck')""", (name,)).fetchall()
        for (key,) in keys:
            with self._lock(key):
                row = self._row(root, key)
                if row["status"] not in ("verified", "recheck"):
                    continue
                stored = row["destination"]
                old = checked_path(root, stored)
                candidates = spellings.get(folded(stored), [])
                if stored not in candidates and old.is_file():
                    matches = [p for p in candidates if old.samefile(checked_path(root, p))]
                    if len(matches) == 1:
                        stored = matches[0]
                        old = checked_path(root, stored)
                if self._matches(old, row, row["expected_size"]) and row["expected_size"]:
                    try:
                        if row["status"] == "recheck":
                            self._adopt(root, row, old, row, cleanup=False)
                        else:
                            self._complete(root, row, old, cleanup=False)
                    except FileValidationError:
                        pass  # The ownership conflict is already recorded for this identity.
                else:
                    self._update(root, key, status="retry", retry_at=0,
                                 error="Published file is missing or changed. Reconcile or restore a verified copy.")
        with self._db() as conn:
            conn.execute("DELETE FROM archive_inventory WHERE root=?", (name,))
            conn.executemany("INSERT INTO archive_inventory VALUES(?,?,?)", entries)
            for path in private:
                if checked_path(root, path).is_file():
                    conn.execute("INSERT OR IGNORE INTO archive_candidates VALUES(?,?,NULL,?)",
                                 (name, path, "Private candidate found on scan. Reconcile with its ledger or review a backup."))
            for (path,) in conn.execute("SELECT path FROM archive_candidates WHERE root=?", (name,)).fetchall():
                if path not in private and not checked_path(root, path).is_file():
                    conn.execute("DELETE FROM archive_candidates WHERE root=? AND path=?", (name,path))
            conn.execute("UPDATE archive_roots SET scanned=? WHERE root=?", (time.time(), name))
        return len(entries)

    def summary(self, archive_root):
        name = self._root_name(archive_root)
        with self._db() as conn:
            row = conn.execute("""SELECT count(*),coalesce(sum(size),0),count(distinct recorded_date),
                min(recorded_date),max(recorded_date) FROM archive_objects WHERE root=? AND status='verified'""",
                (name,)).fetchone()
            legacy = conn.execute("""SELECT count(*) FROM archive_inventory i WHERE i.root=?
                AND NOT EXISTS (SELECT 1 FROM archive_objects a WHERE a.root=i.root
                AND a.destination=i.path AND a.status='verified')""", (name,)).fetchone()[0]
            scanned = conn.execute("SELECT scanned FROM archive_roots WHERE root=?", (name,)).fetchone()
            physical = conn.execute("SELECT count(*) FROM archive_inventory WHERE root=?", (name,)).fetchone()[0]
            candidates = conn.execute("SELECT count(*) FROM archive_candidates WHERE root=?", (name,)).fetchone()[0]
            pending = conn.execute("SELECT count(*) FROM archive_objects WHERE root=? AND status NOT IN ('verified','cloud_only')",
                                   (name,)).fetchone()[0]
        return dict(total_files=row[0], total_size_bytes=row[1], total_size_human=FileManager.human_readable_size(row[1]),
                    date_folders=row[2], oldest_date=row[3], newest_date=row[4], legacy_count=legacy,
                    last_scan=scanned[0] if scanned else None,
                    physical_count=physical if scanned and scanned[0] is not None else None,
                    candidate_count=candidates, pending_count=pending)
