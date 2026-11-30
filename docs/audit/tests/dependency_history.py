"""Read distribution metadata and reachable Git blobs. Never emit matched values.

Run with the audit interpreter, from the root of the repository.
"""
import argparse
import collections
import importlib.metadata as md
import json
import re
import subprocess
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def dependency_inventory(destination):
    direct = [Requirement(line) for line in Path("requirements.txt").read_text().splitlines()
              if line and not line.startswith("#")]
    queue = collections.deque(direct)
    seen = {}
    while queue:
        req = queue.popleft()
        name = canonicalize_name(req.name)
        if name in seen:
            continue
        dist = md.distribution(req.name)
        metadata = dist.metadata
        deps = [Requirement(item) for item in dist.requires or []]
        active = [r for r in deps if r.marker is None or r.marker.evaluate({"extra": ""})]
        license_class = [v.split(" :: ")[-1] for v in metadata.get_all("Classifier", [])
                         if v.startswith("License ::") and v != "License :: OSI Approved"]
        lic = metadata.get("License-Expression") or "; ".join(license_class)
        if not lic:
            lic = (metadata.get("License") or "see distribution license files").strip().splitlines()[0][:100]
        seen[name] = dict(name=metadata["Name"], version=dist.version,
                          python=metadata.get("Requires-Python", "unspecified"), license=lic,
                          dependencies=[str(r) for r in active],
                          direct=any(canonicalize_name(r.name) == name for r in direct),
                          unmet=[str(r) for r in active if md.version(r.name) not in r.specifier])
        queue.extend(active)
    rows = [seen[k] for k in sorted(seen)]
    Path(destination).write_text("".join(f"{r['name']}=={r['version']}\n" for r in rows),
                                 encoding="utf-8")
    print(json.dumps(rows, indent=2))


def scan_history():
    def git(*args):
        return subprocess.check_output(["git", *args])

    commits = git("rev-list", "--all").splitlines()
    objects = {}
    for commit in commits:
        for row in git("ls-tree", "-rz", commit.decode()).split(b"\0"):
            if not row:
                continue
            header, path = row.split(b"\t", 1)
            _, typ, oid = header.split()
            if typ == b"blob":
                objects.setdefault(oid, set()).add(path)
    patterns = {
        "private_key_or_provider_token": rb"(-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{12,})",
        "literal_secret_assignment": rb"""(?im)(?:client_secret|FLASK_SECRET_KEY|ZOOM_CAPTURE_ENCRYPTION_KEY|access_token)["']?\s*[:=]\s*["']([A-Za-z0-9_./+=-]{18,})["']""",
        "bearer_literal": rb"(?i)Bearer [A-Za-z0-9._/-]{22,}",
    }
    hits = collections.Counter()
    for oid in objects:
        body = git("cat-file", "blob", oid.decode())
        for label, pattern in patterns.items():
            for match in re.finditer(pattern, body):
                val = match.group(0).lower()
                if any(s in val for s in [b"generate_and_paste", b"change_me", b"example"]):
                    continue
                hits[label] += 1
    fixed = Path("fixed").read_bytes()
    print(json.dumps(dict(commits=len(commits), blobs=len(objects),
                          config_env_archive_blobs=sum(any(
                              p.lower().endswith((b"/.env", b".m4a", b".db", b"config.json")) or p == b".env"
                              for p in paths) for paths in objects.values()),
                          historic_claude_settings=any(b".claude/settings.local.json" in paths
                                                       for paths in objects.values()),
                          fixed_bytes=len(fixed), fixed_lines=len(fixed.splitlines()),
                          fixed_security_terms={k:fixed.lower().count(k.encode()) for k in
                                                ["security", "severity", "vulnerab", "issue", "finding"]},
                          literal_pattern_hits=dict(hits)), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pins")
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    if args.pins:
        dependency_inventory(args.pins)
    if args.history:
        scan_history()
