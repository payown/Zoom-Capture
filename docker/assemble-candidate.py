"""Assemble a two-platform OCI index from native archives matched to qualification evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tarfile


IMAGE_TYPE = "application/vnd.oci.image.manifest.v1+json"
INDEX_TYPE = "application/vnd.oci.image.index.v1+json"


def digest(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def copy_blob(archive, blobs, identifier):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", identifier):
        raise ValueError("Invalid OCI digest")
    path = blobs / identifier.removeprefix("sha256:")
    if not path.exists():
        item = archive.getmember("blobs/sha256/" + path.name)
        if not item.isreg():
            raise ValueError("Expected a regular file in the qualified OCI archive")
        with archive.extractfile(item) as source, path.open("xb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
        if digest(path) != identifier:
            raise ValueError("OCI blob differs from its digest")
    return path


def import_platform(evidence, archive, blobs, revision, arch):
    approved = json.loads((evidence / "oci-first.json").read_bytes())
    if approved != json.loads((evidence / "oci-second.json").read_bytes()):
        raise ValueError("Cold qualification builds differ")
    if (approved["revision"], approved["architecture"]) != (revision, arch):
        raise ValueError("Qualification does not match the requested commit and architecture")
    if digest(archive) != approved["archive"]:
        raise ValueError("Rebuilt archive differs from qualification")

    with tarfile.open(archive, "r:") as source:
        manifest_path = copy_blob(source, blobs, approved["manifest"])
        manifest = json.loads(manifest_path.read_bytes())
        if manifest["mediaType"] != IMAGE_TYPE or manifest["config"]["digest"] != approved["config"]:
            raise ValueError("Unexpected platform manifest")
        config = json.loads(copy_blob(source, blobs, approved["config"]).read_bytes())
        if (config["os"], config["architecture"]) != ("linux", arch):
            raise ValueError("Wrong image platform")
        if [layer["digest"] for layer in manifest["layers"]] != approved["layers"]:
            raise ValueError("Image layers differ from qualification")
        for layer in manifest["layers"]:
            copy_blob(source, blobs, layer["digest"])
    return {"mediaType": IMAGE_TYPE, "digest": approved["manifest"], "size": manifest_path.stat().st_size,
            "platform": {"os": "linux", "architecture": arch}}


def assemble(evidence, rebuilt, layout, *, revision, version):
    layout.mkdir()
    blobs = layout / "blobs/sha256"
    blobs.mkdir(parents=True)
    descriptors = [
        import_platform(evidence / arch, rebuilt / arch / "zoom-capture.oci.tar", blobs, revision, arch)
        for arch in ("amd64", "arm64")
    ]
    index = encode({"schemaVersion": 2, "mediaType": INDEX_TYPE, "manifests": descriptors, "annotations": {
        "org.opencontainers.image.version": version, "org.opencontainers.image.revision": revision}})
    identifier = hashlib.sha256(index).hexdigest()
    (blobs / identifier).write_bytes(index)
    index_digest = "sha256:" + identifier
    (layout / "oci-layout").write_bytes(encode({"imageLayoutVersion": "1.0.0"}))
    (layout / "index.json").write_bytes(encode({"schemaVersion": 2, "manifests": [{
        "mediaType": INDEX_TYPE, "digest": index_digest, "size": len(index),
        "annotations": {"org.opencontainers.image.ref.name": "candidate"}}]}))
    return {"digest": index_digest, **{item["platform"]["architecture"]: item["digest"] for item in descriptors}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="Directory containing AMD64 and ARM64 qualification subdirectories")
    parser.add_argument("rebuilt", type=Path, help="Directory containing each architecture's zoom-capture.oci.tar")
    parser.add_argument("layout", type=Path, help="New directory for the assembled OCI layout")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(json.dumps(assemble(args.evidence, args.rebuilt, args.layout, revision=args.revision, version=args.version)))
