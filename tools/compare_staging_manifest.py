"""Compare a closed staging run to an independently prepared Zoom inventory, offline."""
import argparse
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path


def token(key, identity):
    message = json.dumps(identity, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def clean_media_report(command, limit):
    """Read a bounded machine report. Any error-level diagnostic invalidates it."""
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child:
        def read(stream, allowed):
            data = stream.read(allowed + 1)
            if len(data) > allowed:
                child.kill()
            return data

        # A decoder may report damaged packets on stderr yet exit successfully.
        # Consume both pipes while the child runs and retain at most one diagnostic byte.
        with ThreadPoolExecutor(max_workers=2) as readers:
            output = readers.submit(read, child.stdout, limit)
            errors = readers.submit(read, child.stderr, 0)
            try:
                status = child.wait(timeout=21600)
            finally:
                if child.poll() is None:
                    child.kill()
        report = output.result()
        return report if status == 0 and not errors.result() and len(report) <= limit else b""


def audio_decodes(path):
    # This gate independently enumerates tracks and hashes each decoded PCM stream.
    # It does not depend on the application's parser for either streamhash version.
    source = ["-protocol_whitelist", "file", "-err_detect", "crccheck+bitstream+buffer+explode",
              "-f", "mov", "-enable_drefs", "0", "-i", str(path)]
    streams = clean_media_report(["ffprobe", "-v", "error", *source, "-select_streams", "a",
                                  "-show_entries", "stream=index", "-of", "json"], 1024 * 1024)
    try:
        tracks = [stream["index"] for stream in json.loads(streams)["streams"]]
    except (TypeError, KeyError, ValueError):
        return False
    if not tracks or any(type(index) is not int or index < 0 for index in tracks):
        return False
    if len(set(tracks)) != len(tracks):
        return False
    empty = hashlib.sha256(b"").hexdigest().encode("ascii")
    for index in tracks:
        digest = clean_media_report(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
                                     "-max_error_rate", "0", *source, "-map", f"0:{index}",
                                     "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256",
                                     "pipe:1"], 128).strip()
        if not re.fullmatch(rb"SHA256=[0-9a-fA-F]{64}", digest) or digest.lower().endswith(empty):
            return False
    return True


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def checked_record(root, relative):
    path = Path(relative)
    if not path.parts or path.is_absolute() or path.anchor or ".." in path.parts:
        raise ValueError("Invalid receipt destination")
    candidate = root
    for part in path.parts:
        candidate = candidate / part
        info = candidate.lstat()
        if linked(info) or info.st_dev != root.stat().st_dev:
            raise ValueError("Linked receipt destination or different storage device")
    if not candidate.is_file() or not candidate.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise ValueError("Missing regular archive file")
    return candidate


def compare(inventory, db_path, root, job_id, key):
    accounts = inventory["accounts"]
    if len(key) < 32 or not isinstance(accounts, dict) or not accounts:
        raise ValueError("Provide a private comparison key and account mapping")
    local_to_alias = {local: alias for alias, local in accounts.items()}
    if len(accounts) != len(local_to_alias):
        raise ValueError("Each local account requires a unique comparison alias")
    source = {}
    for item in inventory["files"]:
        identity = (item["account"], item["host"], item["meeting"], item["file"])
        if not all(isinstance(v, str) and v for v in identity) or identity[0] not in accounts:
            raise ValueError("Incomplete source identity or unknown account")
        if identity in source or type(item.get("ready")) is not bool:
            raise ValueError("Duplicate source identity or missing availability")
        if item.get("size") is not None and (type(item["size"]) is not int or item["size"] < 0):
            raise ValueError("Invalid source size")
        if item.get("sha256") is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", item["sha256"]):
            raise ValueError("Invalid reference checksum")
        source[identity] = item

    root = Path(root)
    if not root.is_absolute() or ".." in root.parts or not root.is_dir():
        raise ValueError("Use the configured absolute archive directory")
    if any(linked(part.lstat()) for part in (root, *root.parents)):
        raise ValueError("Linked archive root")
    root_name = os.path.normcase(str(root))
    path = Path(db_path).resolve(strict=True)
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Use a consistent standalone SQLite backup")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        job = conn.execute("SELECT state,success FROM worker_runs WHERE job_id=?", (job_id,)).fetchone()
        if not job or job["state"] == "running":
            raise ValueError("Select a completed staging run")
        bound = conn.execute("SELECT device,inode FROM archive_roots WHERE root=?", (root_name,)).fetchone()
        info = root.stat()
        if not bound or not info.st_ino or tuple(bound) != (str(info.st_dev), str(info.st_ino)):
            raise ValueError("Archive storage identity differs from the selected database")
        rows = conn.execute("""
            SELECT r.account,r.host,r.meeting,r.file,r.outcome,a.destination,a.size,a.sha256,a.status
            FROM run_files r LEFT JOIN archive_objects a ON a.root=? AND a.account_id=r.account
            AND a.host_id=r.host AND a.meeting_id=r.meeting AND a.file_id=r.file WHERE r.job_id=?
        """, (root_name, job_id)).fetchall()
    observed = {}
    for row in rows:
        alias = local_to_alias.get(row["account"])
        if alias is None:
            raise ValueError("Run contains an unmapped staging account")
        observed[(alias, row["host"], row["meeting"], row["file"])] = row
    issues = []
    files_seen = {}
    outcomes = Counter()
    checked = refs = 0

    def issue(identity, reason):
        issues.append({"identity_hmac": token(key, identity), "issue": reason})

    for identity in sorted(source.keys() | observed.keys()):
        if identity not in source:
            issue(identity, "extra discovery")
            continue
        if identity not in observed:
            issue(identity, "missing discovery")
            continue
        item, row = source[identity], observed[identity]
        outcomes[row["outcome"]] += 1
        if not item["ready"]:
            issue(identity, "awaiting provider availability")
            continue
        if row["outcome"] != "verified" or row["status"] != "verified":
            issue(identity, "expected file is unverified")
            continue
        if item.get("size") is None and not item.get("sha256"):
            issue(identity, "independent completeness evidence unavailable")
        try:
            local = checked_record(root, row["destination"])
            info = local.stat()
            if info.st_nlink != 1:
                issue(identity, "physical file has additional links")
            owner = (info.st_dev, info.st_ino) if info.st_ino else local.resolve()
            if owner in files_seen:
                issue(identity, "two identities share a physical file")
            files_seen[owner] = identity
            with local.open("rb") as media:
                digest = hashlib.file_digest(media, "sha256").hexdigest()
            if info.st_size != row["size"] or item.get("size", info.st_size) not in (None, info.st_size):
                issue(identity, "byte count mismatch")
            if digest != row["sha256"]:
                issue(identity, "receipt checksum mismatch")
            if item.get("sha256"):
                refs += 1
                if digest != item["sha256"].lower():
                    issue(identity, "independent source checksum mismatch")
            if not audio_decodes(local):
                issue(identity, "cannot decode nonempty audio through end of file")
            checked += 1
        except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
            issue(identity, "archive or decoder unavailable")
    return {"state": job["state"], "source_files": len(source), "run_files": len(rows),
            "local_files_checked": checked, "source_checksums_compared": refs,
            "outcomes_in_both": dict(sorted(outcomes.items())), "issues": issues,
            "passed": bool(job["success"] and not issues)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "database", "root", "key"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--job", required=True)
    args = parser.parse_args()
    try:
        report = compare(json.loads(args.inventory.read_text(encoding="utf-8-sig")), args.database,
                         args.root, args.job, args.key.read_bytes())
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print("Cannot compare. Check the private inventory, key, account mapping, completed job ID "
              "and standalone database backup.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
