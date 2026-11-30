"""Owner-controlled installation secrets. Environment values take precedence."""

import os
import secrets
import stat
from pathlib import Path

from cryptography.fernet import Fernet
from filelock import FileLock


def _private_secret(state_dir, name, generate):
    folder = Path(state_dir) / ".zoom-capture-secrets"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
        raise ValueError("Secret storage must be a private local directory.")
    if os.name == "posix" and (
        folder.stat().st_mode & 0o077 or folder.stat().st_uid != os.geteuid()
    ):
        raise ValueError(
            "Restrict the secret directory to its service owner (mode 0700)."
        )
    path = folder / name
    with FileLock(str(folder / "initialize.lock"), timeout=10):
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(path, flags, 0o600)
        except FileExistsError:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or (
                os.name == "posix"
                and (info.st_mode & 0o077 or info.st_uid != os.geteuid())
            ):
                raise ValueError(
                    "Secret files must be regular files readable only by their owner."
                )
            value = path.read_text(encoding="ascii").strip()
        else:
            value = generate()
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
        if len(value) < 32:
            raise ValueError(
                "Installation secret is incomplete. Restore it from a protected backup."
            )
        return value


def signing_key(state_dir):
    value = os.environ.get("FLASK_SECRET_KEY")
    if value is None:
        return _private_secret(state_dir, "session.key", lambda: secrets.token_hex(32))
    if (
        len(value) < 32
        or len(set(value)) < 8
        or any(
            word in value.upper()
            for word in ("GENERATE_AND_PASTE", "CHANGE_ME", "PLACEHOLDER")
        )
    ):
        raise ValueError(
            "FLASK_SECRET_KEY must be a private random key of at least 32 characters."
        )
    return value


def bootstrap_token(state_dir):
    return _private_secret(state_dir, "setup.key", lambda: secrets.token_urlsafe(32))


def encryption_key(state_dir):
    value = os.environ.get("ZOOM_CAPTURE_ENCRYPTION_KEY")
    if value is None:
        value = _private_secret(
            state_dir, "credentials.key", lambda: Fernet.generate_key().decode()
        )
    try:
        return Fernet(value.encode("ascii"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError(
            "Invalid encryption key. Restore the original Fernet key."
        ) from exc
