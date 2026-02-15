"""Thread-safe configuration manager with atomic writes and file locking."""

import json
import logging
import os
import uuid
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from filelock import FileLock

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).parent / "config.json"

DEFAULT_CONFIG = {
    "base_archive_path": "",
    "log_path": "",
    "run_time": "13:00",
    "accounts": [],
    "downloaded_recordings": [],
}

# Fields that are encrypted at rest in config.json
_ENCRYPTED_FIELDS = {"client_secret"}


class ConfigManager:
    """Thread-safe configuration manager with atomic writes and file locking."""

    def __init__(self, config_path: Path = CONFIG_PATH):
        self._config_path = config_path
        self._lock_path = config_path.parent / (config_path.name + ".lock")
        self._lock = FileLock(str(self._lock_path), timeout=10)
        self._fernet = self._init_fernet()

    @staticmethod
    def _init_fernet() -> Optional[Fernet]:
        """Initialise Fernet cipher from ZOOM_CAPTURE_ENCRYPTION_KEY env var.

        The env var must be a URL-safe base64-encoded 32-byte key.
        Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
        """
        key = os.environ.get("ZOOM_CAPTURE_ENCRYPTION_KEY")
        if not key:
            logger.warning(
                "ZOOM_CAPTURE_ENCRYPTION_KEY not set. "
                "Credentials will be stored in plaintext. "
                "Generate a key with: python -c "
                "\"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
            return None
        try:
            return Fernet(key.encode())
        except Exception as e:
            logger.error("Invalid ZOOM_CAPTURE_ENCRYPTION_KEY: %s", e)
            return None

    def _encrypt(self, value: str) -> str:
        """Encrypt a string value. Returns 'enc:...' prefixed ciphertext."""
        if not self._fernet or not value:
            return value
        token = self._fernet.encrypt(value.encode()).decode()
        return f"enc:{token}"

    def _decrypt(self, value: str) -> str:
        """Decrypt a value if it has the 'enc:' prefix, otherwise return as-is."""
        if not value or not value.startswith("enc:"):
            return value
        if not self._fernet:
            logger.error("Cannot decrypt value: encryption key not configured")
            return value
        try:
            return self._fernet.decrypt(value[4:].encode()).decode()
        except InvalidToken:
            logger.error("Failed to decrypt value - wrong key or corrupted data")
            return value

    def _encrypt_account(self, account: dict) -> dict:
        """Return a copy of account with sensitive fields encrypted."""
        encrypted = account.copy()
        for field in _ENCRYPTED_FIELDS:
            if field in encrypted and encrypted[field] and not encrypted[field].startswith("enc:"):
                encrypted[field] = self._encrypt(encrypted[field])
        return encrypted

    def _decrypt_account(self, account: dict) -> dict:
        """Return a copy of account with sensitive fields decrypted."""
        decrypted = account.copy()
        for field in _ENCRYPTED_FIELDS:
            if field in decrypted and decrypted[field]:
                decrypted[field] = self._decrypt(decrypted[field])
        return decrypted

    def ensure_config_exists(self) -> None:
        """Create config file with defaults if it does not exist.

        Also migrates any plaintext secrets to encrypted form if an
        encryption key is now available.
        """
        if not self._config_path.exists():
            self.save(DEFAULT_CONFIG.copy())
        elif self._fernet:
            self._migrate_plaintext_secrets()

    def _migrate_plaintext_secrets(self) -> None:
        """Encrypt any plaintext secrets found in existing config."""
        config = self.load()
        migrated = False
        for acct in config.get("accounts", []):
            for field in _ENCRYPTED_FIELDS:
                value = acct.get(field, "")
                if value and not value.startswith("enc:"):
                    acct[field] = self._encrypt(value)
                    migrated = True
        if migrated:
            self.save(config)
            logger.info("Migrated plaintext credentials to encrypted storage")

    def load(self) -> dict:
        """Acquire lock, read JSON, return dict."""
        with self._lock:
            if not self._config_path.exists():
                self.ensure_config_exists()
            text = self._config_path.read_text(encoding="utf-8")
            config = json.loads(text)
            # Backfill any missing default keys
            for key, value in DEFAULT_CONFIG.items():
                if key not in config:
                    config[key] = value if not isinstance(value, list) else []
            return config

    def save(self, config: dict) -> None:
        """Acquire lock, write to temp file, atomic rename."""
        with self._lock:
            dir_path = self._config_path.parent
            fd, tmp_path = tempfile.mkstemp(dir=str(dir_path), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(config, f, indent=2, ensure_ascii=False)
                os.replace(tmp_path, str(self._config_path))
            except Exception:
                # Clean up temp file on failure
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise

    # --- Account CRUD ---

    def get_accounts(self) -> list[dict]:
        """Return all accounts with sensitive fields decrypted."""
        return [self._decrypt_account(a) for a in self.load().get("accounts", [])]

    def get_account(self, account_id: str) -> Optional[dict]:
        """Return a single account by its UUID (decrypted), or None."""
        for acct in self.get_accounts():
            if acct["id"] == account_id:
                return acct
        return None

    def add_account(self, name: str, account_id: str, client_id: str,
                    client_secret: str) -> dict:
        """Create a new account entry (encrypted at rest) and save."""
        config = self.load()
        new_account = {
            "id": str(uuid.uuid4()),
            "custom_name": name,
            "account_id": account_id,
            "client_id": client_id,
            "client_secret": client_secret,
            "enabled": True,
            "created_at": datetime.now().isoformat(),
            "last_successful_run": None,
        }
        config["accounts"].append(self._encrypt_account(new_account))
        self.save(config)
        return new_account

    def update_account(self, id: str, updates: dict) -> Optional[dict]:
        """Update an existing account. Returns updated (decrypted) account or None."""
        config = self.load()
        for i, acct in enumerate(config["accounts"]):
            if acct["id"] == id:
                # Decrypt for modification, then re-encrypt
                decrypted = self._decrypt_account(acct)
                allowed = {"custom_name", "client_id", "client_secret", "enabled"}
                for key in allowed:
                    if key in updates:
                        decrypted[key] = updates[key]
                config["accounts"][i] = self._encrypt_account(decrypted)
                self.save(config)
                return decrypted
        return None

    def delete_account(self, account_id: str) -> bool:
        """Delete an account by ID. Returns True if found and deleted."""
        config = self.load()
        original_len = len(config["accounts"])
        config["accounts"] = [
            a for a in config["accounts"] if a["id"] != account_id
        ]
        if len(config["accounts"]) < original_len:
            self.save(config)
            return True
        return False

    def toggle_account(self, account_id: str) -> Optional[dict]:
        """Flip the enabled boolean. Returns updated (decrypted) account or None."""
        config = self.load()
        for i, acct in enumerate(config["accounts"]):
            if acct["id"] == account_id:
                acct["enabled"] = not acct["enabled"]
                self.save(config)
                return self._decrypt_account(acct)
        return None

    # --- Settings ---

    def get_settings(self) -> dict:
        """Return base_archive_path, log_path, run_time."""
        config = self.load()
        return {
            "base_archive_path": config.get("base_archive_path", ""),
            "log_path": config.get("log_path", ""),
            "run_time": config.get("run_time", "13:00"),
        }

    def update_settings(self, updates: dict) -> dict:
        """Update settings fields and save. Returns updated settings."""
        config = self.load()
        allowed = {"base_archive_path", "log_path", "run_time"}
        for key in allowed:
            if key in updates:
                config[key] = updates[key]
        self.save(config)
        return {k: config.get(k, "") for k in allowed}

    # --- Authentication ---

    def get_auth(self) -> dict:
        """Return auth settings (password_hash and salt)."""
        config = self.load()
        return config.get("auth", {})

    def set_auth(self, salt: str, password_hash: str) -> None:
        """Store the dashboard password hash and salt."""
        config = self.load()
        config["auth"] = {"salt": salt, "password_hash": password_hash}
        self.save(config)

    # --- Downloaded recordings tracking ---

    def is_recording_downloaded(self, recording_id: str) -> bool:
        """Check if a recording ID has already been downloaded."""
        config = self.load()
        return any(
            r.get("recording_id") == recording_id
            for r in config.get("downloaded_recordings", [])
        )

    def mark_recording_downloaded(self, recording_id: str, account_id: str,
                                  file_path: str) -> None:
        """Add a recording to the downloaded list."""
        config = self.load()
        config["downloaded_recordings"].append({
            "recording_id": recording_id,
            "account_id": account_id,
            "file_path": file_path,
            "download_time": datetime.now().isoformat(),
        })
        self.save(config)

    def update_account_last_run(self, account_id: str) -> None:
        """Update the last_successful_run timestamp for an account."""
        config = self.load()
        for acct in config["accounts"]:
            if acct["id"] == account_id:
                acct["last_successful_run"] = datetime.now().isoformat()
                break
        self.save(config)
