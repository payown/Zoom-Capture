"""Confinement, portable archive names and validation of staged Zoom audio."""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path


class FileValidationError(ValueError):
    """The candidate does not contain a complete, decodable audio track."""


class ArchivePathError(OSError):
    """The configured storage or a path component is unsafe or unavailable."""


STORAGE_RESERVE = 256 * 1024**2


def require_download_space(directory, remaining=0):
    if shutil.disk_usage(directory).free < STORAGE_RESERVE + max(0, remaining or 0):
        raise ArchivePathError("New recording downloads are paused because local free space is low.")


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
    root_device = root.stat().st_dev
    for part in rel.parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ArchivePathError("A link or junction blocks this archive path")
        if info.st_dev != root_device:
            raise ArchivePathError("Archive path crosses a storage boundary")
    return path


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def decoded_audio_present(report):
    """Read FFmpeg streamhash v1 or v2 and require samples from every mapped track."""
    lines = report.splitlines()
    empty = hashlib.sha256(b"").hexdigest().encode("ascii")
    if b"#version: 2" in lines:
        if b"#format: stream checksums" not in lines or b"#hash: SHA256" not in lines:
            return False
        expected = {match[1] for line in lines
                    if (match := re.fullmatch(rb"#media_type ([0-9]+): audio", line))}
        records = [line for line in lines if not line.startswith(b"#")]
        pattern = rb"([0-9]+),\s*([1-9][0-9]*),\s*([0-9a-f]{64})"
    else:
        records = lines
        expected = {str(index).encode("ascii") for index in range(len(records))}
        pattern = rb"([0-9]+),a,SHA256=([0-9a-f]{64})"
    seen = set()
    for line in records:
        match = re.fullmatch(pattern, line)
        if not match or line.endswith(empty) or match[1] in seen:
            return False
        seen.add(match[1])
    return bool(seen and seen == expected)


def _has_decoder_diagnostics(stream):
    reported = False
    while stream.read(65536):
        reported = True
    return reported


def _decode_all_tracks(path):
    # Older decoders can emit error-level diagnostics and still exit successfully.
    # Drain those bytes concurrently and discard them without retaining paths or media.
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb") as diagnostics, ThreadPoolExecutor(max_workers=1) as pool:
        with os.fdopen(write_fd, "wb") as error_sink:
            errors = pool.submit(_has_decoder_diagnostics, diagnostics)
            result = subprocess.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
                 "-protocol_whitelist", "file", "-enable_drefs", "0", "-f", "mov", "-i", str(path),
                 "-map", "0:a", "-vn", "-sn", "-dn", "-c:a", "pcm_s16le",
                 "-nostats", "-f", "streamhash", "-hash", "sha256", "pipe:1"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=error_sink,
                timeout=21600, check=False)
        return result.returncode == 0 and not errors.result() and decoded_audio_present(result.stdout)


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
        """Check outer boxes and require nonempty decoded PCM from every audio track."""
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
            verified = _decode_all_tracks(path)
        except FileNotFoundError:
            raise ArchivePathError("Install FFmpeg to validate staged recordings") from None
        except subprocess.TimeoutExpired:
            raise FileValidationError("Audio decoding timed out") from None
        if not verified:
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
