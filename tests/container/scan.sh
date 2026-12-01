#!/bin/bash
# Run on the disposable CI runner. Scan before starting any test containers with credentials.
set -euo pipefail
scanner="$RUNNER_TEMP/qualified-trivy"
case "${1:?Specify install, source-secrets, image-secrets or inventory}" in
  install)
    case "$(uname -m)" in
      x86_64) arch=64bit; digest=bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf ;;
      aarch64) arch=ARM64; digest=ab9d51f86e6a5fb936f605faff6b593ac51bc378fff4d3e8b9d58358b9c367c3 ;;
      *) exit 1 ;;
    esac
    mkdir -p "$scanner"
    curl --fail --silent --show-error --location --retry 3 "https://github.com/aquasecurity/trivy/releases/download/v0.76.2/trivy_0.76.2_Linux-${arch}.tar.gz" -o "$scanner/release"
    echo "$digest  $scanner/release" | sha256sum -c -
    tar -xzf "$scanner/release" -C "$scanner" trivy
    exit ;;
  source-secrets)
    source_tree=$(mktemp -d)
    git archive HEAD | tar -x -C "$source_tree"
    exec "$scanner/trivy" fs --scanners secret --exit-code 1 --quiet --format json --output /dev/null "$source_tree" ;;
  image-secrets)
    exec "$scanner/trivy" image --scanners secret --image-config-scanners secret --exit-code 1 --quiet --format json --output /dev/null "$ZOOM_CAPTURE_IMAGE" ;;
  inventory) ;;
  *) exit 2 ;;
esac
mkdir -p evidence
"$scanner/trivy" image --scanners vuln --list-all-pkgs --format json --output evidence/vulnerabilities.json "$ZOOM_CAPTURE_IMAGE"
"$scanner/trivy" version --format json > evidence/scanner-version.json
"$scanner/trivy" image --format cyclonedx --output evidence/sbom.json "$ZOOM_CAPTURE_IMAGE"
docker run --rm --network none --entrypoint dpkg-query "$ZOOM_CAPTURE_IMAGE" \
  -W -f='${Package}\t${Version}\t${db:Status-Status}\n' > "$scanner/debian-packages.tsv"
python3 tests/container/scan_coverage.py "$scanner/debian-packages.tsv"
# OS package scanners cannot identify both custom native builds. Record their
# exact upstream distributions alongside the detected Python and OS packages.
python3 - <<'PY'
import json
from pathlib import Path

path = Path("evidence/sbom.json")
sbom = json.loads(path.read_text())
for name, version, url, sha256 in [
    ("ffmpeg", "9.1", "https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz",
     "1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433"),
    ("sqlite", "3.54.1", "https://sqlite.org/2026/sqlite-amalgamation-3540100.zip",
     "0a9c8e34352dad46006aa82836d5383bff9dc6bc9ce5a60553c05aa30e6ad1f9"),
]:
    purl = f"pkg:generic/{name}@{version}"
    sbom["components"].append({
        "type": "application" if name == "ffmpeg" else "library", "name": name, "version": version,
        "bom-ref": purl, "purl": purl, "externalReferences": [{"type": "distribution", "url": url,
            "hashes": [{"alg": "SHA-256", "content": sha256}]}],
    })
inventory = json.loads(Path("evidence/runtime.json").read_text())
for name, version, origin in (
    ("cpython", inventory["python"], "Docker Official Image for Python"),
    ("expat", inventory["expat"].removeprefix("expat_"), "Reported by the CPython pyexpat extension"),
    ("openssl", inventory["cryptography_openssl"].split()[1], "Embedded in PyCA cryptography wheel"),
):
    purl = f"pkg:generic/{name}@{version}"
    sbom["components"].append({"type": "application" if name == "cpython" else "library",
        "name": name, "version": version, "description": origin, "purl": purl, "bom-ref": purl})
path.write_text(json.dumps(sbom))
PY
# Report counts and advisory IDs. The independent secret scans keep match text private.
python3 - <<'PY'
import collections, json, sys
items = [v for r in json.load(open('evidence/vulnerabilities.json'))['Results'] for v in r.get('Vulnerabilities', [])]
print('Findings by severity and fix availability:', dict(collections.Counter((v['Severity'],bool(v.get('FixedVersion'))) for v in items)))
blocking = sorted({(v['VulnerabilityID'],v['PkgName'],v.get('FixedVersion') or 'no package fix reported')
                   for v in items if v['Severity'] == 'CRITICAL' or (v['Severity'] == 'HIGH' and v.get('FixedVersion'))})
for finding in blocking:
    print('Blocking finding:', *finding)
sys.exit(bool(blocking))
PY
