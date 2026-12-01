"""Seal or verify a private, quiesced state copy. No live files are copied or restored."""

import hashlib
import json
import os
import shutil
from contextlib import closing
from pathlib import Path
import sqlite3

from config_manager import ConfigError, ConfigManager
from file_manager import is_alias, sync_directory

MANIFEST = "backup-manifest.json"
OPTIONAL_FILES = (
    ".env",
    ".zoom-capture-secrets/credentials.key",
    ".zoom-capture-secrets/session.key",
    ".zoom-capture-secrets/setup.key",
    ".zoom-capture-secrets/enrollment.key",
)


def copy_backup(source, destination):
    """Witness a stopped original installation before and after copying to a fresh directory."""
    destination = Path(destination).absolute()
    if not destination.parent.is_dir() or destination.resolve().is_relative_to(
        source.resolve()
    ):
        raise ConfigError(
            "Choose a new backup directory outside the source with an existing private parent."
        )
    original = snapshot_digests(source)
    if destination.exists() or is_alias(destination):
        raise ConfigError("The backup destination must be new.")
    destination.mkdir(mode=0o700)
    for name in original:
        target = destination / name
        target.parent.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as output, (source / name).open("rb") as input_file:
            shutil.copyfileobj(input_file, output)
            output.flush()
            os.fsync(output.fileno())
        sync_directory(target.parent)
    if original != snapshot_digests(source) or original != snapshot_digests(
        destination
    ):
        raise ConfigError(
            "Source changed or copy differs. Keep this unsealed copy private and repeat after quiescing all writers."
        )
    backup_manifest(destination, seal=True)
    sync_directory(destination.parent)


def snapshot_digests(directory):
    db_path = directory / "zoom_capture.db"
    if any(Path(str(db_path) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise ConfigError("Use a closed SQLite backup copy without journal sidecars.")
    files = {}
    for name in ("config.json", "zoom_capture.db", *OPTIONAL_FILES):
        path = directory / name
        if is_alias(path) or is_alias(path.parent):
            raise ConfigError("Use ordinary private files in the backup copy.")
        if name in OPTIONAL_FILES and not path.exists():
            continue
        if not path.is_file():
            raise ConfigError(
                "The backup requires both config.json and zoom_capture.db."
            )
        with path.open("rb") as stream:
            files[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    with closing(
        sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        columns = {column[1] for column in db.execute("PRAGMA table_info(recordings)")}
        if not {"id", "account_id", "meeting_id"}.issubset(columns):
            raise ConfigError(
                "The backup database has no recognized recording history schema."
            )
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ConfigError("Database integrity check failed.")
    return files


def backup_manifest(directory, *, seal):
    files = snapshot_digests(directory)
    path = directory / MANIFEST
    record = {"version": 1, "files": files}
    if not seal:
        if not path.is_file() or is_alias(path):
            raise ConfigError("The protected backup manifest is missing.")
        if json.loads(path.read_text(encoding="utf-8")) != record:
            raise ConfigError(
                "Backup verification failed. Restore all components from the same snapshot."
            )
    manager = ConfigManager(directory / "config.json")
    manager.verify_database(offline_snapshot=True)
    manager.get_accounts()  # Also verify the effective decryption key against encrypted accounts.
    manager.get_dropbox(secrets=True)
    if seal:
        # An existing seal can only be verified, never silently replaced.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        sync_directory(directory)
