#!/usr/bin/env bash
# Build the release payload, then qualify the exact config and layers imported from it.
set -euo pipefail

out="$RUNNER_TEMP/oci-$1"
tag=$2
bash docker/export-oci.sh "$out"
mkdir -p evidence
cp "$out/oci.json" "evidence/oci-$1.json"
skopeo copy "oci-archive:$out/zoom-capture.oci.tar" "docker-daemon:$tag"
docker image inspect "$tag" | jq -e --slurpfile oci "$out/oci.json" \
  '.[0].Id == $oci[0].config and .[0].RootFS.Layers == $oci[0].diff_ids'
