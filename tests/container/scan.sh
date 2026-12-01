#!/bin/bash
# Run on the disposable CI runner. Scan before starting any test containers with credentials.
set -euo pipefail
case "$(uname -m)" in
  x86_64) arch=64bit; digest=bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf ;;
  aarch64) arch=ARM64; digest=ab9d51f86e6a5fb936f605faff6b593ac51bc378fff4d3e8b9d58358b9c367c3 ;;
  *) exit 1 ;;
esac
scanner=$(mktemp -d)
curl --fail --silent --show-error --location --retry 3 "https://github.com/aquasecurity/trivy/releases/download/v0.76.2/trivy_0.76.2_Linux-${arch}.tar.gz" -o "$scanner/release"
echo "$digest  $scanner/release" | sha256sum -c -
tar -xzf "$scanner/release" -C "$scanner" trivy
mkdir -p evidence
"$scanner/trivy" image --scanners vuln --format json --output evidence/vulnerabilities.json "$ZOOM_CAPTURE_IMAGE"
"$scanner/trivy" image --format cyclonedx --output evidence/sbom.json "$ZOOM_CAPTURE_IMAGE"
# Report counts and advisory IDs. Keep secret-scanner matches out of public logs and artifacts.
"$scanner/trivy" image --scanners secret --exit-code 1 --quiet --format json --output /dev/null "$ZOOM_CAPTURE_IMAGE"
python3 - <<'PY'
import collections, json, sys
items = [v for r in json.load(open('evidence/vulnerabilities.json'))['Results'] for v in r.get('Vulnerabilities', [])]
print('Findings by severity and fix availability:', dict(collections.Counter((v['Severity'],bool(v.get('FixedVersion'))) for v in items)))
blocking = sorted({(v['VulnerabilityID'],v['PkgName'],v['FixedVersion']) for v in items if v['Severity'] in ('HIGH','CRITICAL') and v.get('FixedVersion')})
for finding in blocking:
    print('Fix available:', *finding)
sys.exit(bool(blocking))
PY
