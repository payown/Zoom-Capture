"""Emit comparable, recording-free evidence from the installed native image."""

import hashlib
import json
import os
import platform
import sqlite3
import ssl
import stat
import subprocess
import sys
import sysconfig
from contextlib import closing
from importlib.metadata import distributions
from pathlib import Path

from cryptography.hazmat.backends.openssl.backend import backend


def entry(path):
    info = path.lstat()
    record = {"mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid}
    if stat.S_ISLNK(info.st_mode):
        record["link"] = os.readlink(path)
    elif stat.S_ISREG(info.st_mode):
        with path.open("rb") as stream:
            record["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    elif not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Unexpected file type in image at {path}")
    return record


def manifest():
    with closing(sqlite3.connect(":memory:")) as db:
        sqlite_source = db.execute("SELECT sqlite_source_id()").fetchone()[0]
    version = {
        "machine": platform.machine(), "revision": os.environ["ZOOM_CAPTURE_REVISION"],
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "sqlite_source": sqlite_source,
        "python_openssl": ssl.OPENSSL_VERSION, "pyca_openssl": backend.openssl_version_text(),
        "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines(),
    }
    roots = {Path("/app"), Path(sysconfig.get_path("purelib")), Path(sysconfig.get_path("platlib"))}
    paths = {Path(sys.executable), Path(sys.executable).resolve(), Path("/usr/local/bin/ffmpeg"),
             Path("/usr/local/bin/ffprobe")}
    for path in (Path("/etc/ssl/openssl.cnf"), Path("/etc/ssl/certs/ca-certificates.crt")):
        paths.update((path, path.resolve(strict=True)))
    for line in Path("/proc/self/maps").read_text().splitlines():
        mapped = line.split(maxsplit=5)
        if len(mapped) == 6 and mapped[5].startswith("/") and ".so" in Path(mapped[5]).name:
            paths.add(Path(mapped[5]))
    if Path("/opt/zoom-capture/lib/libsqlite3.so.0") not in paths:
        raise RuntimeError("The pinned private SQLite library is absent from this process.")
    for root in roots:
        paths.add(root)
        paths.update(root.rglob("*"))
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "-f", "${binary:Package}\t${Architecture}\t${Version}\t${db:Status-Status}\n"],
        text=True,
    )
    return {
        "runtime": version,
        "files": {str(path): entry(path) for path in paths},
        "debian_packages": sorted(line.rsplit("\t", 1)[0] for line in packages.splitlines()
                                  if line.rsplit("\t", 1)[-1] == "installed"),
        "python_packages": sorted([pkg.metadata["Name"], pkg.version] for pkg in distributions()),
    }


if __name__ == "__main__":
    print(json.dumps(manifest(), sort_keys=True, indent=2))
