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
                          checked_path, checked_root, checksum, is_alias, sync_directory)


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
CREATE TABLE IF NOT EXISTS archive_schema (version INTEGER PRIMARY KEY);
"""


class ArchiveStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path).absolute()
        with self._db() as conn:
            conn.executescript(SCHEMA)
            if conn.execute("INSERT OR IGNORE INTO archive_schema VALUES(1)").rowcount:
                conn.execute("""INSERT OR IGNORE INTO archive_verified
                    SELECT root,object_key,destination,size,sha256 FROM archive_objects
                    WHERE status='verified' AND sha256 IS NOT NULL""")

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
        return path

    def _lock(self, key):
        # Kernel-backed locks release on process death. Sharding bounds the number of lock files.
        return FileLock(str(self.db_path) + ".archive-" + key[:2] + ".lock", timeout=60, mode=0o600)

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

    def _clear_stage(self, root, row):
        stage = self._stage(root, row)
        if stage and stage.exists():
            stage.unlink()
            sync_directory(stage.parent)
        if stage:
            self._update(root, row["object_key"], stage=None)

    def _complete(self, root, row, dest):
        with self._db() as conn:
            key = (row["root"], row["object_key"])
            conn.execute("""UPDATE archive_objects SET status='verified',error=NULL,retry_at=NULL,
                last_verified=?,destination=? WHERE root=? AND object_key=?""",
                (time.time(), str(dest.relative_to(root)), *key))
            conn.execute("""INSERT INTO archive_verified(root,object_key,destination,size,sha256)
                SELECT root,object_key,destination,size,sha256 FROM archive_objects WHERE root=? AND object_key=?
                ON CONFLICT(root,object_key) DO UPDATE SET destination=excluded.destination,
                size=excluded.size,sha256=excluded.sha256""", key)
        self._boundary("verified")
        self._clear_stage(root, row)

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
            self._complete(root, row, dest)
            return dest
        self._clear_stage(root, row)
        self._update(root, row["object_key"], status="retry", retry_at=0, error="Staged audio is missing or damaged")

    def _recover(self, root, row):
        key = row["object_key"]
        if row["status"] == "verified":
            dest = checked_path(root, row["destination"])
            if self._matches(dest, row, row["expected_size"]):
                self._complete(root, row, dest)
                return dest
            self._update(root, key, status="retry", error="Published audio is missing or damaged", retry_at=0)
        elif row["status"] == "validated":
            return self._publish(root, row)
        elif row["stage"]:
            self._clear_stage(root, row)
            self._update(root, key, status="retry", retry_at=0, error="Transfer interrupted")
        if row["last_verified"] is not None:
            return self._find_moved(root, row)

    def _find_moved(self, root, row):
        # Verified identity + unambiguous content. Never choose another object's file.
        with self._db() as conn:
            verified = conn.execute("SELECT size,sha256 FROM archive_verified WHERE root=? AND object_key=?",
                                    (row["root"], row["object_key"])).fetchone()
            if not verified or row["expected_size"] is not None and verified["size"] != row["expected_size"]:
                return None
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
            if self._matches(path, verified):
                if match:
                    return None
                match = path
        if match:
            self._update(root, row["object_key"], size=verified["size"], sha256=verified["sha256"])
            self._complete(root, row, match)
        return match

    def _previous_root_copy(self, root, row):
        with self._db() as conn:
            copies = conn.execute("""SELECT destination,size,sha256 FROM archive_verified
                WHERE object_key=? AND root<>?
                AND destination NOT IN (SELECT destination FROM archive_objects WHERE root=?
                AND destination IS NOT NULL AND object_key<>?)""",
                (row["object_key"], row["root"], row["root"], row["object_key"])).fetchall()
        for old in copies:
            dest = checked_path(root, old["destination"])
            if self._matches(dest, old, row["expected_size"]):
                self._update(root, row["object_key"], sha256=old["sha256"], size=old["size"])
                self._complete(root, row, dest)
                return dest

    def capture(self, account_id, host_id, meeting_id, file_id, archive_root, account_name,
                recorded_date, topic, expected_size, download):
        ids = (account_id, host_id, meeting_id, file_id)
        if not all(isinstance(i, str) and i.strip() for i in ids):
            raise ValueError("Stable tenant, host, meeting and recording identifiers are required")
        if expected_size is not None and (type(expected_size) is not int or expected_size < 0):
            raise ValueError("Invalid recording size")
        key = hashlib.sha256(json.dumps(ids, ensure_ascii=True).encode()).hexdigest()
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
                        retry_at=0 WHERE object_key=? AND status='verified' AND size<>?""", (key, expected_size))
                    conn.execute("""UPDATE archive_objects SET expected_size=?
                        WHERE object_key=? AND expected_size IS NOT ?""", (expected_size, key, expected_size))
                conn.execute("""INSERT INTO archive_objects
                    (root,object_key,account_id,host_id,meeting_id,file_id,recorded_date,topic,expected_size)
                    VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(root,object_key)
                    DO UPDATE SET expected_size=excluded.expected_size,topic=excluded.topic""",
                    (self._root_name(root), key, *ids, recorded_date.isoformat(), topic, expected_size))
            row = self._row(root, key)
            existing = self._recover(root, row)
            if not existing and row["status"] == "ready":
                existing = self._previous_root_copy(root, row)
            if existing:
                if expected_size is None or expected_size == existing.stat().st_size:
                    return "verified", existing
                self._update(root, key, status="retry", retry_at=0, error="Source size changed")
            # Re-read because recovery may have retired or completed a stage.
            row = self._row(root, key)
            manager = FileManager(str(root))
            legacy = manager.get_target_path(recorded_date, account_name, topic)
            destination = legacy.with_name(f"{legacy.stem}-{key[:20]}.m4a")
            note = row["legacy_note"]
            if os.path.lexists(legacy):
                note = "A pre-existing filename without verified ownership was preserved"
            if os.path.lexists(destination):
                destination = destination.with_name(f"{destination.stem}-{uuid.uuid4().hex[:12]}.m4a")
                note = "A pre-existing archive destination was preserved"
            stage = destination.parent / f".zc-{key[:20]}-{uuid.uuid4().hex}.part"
            self._update(root, key, status="downloading", attempts=row["attempts"] + 1, retry_at=None,
                         destination=str(destination.relative_to(root)), stage=str(stage.relative_to(root)),
                         sha256=None, size=None, error=None, legacy_note=note)
            try:
                self._boundary("writing")
                download(stage)
                if is_alias(stage) or not stage.is_file():
                    raise FileValidationError("Transfer did not produce a regular stage file")
                size = stage.stat().st_size
                if expected_size is not None and size != expected_size:
                    raise FileValidationError("Downloaded size differs from the provider size")
                manager.validate_m4a(stage)
                with stage.open("rb+") as stream:
                    os.fsync(stream.fileno())
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                sync_directory(stage.parent)
                self._update(root, key, status="validated", sha256=digest, size=size,
                             stage_inode=str(stage.stat().st_ino))
            except Exception as exc:
                # Only this randomly named stage is disposable. Never unlink the destination.
                if isinstance(exc, FileExistsError):
                    self._update(root, key, stage=None)
                else:
                    self._clear_stage(root, self._row(root, key))
                delay = max(60, getattr(exc, "retry_after", 0))
                self._update(root, key, status="retry", retry_at=time.time() + delay,
                             error=type(exc).__name__)
                raise
            self._boundary("validated")
            final = self._publish(root, self._row(root, key))
            if final is None:
                raise FileValidationError("Validated stage changed before publication")
            return "downloaded", final

    def reconcile(self, archive_root, account_id, host_id):
        root = self._root(archive_root)
        name = self._root_name(root)
        with self._db() as conn:
            keys = conn.execute("""SELECT object_key FROM archive_objects WHERE root=?
                AND account_id=? AND host_id=?""", (name, account_id, host_id)).fetchall()
            moved_roots = conn.execute("""SELECT a.* FROM archive_objects a JOIN archive_verified v
                ON v.root=a.root AND v.object_key=a.object_key WHERE a.root<>?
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
                self._previous_root_copy(root, self._row(root, key))
        counts = {}
        for (key,) in keys:
            with self._lock(key):
                self._recover(root, self._row(root, key))
                state = self._row(root, key)["status"]
                counts[state] = counts.get(state, 0) + 1
        return counts

    def retry_dates(self, archive_root, account_id, host_id):
        with self._db() as conn:
            rows = conn.execute("""SELECT DISTINCT recorded_date FROM archive_objects WHERE root=?
                AND account_id=? AND host_id=? AND status<>'verified' AND COALESCE(retry_at,0)<=?
                ORDER BY recorded_date""", (self._root_name(archive_root), account_id, host_id, time.time()))
            return [date.fromisoformat(r[0]) for r in rows]

    def list_objects(self, archive_root, limit=50, offset=0):
        with self._db() as conn:
            return [dict(row) for row in conn.execute("""SELECT account_id,host_id,meeting_id,file_id,
                recorded_date,topic,destination,status,size,last_verified,error,legacy_note,attempts,retry_at
                FROM archive_objects WHERE root=? ORDER BY recorded_date DESC,object_key LIMIT ? OFFSET ?""",
                (self._root_name(archive_root), min(max(1, limit), 200), max(0, offset)))]

    def list_legacy(self, archive_root, limit=50, offset=0):
        with self._db() as conn:
            return [dict(row) for row in conn.execute("""SELECT path,size FROM archive_inventory i
                WHERE root=? AND NOT EXISTS (SELECT 1 FROM archive_objects a
                WHERE a.root=i.root AND a.destination=i.path AND a.status='verified')
                ORDER BY path LIMIT ? OFFSET ?""",
                (self._root_name(archive_root), min(max(1, limit), 200), max(0, offset)))]

    def scan(self, archive_root):
        """Explicit physical inventory. No archive mutations and no scans on a dashboard read."""
        root = self._root(archive_root)
        name = self._root_name(root)
        entries = []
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
        with self._db() as conn:
            conn.execute("DELETE FROM archive_inventory WHERE root=?", (name,))
            conn.executemany("INSERT INTO archive_inventory VALUES(?,?,?)", entries)
            verified = conn.execute("""SELECT object_key,destination FROM archive_objects
                WHERE root=? AND status='verified'""", (name,)).fetchall()
            for key, stored in verified:
                candidates = spellings.get(folded(stored), [])
                if not candidates or stored in candidates:
                    continue
                old = checked_path(root, stored)
                # A case-sensitive volume may contain multiple distinct names with the same folded form.
                # Only adopt the observed spelling when both entries address the very same file.
                matches = [p for p in candidates if old.exists() and old.samefile(checked_path(root, p))]
                if len(matches) == 1:
                    for table in ("archive_objects", "archive_verified"):
                        conn.execute(f"UPDATE {table} SET destination=? WHERE root=? AND object_key=?",
                                     (matches[0], name, key))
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
        return dict(total_files=row[0], total_size_bytes=row[1], total_size_human=FileManager.human_readable_size(row[1]),
                    date_folders=row[2], oldest_date=row[3], newest_date=row[4], legacy_count=legacy,
                    last_scan=scanned[0] if scanned else None)
