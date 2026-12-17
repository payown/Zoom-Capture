"""Container-only admission, ownership, runtime qualification and local health."""

import hashlib
import http.client
import importlib.util
import json
import os
import platform
import re
import shutil
import sqlite3
import ssl
import stat
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path, PurePosixPath

from filelock import FileLock, Timeout
from requests.certs import where as requests_ca_bundle
from urllib3.util.ssl_ import create_urllib3_context

from file_manager import sync_directory
from runtime_check import configure_journal, inventory, review_items

STATE = Path("/data/state")
ARCHIVE = Path("/data/archive")
LOGS = Path("/data/logs")
LOCK = ".zoom-capture-service.lock"
MOUNT_TYPES = {"ext4", "xfs", "btrfs"}


def resolver_disables_aaaa(config, options):
    """Detect glibc's no-aaaa resolver option (CVE-2026-148716)."""
    for line in config.splitlines():
        fields = re.split(r"[#;]", line, maxsplit=1)[0].split()
        if fields[:1] == ["options"] and "no-aaaa" in fields[1:]:
            return True
    return "no-aaaa" in options.split()


class ContainerError(RuntimeError):
    """Operator-safe diagnostic."""


def check_private_state(directory):
    folder = directory / ".zoom-capture-secrets"
    if os.path.lexists(folder):
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != os.geteuid() or info.st_gid != os.getegid()):
            raise ContainerError("The secrets directory must be service-owned and mode 0700.")
    private = (".env", "config.json", "zoom_capture.db", "zoom_capture.db-wal", "zoom_capture.db-shm",
               "zoom_capture.db-journal", ".zoom-capture-secrets/credentials.key",
               ".zoom-capture-secrets/session.key", ".zoom-capture-secrets/setup.key",
               ".zoom-capture-secrets/enrollment.key")
    for name in private:
        try:
            info = (directory / name).lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077
                or info.st_uid != os.geteuid() or info.st_gid != os.getegid()):
            raise ContainerError(f"{name} must be a private, service-owned regular file. Inspect the storage and backup.")


def check_mounts(paths=(STATE, ARCHIVE, LOGS), mountinfo=Path("/proc/self/mountinfo")):
    mounts = {}
    for line in mountinfo.read_text().splitlines():
        mount, fs = line.split(" - ", 1)
        fields, superblock = mount.split(), fs.split()
        mounts[fields[4]] = (fields, superblock)
    identities = set()
    sources = []
    for path in paths:
        if str(path) not in mounts:
            raise ContainerError(f"Missing persistent mount at {path}. Check the Compose bind source.")
        fields, superblock = mounts[str(path)]
        if superblock[0] not in MOUNT_TYPES:
            raise ContainerError(f"Unsupported filesystem for {path}. Use local ext4, XFS or Btrfs.")
        if "rw" not in fields[5].split(",") or "rw" not in superblock[2].split(","):
            raise ContainerError(f"{path} must be mounted read-write. Check the host and Compose mount options.")
        # Bind targets can be siblings in the container even when their sources overlap.
        # mountinfo escapes spaces but never escapes the '/' component separator.
        source = PurePosixPath(fields[3])
        if any(fields[2] == device and (source.is_relative_to(prior) or prior.is_relative_to(source))
               for device, prior in sources):
            raise ContainerError("State, archive and log bind sources overlap. Use separate host directories.")
        sources.append((fields[2], source))
        if any(name.startswith(str(path) + "/") for name in mounts):
            raise ContainerError(f"Nested mounts under {path} would split the storage boundary.")
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != os.geteuid() or info.st_gid != os.getegid()):
            raise ContainerError(f"{path} must be a real UID/GID 10001:10001 directory with mode 0700.")
        identity = info.st_dev, info.st_ino
        if identity in identities:
            raise ContainerError("State, archive and logs must be distinct directories.")
        identities.add(identity)


@contextmanager
def own_storage(directory):
    if directory != STATE or os.geteuid() != 10001 or os.getegid() != 10001:
        raise ContainerError("Use the service identity 10001:10001 and state directory /data/state.")
    check_mounts()
    with ExitStack() as stack:
        try:
            for path in (STATE, ARCHIVE):
                stack.enter_context(FileLock(str(path / LOCK), timeout=0, mode=0o600))
        except Timeout:
            raise ContainerError("A service or backup already owns these directories.") from None
        if os.path.lexists(STATE / ".restore-incomplete"):
            raise ContainerError("Restore is incomplete. Verify or repeat the restore into empty storage.")
        if (ARCHIVE / ".zoom-capture-installation").exists() and (
                not (STATE / "zoom_capture.db").is_file() or not (STATE / "config.json").is_file()):
            raise ContainerError("Archive belongs to an existing installation. Restore its matching state.")
        for path in (STATE, ARCHIVE, LOGS):
            try:
                with tempfile.TemporaryDirectory(prefix=".preflight-", dir=path) as probe:
                    test_dir = Path(probe)
                    staged = test_dir / "private"
                    with staged.open("xb") as handle:
                        handle.write(b"storage preflight")
                        handle.flush()
                        os.fsync(handle.fileno())
                    if path == ARCHIVE:
                        os.link(staged, test_dir / "published")
                    sync_directory(test_dir)
                sync_directory(path)
            except OSError:
                raise ContainerError(f"Write, sync or publication check failed for {path}. Check mount access and free space.") from None
        yield


def bind_archive(installation, archive=ARCHIVE):
    marker = archive / ".zoom-capture-installation"
    # Publish a complete identity atomically; a crash before publication can retry.
    if not marker.exists():
        fd, pending = tempfile.mkstemp(dir=archive, prefix=".bind-")
        try:
            with os.fdopen(fd, "w", encoding="ascii", newline="\n") as stream:
                stream.write(installation + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(pending, marker)
            except FileExistsError:
                pass
        finally:
            os.unlink(pending)
    if marker.is_symlink() or not marker.is_file() or marker.read_bytes() != (installation + "\n").encode("ascii"):
        raise ContainerError("Archive belongs to different state. Restore the matching installation.")
    sync_directory(archive)


def _output(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=30, check=True).stdout


def qualify(*, inspect_installation=True):
    result = inventory()
    result["architecture"] = platform.machine()
    result["sqlite_libraries"] = sorted({line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines()
                                         if "/libsqlite3.so" in line})
    result["revision"] = os.environ.get("ZOOM_CAPTURE_REVISION", "unknown")
    result["upstream_version_review"] = review_items(result)
    problems = set(result["upstream_version_review"])
    result["resolver_no_aaaa"] = resolver_disables_aaaa(
        Path("/etc/resolv.conf").read_text(), os.environ.get("RES_OPTIONS", "")
    )
    if result["resolver_no_aaaa"]:
        problems.add("unsafe no-aaaa resolver option")
    # Load the same CA file that Requests selects for its default HTTPS adapter.
    context = create_urllib3_context()
    context.load_verify_locations(cafile=requests_ca_bundle())
    result["https_client"] = {
        "trusted_ca_count": context.cert_store_stats()["x509_ca"],
        "certificate_required": context.verify_mode == ssl.CERT_REQUIRED,
        "checks_hostname": context.check_hostname,
    }
    if not all(result["https_client"].values()):
        problems.add("HTTPS certificate verification")
    if result["architecture"] not in ("x86_64", "aarch64"):
        problems.add("architecture")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "journal.db"
        with closing(sqlite3.connect(path)) as db:
            result["sqlite_fts5"] = bool(db.execute(
                "SELECT sqlite_compileoption_used('ENABLE_FTS5')"
            ).fetchone()[0])
            if result["sqlite_fts5"]:
                problems.add("SQLite FTS5 enabled")
            configure_journal(db)
            with db:
                db.execute("CREATE TABLE probe(value INTEGER)")
                db.execute("INSERT INTO probe VALUES(1)")
        with closing(sqlite3.connect(path)) as db:
            result["observed_journal"] = db.execute("PRAGMA journal_mode").fetchone()[0]
            if db.execute("SELECT value FROM probe").fetchone() != (1,):
                problems.add("sqlite transaction")
    if (result["sqlite"] != "3.55.0" or result["observed_journal"] != "wal" or sqlite3.threadsafety != 3
            or "/opt/zoom-capture/lib/libsqlite3.so.0" not in result["sqlite_libraries"]):
        problems.add("sqlite runtime")
    if inspect_installation and (STATE / "zoom_capture.db").is_file():
        with closing(sqlite3.connect((STATE / "zoom_capture.db").as_uri() + "?mode=ro", uri=True)) as db:
            result["installation_journal"] = db.execute("PRAGMA journal_mode").fetchone()[0]
            if result["installation_journal"] != result["journal_policy"]:
                problems.add("installation journal")
    executable = shutil.which("ffmpeg")
    if executable:
        result["ffmpeg_build_configuration"] = _output(executable, "-buildconf").strip()
        result["audio_decoders"] = sorted(re.findall(
            r"^\s*A[.A-Z]{5}\s+([A-Za-z0-9_.-]+)(?:\s|$)", _output(executable, "-decoders"), re.MULTILINE))
        with open(executable, "rb") as stream:
            result["ffmpeg_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        if not {"aac", "alac"}.issubset(result["audio_decoders"]):
            problems.add("required audio decoders")
        for option, required in (("-demuxers", "mov"), ("-muxers", "streamhash"), ("-encoders", "pcm_s16le")):
            if not re.search(r"\b" + required + r"\b", _output(executable, option)):
                problems.add(required)
    result["system_packages"] = _output(
        "dpkg-query", "-W", "-f", "${binary:Package}=${Version}\n",
        "libssl3t64", "libsqlite3-0", "libc6", "libzstd1", "ca-certificates"
    ).splitlines()
    if not any(re.fullmatch(r"libssl3t64:(amd64|arm64)=3\.5\.10-1~deb13u1", package)
               for package in result["system_packages"]):
        problems.add("Debian OpenSSL package")
    dependencies = {}
    targets = [sys.executable, shutil.which("ffmpeg"), shutil.which("ffprobe")]
    for module in ("_ssl", "_hashlib", "_sqlite3", "cryptography.hazmat.bindings._rust"):
        targets.append(importlib.util.find_spec(module).origin)
    for target in targets:
        if target is None:
            problems.add("missing native executable")
            continue
        # ldd runs only against trusted image files. Drop randomized load addresses.
        libraries = [re.sub(r"\s+\(0x[\da-fA-F]+\)$", "", line.strip())
                     for line in _output("ldd", target).splitlines()]
        dependencies[target] = libraries
        if any("not found" in line for line in libraries):
            problems.add("unresolved native dependency")
    result["native_dependencies"] = dependencies
    result["blockers"] = sorted(problems)
    return result


def health():
    check_mounts()
    with closing(http.client.HTTPConnection("127.0.0.1", 5000, timeout=3)) as conn:
        conn.request("GET", "/")
        response = conn.getresponse()
        if response.status != 302 or response.getheader("Location") not in ("/login", "/setup"):
            raise ContainerError("Dashboard health check failed.")
    with closing(sqlite3.connect((STATE / "zoom_capture.db").as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        if not db.execute("SELECT 1 FROM worker_clock WHERE id=1").fetchone():
            raise ContainerError("Database health check failed.")


def check_runtime():
    report = qualify()
    print(json.dumps(report, indent=2))
    return int(bool(report["blockers"]))


if __name__ == "__main__":
    if sys.argv[1:] != ["health"]:
        sys.exit("Use python service.py check-runtime or python container_runtime.py health.")
    try:
        health()
    except (ContainerError, OSError, sqlite3.Error, http.client.HTTPException):
        sys.exit("Local dashboard, database or mounted storage is unavailable.")
