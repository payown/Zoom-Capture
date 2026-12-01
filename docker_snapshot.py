"""Stopped Compose installation snapshots. Execute as the container service user."""
import argparse
from contextlib import closing, ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat

from filelock import FileLock, Timeout

from config_manager import ConfigManager
from file_manager import checked_path, checked_root, checksum, is_alias, sync_directory
from state_backup import snapshot_digests

TREES = ("state", "archive", "logs")
SEAL = "zoom-capture-snapshot.json"
LOCK = ".zoom-capture-service.lock"
INCOMPLETE = ".restore-incomplete"


def physical(path):
    info = path.stat()
    return f"{info.st_dev}/{info.st_ino}"


def private(path):
    checked_root(path)
    info = path.stat()
    if os.name == "posix" and (info.st_mode & 0o077 or info.st_uid != os.geteuid()):
        raise ValueError("A storage or backup directory needs service ownership and mode 0700.")


def inventory(root, *, copying_to=None):
    """Copy regular files exclusively, including private stages and publication hard links."""
    records, links, link_counts, directories = {}, {}, {}, set()
    destination = copying_to.stat() if copying_to else None
    destination_parent = copying_to.parent.stat() if copying_to else None
    for tree in TREES:
        base = root / tree
        private(base)
        pending = [base]
        while pending:
            path = pending.pop()
            relative = path.relative_to(root).as_posix()
            target = copying_to / relative if copying_to else None
            info = path.lstat()
            if destination and (os.path.samestat(info, destination) or os.path.samestat(info, destination_parent)):
                raise ValueError("Backup storage overlaps a source tree through a mount.")
            if is_alias(path) or info.st_dev != base.stat().st_dev:
                raise ValueError("Snapshots require regular local trees without nested mounts or aliases.")
            key = (tree, info.st_dev, info.st_ino)
            entry = {"id": physical(path)}
            if stat.S_ISDIR(info.st_mode):
                directory_id = (info.st_dev, info.st_ino)
                if directory_id in directories:
                    raise ValueError("Storage trees contain overlapping or repeated directory identities.")
                directories.add(directory_id)
                if target and path != base:
                    target.mkdir(mode=0o700)
                pending.extend(sorted(path.iterdir(), reverse=True))
            elif stat.S_ISREG(info.st_mode):
                if path == base / LOCK and tree in ("archive", "state"):
                    continue
                if tree == "state" and path.name.endswith(".lock"):
                    continue
                entry.update(size=info.st_size, sha256=checksum(path))
                if info.st_nlink > 1:
                    links.setdefault(key, []).append(relative)
                    link_counts[key] = info.st_nlink
                if target:
                    if len(links.get(key, ())) > 1:
                        os.link(copying_to / links[key][0], target)
                    else:
                        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
                        with os.fdopen(fd, "wb") as dest, path.open("rb") as source:
                            shutil.copyfileobj(source, dest, 1024 * 1024)
                            dest.flush()
                            os.fsync(dest.fileno())
            else:
                raise ValueError("Unsupported special file in backup tree.")
            records[relative] = entry
    if any(len(paths) != link_counts[key] for key, paths in links.items()):
        raise ValueError("A hard link extends outside its storage tree.")
    return records


def compare(expected, actual):
    if expected.keys() != actual.keys():
        raise ValueError("Snapshot verification failed. The set of paths differs.")
    identities, reverse = {}, {}
    for path, old in expected.items():
        new = actual[path]
        tree = path.split("/", 1)[0]
        if (old.get("sha256"), old.get("size")) != (new.get("sha256"), new.get("size")):
            raise ValueError("Snapshot verification failed. Contents or file type differs.")
        if (identities.setdefault((tree, old["id"]), new["id"]) != new["id"] or
                reverse.setdefault((tree, new["id"]), old["id"]) != old["id"]):
            raise ValueError("Snapshot verification failed. Physical file sharing differs.")


def checkpoint_stopped_database(state):
    """Let SQLite recover its own journals while both service ownership locks are held."""
    path = state / "zoom_capture.db"
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = checked_path(state, path.name + suffix)
        if candidate.exists():
            info = candidate.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Unsafe SQLite file in the stopped installation.")
    # mode=rw refuses a missing database. A second writer or an active snapshot
    # reader causes a busy result, so no seal can be created for an unquiesced set.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.rollback()
        busy, _, _ = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise ValueError("SQLite remains busy. Stop other readers and writers before taking a snapshot.")


def verify_state(state, *, creating=False):
    snapshot_digests(state)  # Also checks for unclosed sidecars, schema and SQLite integrity.
    if not all((state / ".zoom-capture-secrets" / key).is_file()
               for key in ("session.key", "credentials.key")):
        raise ValueError("The installation signing or encryption key is missing.")
    from runtime_secrets import encryption_key, signing_key
    signing_key(state)
    encryption_key(state)
    cfg = ConfigManager(state / "config.json")
    cfg.verify_database(offline_snapshot=True)
    if creating:
        stored = cfg.load()
        grants = [account["client_secret"] for account in stored["accounts"]]
        grants.extend(stored.get("dropbox", {}).get(field) for field in ("refresh_token", "oauth_verifier"))
        if any(value and not value.startswith("enc:") for value in grants):
            raise ValueError("Provider credentials need encryption before backup. Run check-config on private state.")
    cfg.get_accounts()
    cfg.get_dropbox(secrets=True)


def verify_receipts(root, entries, archive_name):
    """Read the quiesced ledger independently of the snapshot's current device numbers."""
    config = json.loads((root / "state/config.json").read_text(encoding="utf-8-sig"))
    marker = root / "archive/.zoom-capture-installation"
    if not marker.is_file() or marker.read_text(encoding="ascii").strip() != config.get("installation_id"):
        raise ValueError("The archive and application state belong to different installations.")
    uri = (root / "state/zoom_capture.db").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        bound = db.execute("SELECT device,inode FROM archive_roots WHERE root=?", (archive_name,)).fetchone()
        if bound and "/".join(bound) != entries["archive"]["id"]:
            raise ValueError("The archive mount differs from the ledger.")
        for row in db.execute("SELECT * FROM archive_objects WHERE root=?", (archive_name,)):
            if not bound:
                raise ValueError("Recording ledger is missing its archive root binding.")
            if row["status"] == "verified":
                item = entries.get("archive/" + Path(row["destination"]).as_posix(), {})
                if (item.get("id") != f"{row['published_device']}/{row['published_inode']}" or
                        (item.get("size"), item.get("sha256")) != (row["size"], row["sha256"])):
                    raise ValueError("Verified recording differs from its archive receipt.")
            if row["status"] == "cloud_only":
                receipt = db.execute("""SELECT 1 FROM dropbox_jobs WHERE object_key=? AND root=?
                    AND bytes=? AND sha256=? AND length(content_hash)=64 AND remote_id LIKE 'id:%'
                    AND length(revision)>0 AND verified_at IS NOT NULL""",
                    (row["object_key"], archive_name, row["size"], row["sha256"])).fetchone()
                if not receipt:
                    raise ValueError("A cloud-only recording lacks a matching receipt.")


def rebind(data, old, new, archive_name):
    """Translate only physical receipts witnessed on the backup source, on a fresh copy."""
    dbpath = data / "state/zoom_capture.db"
    with closing(sqlite3.connect(dbpath)) as db, db:
        db.row_factory = sqlite3.Row
        bound = db.execute("SELECT * FROM archive_roots WHERE root=?", (archive_name,)).fetchone()
        if not bound:
            return
        if f"{bound['device']}/{bound['inode']}" != old["archive"]["id"]:
            raise ValueError("Source archive identity differs from the source ledger.")
        root = data / "archive"
        current_name = os.path.normcase(str(root))
        if current_name != archive_name:
            raise ValueError("Restore using the original in-container archive path.")
        db.execute("UPDATE archive_roots SET device=?,inode=? WHERE root=?",
                   (*new["archive"]["id"].split("/"), archive_name))
        rows = db.execute("SELECT * FROM archive_objects WHERE root=?", (archive_name,)).fetchall()
        # Inodes on the replacement filesystem can reuse an unrelated old inode.
        # Release old values inside this transaction before assigning the new set.
        db.execute("UPDATE archive_objects SET published_device=NULL,published_inode=NULL WHERE root=?", (archive_name,))
        for row in rows:
            stage = row["stage"]
            dest = row["destination"]
            directory = row["stage_directory"]
            stage_inode = row["stage_inode"]
            device, inode = row["published_device"], row["published_inode"]
            if stage:
                stage_path = checked_path(root, stage)
                parent = "archive/" + stage_path.parent.relative_to(root).as_posix()
                if parent in old and directory == old[parent]["id"]:
                    directory = new[parent]["id"]
                else:
                    directory = None
                key = "archive/" + Path(stage).as_posix()
                if key in old and stage_inode == old[key]["id"].split("/")[-1]:
                    stage_inode = new[key]["id"].split("/")[-1]
                else:
                    stage_inode = None
            if dest:
                checked_path(root, dest)
                key = "archive/" + Path(dest).as_posix()
                if key in old and f"{device}/{inode}" == old[key]["id"]:
                    device, inode = new[key]["id"].split("/")
                elif row["status"] == "verified":
                    raise ValueError("A locally verified recording lacks its witnessed physical identity.")
                else:
                    device, inode = None, None
            db.execute("""UPDATE archive_objects SET stage_directory=?,stage_inode=?,
                          published_device=?,published_inode=? WHERE root=? AND object_key=?""",
                       (directory, stage_inode, device, inode, archive_name, row["object_key"]))


def load_verified(snapshot, witness):
    private(snapshot)
    seal = snapshot / SEAL
    if is_alias(seal) or not seal.is_file() or checksum(seal) != witness:
        raise ValueError("Protected manifest digest differs or the snapshot is incomplete.")
    record = json.loads(seal.read_text(encoding="utf-8"))
    if record["version"] != 1:
        raise ValueError("Unsupported snapshot version.")
    compare(record["entries"], inventory(snapshot))
    verify_receipts(snapshot, record["entries"], record["archive"])
    return record


def run(command, data, snapshot, witness=None):
    if command == "verify":
        load_verified(snapshot, witness)
        return
    checked_root(data)
    private(snapshot.parent)
    # Distinct paths can still reference the same underlying bind mount. Do not allow
    # the backup destination inside a source tree or its parents inside the destination.
    if data.is_relative_to(snapshot) or snapshot.is_relative_to(data):
        raise ValueError("Use a separate private backup volume.")
    with ExitStack() as locks:
        for name in TREES:
            private(data / name)
            if any((data / name).samefile(p) for p in (snapshot.parent, *snapshot.parent.parents)):
                raise ValueError("Backup parent is inside a source mount.")
        for name in ("state", "archive"):
            locks.enter_context(FileLock(str(data / name / LOCK), mode=0o600, timeout=0))
        marker = data / "state" / INCOMPLETE
        if marker.exists():
            raise ValueError("Incomplete restore. Preserve this copy and restore to fresh empty storage.")
        if command == "create":
            checkpoint_stopped_database(data / "state")
            verify_state(data / "state", creating=True)
            snapshot.mkdir(mode=0o700)
            for name in TREES:
                (snapshot / name).mkdir(mode=0o700)
            original = inventory(data, copying_to=snapshot)
            compare(original, inventory(snapshot))
            if inventory(data) != original:
                raise ValueError("Source changed during backup. Stop all writers and use a new destination.")
            record = {"version": 1, "archive": os.path.normcase(str(data / "archive")), "entries": original}
            verify_receipts(snapshot, original, record["archive"])
            for folder in reversed([path for path in original if "size" not in original[path]]):
                sync_directory(snapshot / folder)
            with (snapshot / SEAL).open("x", encoding="utf-8") as stream:
                json.dump(record, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            sync_directory(snapshot)
            sync_directory(snapshot.parent)
            return checksum(snapshot / SEAL)
        record = load_verified(snapshot, witness)
        for name in TREES:
            if any(p.name != LOCK or name == "logs" for p in (data / name).iterdir()):
                raise ValueError("Restore requires three empty private mounts.")
        with marker.open("xb") as stream:
            os.fsync(stream.fileno())
        sync_directory(marker.parent)
        inventory(snapshot, copying_to=data)
        copied = inventory(data)
        copied.pop("state/" + INCOMPLETE)
        compare(record["entries"], copied)
        verify_state(data / "state")
        rebind(data, record["entries"], copied, record["archive"])
        from dropbox_archive import mark_restored
        mark_restored(data / "state/zoom_capture.db")
        for folder in reversed([path for path in copied if "size" not in copied[path]]):
            sync_directory(data / folder)
        marker.unlink()
        sync_directory(marker.parent)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("create", "verify", "restore"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--digest", help="SHA-256 of the separately protected manifest")
    args = parser.parse_args()
    if args.command != "create" and not args.digest:
        parser.error("Supply the separately protected manifest digest.")
    os.umask(0o077)
    try:
        if args.command != "verify":
            from container_runtime import check_mounts
            check_mounts()
        digest = run(args.command, Path("/data"), args.snapshot.absolute(), args.digest)
    except Timeout:
        raise SystemExit("Storage is in use. Stop Zoom Capture and all writers.") from None
    except (OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(f"Snapshot failed ({type(error).__name__}). " +
                         (str(error) if isinstance(error, ValueError) else "Check private storage, permissions and space.")) from None
    print(digest or "Verified.")
