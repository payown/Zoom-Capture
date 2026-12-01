"""Diagnose a failed byte comparison using image metadata and content hashes only."""

import hashlib
import json
import sys
import tarfile
from pathlib import Path


def entries(archive, digest):
    blob = archive.extractfile("blobs/sha256/" + digest.removeprefix("sha256:"))
    result = {}
    with tarfile.open(fileobj=blob, mode="r|*") as layer:
        for item in layer:
            metadata = (item.type, item.mode, item.uid, item.gid, item.mtime, item.linkname, item.pax_headers)
            content = hashlib.file_digest(layer.extractfile(item), "sha256").hexdigest() if item.isreg() else ""
            result[item.name] = (metadata, content)
    return result


def diagnose(first, second):
    a, b = (json.loads((root / "oci.json").read_text()) for root in (first, second))
    for field in ("index", "manifest", "config", "layers", "diff_ids"):
        if a[field] != b[field]:
            print(f"{field} differs")
    with tarfile.open(first / "zoom-capture.oci.tar") as left, tarfile.open(second / "zoom-capture.oci.tar") as right:
        for number, (x, y) in enumerate(zip(a["layers"], b["layers"])):
            if x == y:
                continue
            before, after = entries(left, x), entries(right, y)
            changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
            print(f"Layer {number} has {len(changed)} changed filesystem entries. First 40: {changed[:40]}")


if __name__ == "__main__":
    diagnose(*map(Path, sys.argv[1:]))
