"""Confinement, portable archive names and validation of staged Zoom audio."""
import hashlib
import os
import re
import stat
import subprocess
import unicodedata
from datetime import date
from pathlib import Path


class FileValidationError(ValueError):
    """The candidate does not contain a complete, decodable audio track."""


class ArchivePathError(OSError):
    """The configured storage or a path component is unsafe or unavailable."""


def is_alias(path):
    try:
        mode = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(mode.st_mode) or bool(
        getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def checked_root(path):
    root = Path(path)
    if not root.is_absolute() or ".." in root.parts:
        raise ArchivePathError("Configure an absolute archive directory without parent references")
    if any(is_alias(part) for part in (root, *root.parents)) or not root.is_dir():
        raise ArchivePathError("Configured archive storage is unavailable or contains a link or junction")
    return root


def checked_path(root, relative):
    """Reject link/junction traversal in the service-owned archive tree."""
    rel = Path(relative)
    if rel.is_absolute() or rel.anchor or ".." in rel.parts:
        raise ArchivePathError("Invalid archive path in state")
    path = root
    for part in rel.parts:
        path = path / part
        if is_alias(path):
            raise ArchivePathError("A link or junction blocks this archive path")
    return path


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def sync_directory(directory):
    # Windows lacks directory fsync. Recovery verifies the bytes after restart.
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class FileManager:
    def __init__(self, base_archive_path):
        self._base_path = Path(base_archive_path)

    @staticmethod
    def sanitize_filename(name: str, max_length: int = 170) -> str:
        value = unicodedata.normalize("NFC", str(name or ""))
        value = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", value)
        value = "".join(c for c in value if unicodedata.category(c) != "Cf")
        value = re.sub(r"[_\s]+", "_", value).strip("_. ")
        value = value.encode("utf-8")[:max_length].decode("utf-8", "ignore").rstrip(". ")
        if not value:
            return "recording"
        if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)",
                        value.split(".")[0]):
            return "_" + value
        return value

    def ensure_directory(self, recording_date: date, account_name: str) -> Path:
        root = checked_root(self._base_path)
        target = root
        for part in (recording_date.strftime("%Y%m%d"), self.sanitize_filename(account_name, 80)):
            parent = target
            target = checked_path(root, (target / part).relative_to(root))
            if not target.exists():
                target.mkdir(mode=0o700, exist_ok=True)
                sync_directory(parent)
            if not target.is_dir() or target.stat().st_dev != root.stat().st_dev:
                raise ArchivePathError("Archive directory crosses a storage boundary")
        return target

    def build_filename(self, recording_date: date, meeting_topic: str) -> str:
        return f"{recording_date:%Y%m%d}{self.sanitize_filename(meeting_topic)}.m4a"

    def get_target_path(self, recording_date: date, account_name: str, meeting_topic: str) -> Path:
        return self.ensure_directory(recording_date, account_name) / self.build_filename(
            recording_date, meeting_topic)

    def validate_m4a(self, file_path: Path) -> bool:
        """Check complete outer boxes, then decode the audio track through EOF."""
        path = Path(file_path)
        size = path.stat().st_size
        media = False
        with path.open("rb") as stream:
            while stream.tell() < size:
                start = stream.tell()
                header = stream.read(8)
                if len(header) != 8:
                    raise FileValidationError("Incomplete media box header")
                length = int.from_bytes(header[:4], "big")
                if length == 1:
                    extended = stream.read(8)
                    if len(extended) != 8:
                        raise FileValidationError("Incomplete extended media box header")
                    length = int.from_bytes(extended, "big")
                elif length == 0:
                    length = size - start
                header_size = stream.tell() - start
                if length < header_size or start + length > size:
                    raise FileValidationError("Incomplete media container")
                if header[4:] == b"mdat" and length > header_size:
                    media = True
                stream.seek(start + length)
        if not media:
            raise FileValidationError("Audio media data is missing")
        try:
            result = subprocess.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
                 "-protocol_whitelist", "file", "-enable_drefs", "0", "-f", "mov", "-i", str(path),
                 "-map", "0:a:0", "-vn", "-sn", "-dn", "-progress", "pipe:1",
                 "-nostats", "-f", "null", "-"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=21600, check=False)
        except FileNotFoundError:
            raise ArchivePathError("Install FFmpeg to validate staged recordings") from None
        except subprocess.TimeoutExpired:
            raise FileValidationError("Audio decoding timed out") from None
        if result.returncode or not any(int(t) > 0 for t in re.findall(
                rb"(?m)^out_time_us=(-?\d+)", result.stdout)):
            raise FileValidationError("Audio track is missing, damaged, or has no decodable samples")
        return True

    @staticmethod
    def human_readable_size(size_bytes: int) -> str:
        if not size_bytes:
            return "0 B"
        amount = float(size_bytes)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if amount < 1024 or unit == "TB":
                return f"{amount:.1f} {unit}"
            amount /= 1024
