"""Validated JSON configuration with cross-process read/modify/write transactions."""

import copy
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import InvalidToken
from filelock import FileLock
from tzlocal import get_localzone_name

from runtime_secrets import encryption_key
from runtime_check import configure_journal

CONFIG_PATH = Path(__file__).parent / "config.json"
DEFAULT_CONFIG = {
    "accounts": [],
    "downloaded_recordings": [],
    "base_archive_path": "",
    "log_path": "",
    "run_time": "13:00",
    "reconciliation_days": 7,
    "history_days": 365,
    "collect_participants": False,
    "participant_retention_days": 30,
}
SETTINGS = (DEFAULT_CONFIG.keys() - {"accounts", "downloaded_recordings"}) | {
    "timezone"
}


class ConfigError(ValueError):
    """An operator-correctable configuration error without private field values."""


class AccountNameConflict(ConfigError):
    """Another configured account already owns the requested display name."""


class SettingError(ConfigError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


DROPBOX_DEFAULTS = {
    "enabled": False, "root": "", "app_key": "", "account_id": "",
    "retention": "keep", "retention_days": 30, "delete_authorized": False,
    "revision": "", "refresh_token": "", "oauth_verifier": "",
    "oauth_owner": "", "oauth_expiry": 0,
}
DROPBOX_PRIVATE = {"refresh_token", "oauth_verifier", "oauth_owner", "oauth_expiry"}


def validate_dropbox_folder(value):
    from dropbox_api import DropboxError, validate_root

    try:
        return validate_root(value)
    except (DropboxError, UnicodeError):
        raise ConfigError("Enter an absolute Dropbox folder with ordinary path components, or leave it empty for the app root.") from None


def _validate_dropbox(values):
    if not isinstance(values, dict) or set(values) - DROPBOX_DEFAULTS.keys():
        raise ConfigError("Dropbox configuration is invalid. Restore a matching backup.")
    data = DROPBOX_DEFAULTS | values
    validate_dropbox_folder(data["root"])
    if (
        any(type(data[key]) is not type(default) for key, default in DROPBOX_DEFAULTS.items())
        or data["retention"] not in ("keep", "disabled", "days", "immediate")
        or not 1 <= data["retention_days"] <= 3650
        or data["delete_authorized"] != (data["retention"] in ("immediate", "days"))
        or (data["refresh_token"] and not (data["app_key"] and data["account_id"]))
        or (data["enabled"] and not data["refresh_token"])
    ):
        raise ConfigError("Dropbox settings are incomplete. Review connection and retention or restore a matching backup.")


def _check_name(accounts, name, current=None):
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("Enter an account name.")

    def normalized(value):
        return unicodedata.normalize("NFC", value.strip()).casefold()

    requested = normalized(name)
    if current and requested == normalized(current["custom_name"]):
        return  # Existing duplicate names can be repaired one account at a time.
    if any(normalized(a["custom_name"]) == requested for a in accounts):
        raise AccountNameConflict("Account name already exists. Choose a unique name.")


def _validate(config):
    if not isinstance(config, dict):
        raise ConfigError("Configuration must be a JSON object.")
    _validate_dropbox(config.get("dropbox", {}))
    if not isinstance(config["accounts"], list) or not isinstance(
        config["downloaded_recordings"], list
    ):
        raise ConfigError("Accounts and legacy recording history must be lists.")
    if not isinstance(config.get("auth", {}), dict):
        raise ConfigError("Dashboard authentication data must be an object.")
    auth = config.get("auth", {})
    if auth and (
        not isinstance(auth.get("password_hash"), str) or not auth["password_hash"]
    ):
        raise ConfigError("Dashboard authentication data is incomplete.")
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", str(config["run_time"])):
        raise ConfigError("Scheduled time must be HH:MM in the 24-hour clock.")
    try:
        ZoneInfo(config["timezone"])
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise SettingError("timezone", "Enter a time zone such as America/Los_Angeles or UTC.") from None
    for field in ("reconciliation_days", "history_days", "participant_retention_days"):
        if type(config[field]) is not int or not 1 <= config[field] <= 3650:
            raise ConfigError(f"{field} must be an integer from 1 to 3650.")
    for field in ("base_archive_path", "log_path"):
        if not isinstance(config[field], str) or "\x00" in config[field]:
            raise ConfigError(f"{field} must be a directory path.")
    if type(config["collect_participants"]) is not bool:
        raise ConfigError("Attendance collection must be enabled or disabled.")
    seen = set()
    for account in config["accounts"]:
        if not isinstance(account, dict) or not all(
            isinstance(account.get(k), str) and account[k].strip()
            for k in ("id", "custom_name", "account_id", "client_id", "client_secret")
        ):
            raise ConfigError(
                "A Zoom account is incomplete. Check the account configuration."
            )
        if account["id"] in seen or type(account.get("enabled", True)) is not bool:
            raise ConfigError(
                "Each account needs a unique ID and a boolean enabled setting."
            )
        seen.add(account["id"])
        mode = account.get("host_mode", "")
        ids = account.get("host_ids", [])
        if (
            mode not in ("", "selected", "all_active")
            or not isinstance(ids, list)
            or not all(isinstance(h, str) and h.strip() for h in ids)
        ):
            raise ConfigError(
                "Choose a valid host mode and a list of host IDs or emails."
            )
        if mode == "selected" and not ids:
            raise ConfigError("Enter at least one recording host.")


class ConfigManager:
    def __init__(self, config_path: Path = CONFIG_PATH, db_path=None):
        self._config_path = Path(config_path)
        self._mounted_paths = (
            {"base_archive_path": "/data/archive", "log_path": "/data/logs"}
            if os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1"
            and self._config_path == Path("/data/state/config.json") else {}
        )
        self._database_path = Path(db_path) if db_path else self._config_path.with_name("zoom_capture.db")
        self._lock = FileLock(str(self._config_path) + ".lock", timeout=15)
        self._fernet = None

    @property
    def config_path(self):
        return self._config_path

    def _cipher(self, decrypting=False):
        if self._fernet is None:
            key_path = (
                self._config_path.parent / ".zoom-capture-secrets" / "credentials.key"
            )
            if (
                decrypting
                and "ZOOM_CAPTURE_ENCRYPTION_KEY" not in os.environ
                and not key_path.exists()
            ):
                raise ConfigError(
                    "Encrypted credentials require the original key. Restore your protected backup."
                )
            self._fernet = encryption_key(self._config_path.parent)
        return self._fernet

    def _decrypt_account(self, acct):
        result = dict(acct)
        result.setdefault("enabled", True)
        value = result["client_secret"]
        if value.startswith("enc:"):
            try:
                result["client_secret"] = (
                    self._cipher(True).decrypt(value[4:].encode()).decode()
                )
            except InvalidToken:
                raise ConfigError(
                    "Cannot decrypt credentials. Restore the matching encryption key."
                ) from None
        return result

    def _read(self):
        defaults = copy.deepcopy(DEFAULT_CONFIG)
        defaults.update(self._mounted_paths)
        defaults["timezone"] = get_localzone_name() or "UTC"
        if not self._config_path.exists():
            if self._database_path.exists() or (self._config_path.parent / ".zoom-capture-secrets" / "credentials.key").exists():
                raise ConfigError("Configuration is missing from existing state. Restore the matching backup before starting.")
            self._write(defaults)
            return defaults
        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ConfigError("Configuration must be an object.")
            config = defaults | raw
            _validate(config)
            self.check_mounted_paths(config)
        except (ValueError, UnicodeError) as exc:
            raise ConfigError(
                "Configuration is invalid. Repair it or restore a protected backup. "
                + (str(exc) if isinstance(exc, ConfigError) else "Check JSON syntax.")
            ) from None
        return config

    def check_mounted_paths(self, config):
        for field, path in self._mounted_paths.items():
            if field in config and config[field] != path:
                raise SettingError(field, f"In Docker, use {path} here. Configure its host directory in Compose.")

    def _write(self, config):
        _validate(config)
        self.check_mounted_paths(config)
        fd, name = tempfile.mkstemp(dir=self._config_path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(config, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self._config_path)
            if os.name == "posix":
                descriptor = os.open(self._config_path.parent, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        finally:
            Path(name).unlink(missing_ok=True)

    def _encrypted(self, config):
        result = copy.deepcopy(config)
        # Check all existing ciphertext before generating any new key for legacy plaintext.
        if "dropbox" in result:
            self._dropbox_values(result["dropbox"], secrets=True)
        for acct in result["accounts"]:
            if acct["client_secret"].startswith("enc:"):
                self._decrypt_account(acct)
        for acct in result["accounts"]:
            value = acct["client_secret"]
            if not value.startswith("enc:"):
                acct["client_secret"] = (
                    "enc:" + self._cipher().encrypt(value.encode()).decode()
                )
        for field in ("refresh_token", "oauth_verifier"):
            value = result.get("dropbox", {}).get(field)
            if value and not value.startswith("enc:"):
                result["dropbox"][field] = "enc:" + self._cipher().encrypt(value.encode()).decode()
        return result

    def _dropbox_values(self, stored, *, secrets):
        data = DROPBOX_DEFAULTS | stored
        data["connected"] = bool(data["refresh_token"])
        if not secrets:
            return {k: v for k, v in data.items() if k not in DROPBOX_PRIVATE}
        for field in ("refresh_token", "oauth_verifier"):
            value = data[field]
            if value.startswith("enc:"):
                try:
                    data[field] = self._cipher(True).decrypt(value[4:].encode()).decode()
                except (InvalidToken, UnicodeError):
                    raise ConfigError("Cannot decrypt Dropbox credentials. Restore the matching encryption key.") from None
        return data

    def get_dropbox(self, *, secrets=False):
        with self._lock:
            return self._dropbox_values(self._read().get("dropbox", {}), secrets=secrets)

    @contextmanager
    def dropbox_cleanup_policy(self):
        with self._lock:
            yield self.get_dropbox(secrets=True)

    def update_dropbox(self, updates, *, revision, owner_session=None):
        """Apply one authenticated edit only if the config has not changed meanwhile."""
        with self._lock:
            config = self._read()
            if owner_session is not None:
                expires = config.get("auth", {}).get("sessions", {}).get(owner_session, 0)
                if expires <= time.time():
                    raise ConfigError("Your sign-in expired. Sign in and start a new Dropbox authorization.")
            old = DROPBOX_DEFAULTS | config.get("dropbox", {})
            if revision != old["revision"]:
                raise ConfigError("Dropbox settings changed. Reload the page and review them before trying again.")
            if old["account_id"] and any(
                field in updates and updates[field] != old[field] for field in ("app_key", "account_id")
            ):
                raise ConfigError("Reconnect the original Dropbox app and account associated with this archive.")
            config["dropbox"] = old | updates | {"revision": uuid.uuid4().hex}
            config["dropbox"]["root"] = validate_dropbox_folder(config["dropbox"]["root"])
            self._write(self._encrypted(config))
            return self._dropbox_values(config["dropbox"], secrets=False)

    def ensure_config_exists(self):
        with self._lock:
            config = self._read()
            encrypted = self._encrypted(config)
            if encrypted != config:
                self._write(encrypted)

    def verify_database(self, *, bind=False, offline_snapshot=False):
        """Detect split restores. A pending digest makes first binding restartable."""
        with self._lock:
            config = self._read()
            identity = config.get("installation_id")
            populated = bool(
                config["accounts"]
                or config["downloaded_recordings"]
                or config.get("auth")
                or config.get("dropbox", {}).get("account_id")
            )
            if identity is not None and (
                not isinstance(identity, str)
                or not re.fullmatch(r"[0-9a-f]{32}", identity)
            ):
                raise ConfigError(
                    "Invalid installation identity. Restore the matching configuration."
                )
            if not self._database_path.exists():
                if identity or populated:
                    raise ConfigError(
                        "The matching installation database is missing. Restore it before starting."
                    )
                if not bind:
                    return
                fd = os.open(
                    self._database_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
                )
                os.close(fd)
            uri = self._database_path.absolute().as_uri()
            if not bind:
                uri += "?mode=ro&immutable=1" if offline_snapshot else "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
                if populated and not identity:
                    columns = {
                        column[1]
                        for column in db.execute("PRAGMA table_info(recordings)")
                    }
                    if not {"id", "account_id", "meeting_id"}.issubset(columns):
                        raise ConfigError(
                            "Historical configuration requires its original recordings database. Restore the complete backup."
                        )
                if bind:
                    configure_journal(db)
                    db.execute("""CREATE TABLE IF NOT EXISTS installation_binding (
                        singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity TEXT NOT NULL,
                        pending_config_sha256 TEXT)""")
                exists = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='installation_binding'"
                ).fetchone()
                row = (
                    db.execute(
                        "SELECT identity,pending_config_sha256 FROM installation_binding WHERE singleton=1"
                    ).fetchone()
                    if exists
                    else None
                )
                if identity and (not row or row[0] != identity):
                    raise ConfigError(
                        "Configuration and database belong to different installations. Restore a matching set."
                    )
                if not identity:
                    digest = hashlib.sha256(self._config_path.read_bytes()).hexdigest()
                    if row and row[1] != digest:
                        raise ConfigError(
                            "Configuration does not match the bound database. Restore the matching set."
                        )
                    if not bind:
                        return
                    identity = row[0] if row else uuid.uuid4().hex
                    if not row:
                        with db:
                            db.execute(
                                "INSERT INTO installation_binding VALUES(1,?,?)",
                                (identity, digest),
                            )
                    self._write(config | {"installation_id": identity})
                if bind and (not row or row[1] is not None):
                    with db:
                        db.execute(
                            "UPDATE installation_binding SET pending_config_sha256=NULL WHERE singleton=1"
                        )

    def load(self):
        with self._lock:
            return self._read()

    @contextmanager
    def attendance_policy(self):
        """Hold the settings lock until an attendance write or purge commits."""
        with self._lock:
            config = self._read()
            yield {
                key: config[key]
                for key in ("collect_participants", "participant_retention_days")
            }

    def save(self, config):
        """Import a complete configuration snapshot. Ordinary edits use locked mutations."""
        with self._lock:
            full = (
                copy.deepcopy(DEFAULT_CONFIG)
                | {"timezone": get_localzone_name() or "UTC"}
                | config
            )
            _validate(full)
            self._write(self._encrypted(full))

    def get_accounts(self):
        return [self._decrypt_account(a) for a in self.load()["accounts"]]

    def require_encrypted_grants(self):
        stored = self.load()
        grants = [account["client_secret"] for account in stored["accounts"]]
        grants.extend(stored.get("dropbox", {}).get(field) for field in ("refresh_token", "oauth_verifier"))
        if any(value and not value.startswith("enc:") for value in grants):
            raise ConfigError("Provider credentials need encryption before backup. Run check-config on private state.")

    def get_account(self, account_id):
        return next((a for a in self.get_accounts() if a["id"] == account_id), None)

    def add_account(self, name, account_id, client_id, client_secret, **coverage):
        with self._lock:
            config = self._read()
            _check_name(config["accounts"], name)
            acct = {
                "id": str(uuid.uuid4()),
                "custom_name": name.strip(),
                "account_id": account_id,
                "client_id": client_id,
                "client_secret": client_secret,
                "enabled": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "last_successful_run": None,
            }
            acct.update(
                {k: coverage[k] for k in ("host_mode", "host_ids") if k in coverage}
            )
            config["accounts"].append(acct)
            self.save(config)
            return acct

    def update_account(self, id, updates, *, precondition=None):
        with self._lock:
            config = self._read()
            for acct in config["accounts"]:
                if acct["id"] == id:
                    if precondition:
                        precondition(self._decrypt_account(acct))
                    allowed = {
                        "custom_name",
                        "client_id",
                        "client_secret",
                        "enabled",
                        "host_mode",
                        "host_ids",
                    }
                    changes = {k: updates[k] for k in updates.keys() & allowed}
                    if "custom_name" in changes:
                        _check_name(config["accounts"], changes["custom_name"], acct)
                        changes["custom_name"] = changes["custom_name"].strip()
                    if changes.keys() & {"client_id", "client_secret", "host_mode", "host_ids"}:
                        acct.pop("connection_test", None)
                    acct.update(changes)
                    self.save(config)
                    return self._decrypt_account(acct)
        return None

    def record_zoom_test(self, tested, passed):
        """Attach a dated result only to the grant and host selection that were tested."""
        with self._lock:
            config = self._read()
            account = next((a for a in config["accounts"] if a["id"] == tested["id"]), None)
            if account is None:
                return False
            current = self._decrypt_account(account)
            if any(current.get(k) != tested.get(k) for k in (
                "account_id", "client_id", "client_secret", "host_mode", "host_ids"
            )):
                return False
            account["connection_test"] = {"passed": passed, "checked": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write(self._encrypted(config))
            return True

    def delete_account(self, account_id):
        with self._lock:
            config = self._read()
            for i, acct in enumerate(config["accounts"]):
                if acct["id"] == account_id:
                    del config["accounts"][i]
                    self._write(config)
                    return True
        return False

    def toggle_account(self, account_id):
        with self._lock:
            acct = self.get_account(account_id)
            if acct:
                return self.update_account(account_id, {"enabled": not acct["enabled"]})
        return None

    def worker_snapshot(self):
        config = self.load()
        return (
            {k: config[k] for k in SETTINGS},
            [self._decrypt_account(a) for a in config["accounts"]],
        )

    def get_settings(self):
        config = self.load()
        return {k: config[k] for k in SETTINGS}

    def update_settings(self, updates, *, precondition=None):
        with self._lock:
            config = self._read()
            if precondition:
                precondition({k: config[k] for k in SETTINGS})
            config.update({k: updates[k] for k in updates.keys() & SETTINGS})
            self._write(config)
            return {k: config[k] for k in SETTINGS}

    def get_auth(self):
        return self.load().get("auth", {})

    def register_session(self, verifier, session_digest, expires):
        with self._lock:
            config = self._read()
            auth = config["auth"]
            if auth["password_hash"] != verifier:
                return False
            now = time.time()
            sessions = {key: end for key, end in auth.get("sessions", {}).items() if end > now}
            sessions[session_digest] = expires
            auth["sessions"] = sessions
            self._write(config)
            return True

    def revoke_session(self, session_digest):
        with self._lock:
            config = self._read()
            if config.get("auth", {}).get("sessions", {}).pop(session_digest, None) is not None:
                self._write(config)

    def set_auth(self, salt, password_hash):
        """Import a legacy verifier without racing other configuration edits."""
        with self._lock:
            config = self._read()
            config["auth"] = {"salt": salt, "password_hash": password_hash}
            self._write(config)

    def initialize_auth(self, password_hash):
        with self._lock:
            config = self._read()
            if config.get("auth", {}).get("password_hash"):
                return False
            config["auth"] = {"password_hash": password_hash}
            self._write(config)
            return True

    def upgrade_auth(self, old_hash, new_hash):
        with self._lock:
            config = self._read()
            if config.get("auth", {}).get("password_hash") != old_hash:
                return False
            config["auth"] = {"password_hash": new_hash}
            self._write(config)
            return True

    def update_account_last_run(self, account_id):
        with self._lock:
            config = self._read()
            for acct in config["accounts"]:
                if acct["id"] == account_id:
                    acct["last_successful_run"] = datetime.now(timezone.utc).isoformat()
                    self._write(config)
                    return
