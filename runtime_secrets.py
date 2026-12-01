"""Owner-controlled installation secrets. Environment values take precedence."""

import os
import secrets
import stat
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from filelock import FileLock
from itsdangerous import BadSignature, TimestampSigner
from file_manager import sync_directory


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
            info = path.lstat()
        except FileNotFoundError:
            value = generate()
            fd, pending = tempfile.mkstemp(prefix="." + name + "-", suffix=".tmp", dir=folder)
            stage = Path(pending)
            try:
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    stream.write(value)
                    stream.flush()
                    os.fsync(stream.fileno())
                if os.name == "nt":
                    os.rename(stage, path)
                else:
                    os.link(stage, path)
            finally:
                stage.unlink(missing_ok=True)
        else:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or (
                os.name == "posix"
                and (info.st_mode & 0o077 or info.st_uid != os.geteuid())
            ):
                raise ValueError(
                    "Secret files must be regular files readable only by their owner."
                )
            value = path.read_text(encoding="ascii").strip()
        if len(value) < 32:
            raise ValueError(
                "Installation secret is incomplete. Restore it from a protected backup."
            )
        # Persist both the key's directory entry and a newly created secrets directory
        # before allowing any configuration transaction to depend on the key.
        sync_directory(folder)
        sync_directory(folder.parent)
        return value


def signing_key(state_dir):
    value = os.environ.get("FLASK_SECRET_KEY")
    if value is None:
        value = _private_secret(state_dir, "session.key", lambda: secrets.token_hex(32))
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


ENROLLMENT_SECONDS = 15 * 60


def _enrollment_signer(state_dir):
    # The legacy setup.key was itself a bearer credential. Never use it for signing.
    key = _private_secret(state_dir, "enrollment.key", lambda: secrets.token_hex(32))
    return TimestampSigner(key, salt="zoom-capture-owner-enrollment")


def bootstrap_token(state_dir):
    return _enrollment_signer(state_dir).sign(secrets.token_urlsafe(18)).decode("ascii")


def valid_bootstrap_token(state_dir, code):
    if not isinstance(code, str) or not code.isascii() or not 1 <= len(code) <= 256:
        return False
    if not (Path(state_dir) / ".zoom-capture-secrets" / "enrollment.key").is_file():
        return False
    try:
        _enrollment_signer(state_dir).unsign(code, max_age=ENROLLMENT_SECONDS)
    except BadSignature:
        return False
    return True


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
