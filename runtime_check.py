"""Native runtime inventory and the SQLite journal policy used by every service entry."""

import json
import platform
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import pyexpat

from cryptography.hazmat.backends.openssl.backend import backend


def journal_mode(version):
    # SQLite names these two maintenance branches as carrying the WAL-reset backport.
    fixed = (
        version >= (3, 51, 3)
        or version[:2] == (3, 50)
        and version >= (3, 50, 7)
        or version[:2] == (3, 44)
        and version >= (3, 44, 6)
    )
    return "wal" if fixed else "delete"


def configure_journal(db):
    wanted = journal_mode(sqlite3.sqlite_version_info)
    if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != wanted:
        actual = db.execute("PRAGMA journal_mode=" + wanted).fetchone()[0].lower()
        if actual != wanted:
            raise RuntimeError(
                "Cannot select the required SQLite journal. Stop other writers and check storage."
            )


def inventory():
    executable = shutil.which("ffmpeg")
    version = "unavailable"
    if executable:
        try:
            run = subprocess.run(
                [executable, "-version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
            version = next(iter(run.stdout.splitlines()), "unavailable")
        except (OSError, subprocess.SubprocessError):
            version = "unavailable"
    with sqlite3.connect(":memory:") as db:
        sqlite_source = db.execute("SELECT sqlite_source_id()").fetchone()[0]
    return {
        "python": platform.python_version(),
        "os": platform.platform(),
        "sqlite": sqlite3.sqlite_version,
        "sqlite_source": sqlite_source,
        "journal_policy": journal_mode(sqlite3.sqlite_version_info),
        "python_tls": ssl.OPENSSL_VERSION,
        "cryptography_openssl": backend.openssl_version_text(),
        "expat": pyexpat.EXPAT_VERSION,
        "ffmpeg": version,
        "ffmpeg_path": executable,
    }


def review_items(result):
    """Conservative upstream baselines. A distro backport requires separate vendor evidence."""
    python = {(3, 12): 16, (3, 13): 18}
    tls = {(3, 5): 10, (4, 0): 4, (4, 1): 1}
    media = {(7, 1): 5, (8, 0): 3, (8, 1): 4, (9, 0): 3, (9, 1): 0}
    checks = [
        ("python", r"^(\d+)\.(\d+)(?:\.(\d+))?", python),
        ("python_tls", r"^OpenSSL (\d+)\.(\d+)\.(\d+)", tls),
        ("cryptography_openssl", r"^OpenSSL (\d+)\.(\d+)\.(\d+)", tls),
        ("ffmpeg", r"^ffmpeg version n?(\d+)\.(\d+)(?:\.(\d+))?", media),
    ]
    review = []
    for name, pattern, branches in checks:
        matched = re.match(pattern + r"(?![.\da-z])", result[name], re.I)
        if matched:
            major, minor, patch = (int(part or 0) for part in matched.groups())
            minimum = branches.get((major, minor))
            if minimum is not None and patch >= minimum:
                continue
        review.append(name)
    return review


def main():
    result = inventory()
    result["requires_vendor_review"] = review_items(result)
    print(json.dumps(result, indent=2))
    return int(bool(result["requires_vendor_review"]))


if __name__ == "__main__":
    sys.exit(main())
