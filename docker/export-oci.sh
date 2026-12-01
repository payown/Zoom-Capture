#!/usr/bin/env bash
# Export one immutable Git revision for this native Linux architecture.
set -euo pipefail
umask 022

if [[ $# != 1 ]]; then
  echo 'Usage: bash docker/export-oci.sh NEW_OUTPUT_DIRECTORY' >&2
  exit 2
fi
case "$(uname -sm)" in
  "Linux x86_64") arch=amd64 ;;
  "Linux aarch64") arch=arm64 ;;
  *) echo 'Use a native AMD64 or ARM64 Linux builder.' >&2; exit 2 ;;
esac

mkdir -- "$1"
out=$(realpath -- "$1")
work=$(mktemp -d)
builder=
cleanup() {
  if [[ -n $builder ]]; then docker buildx rm "$builder" >&2 || true; fi
  rm -rf -- "$work"
}
trap cleanup EXIT

cd "$(git rev-parse --show-toplevel)"
revision=$(git rev-parse --verify HEAD)
epoch=1796079600
engine='moby/buildkit:v0.35.1@sha256:baf6138eb8c37644800c7c913fba051e840ebb9ba13eaf92d92ef9a1712d0b4c'
mkdir "$work/context"
git -c tar.umask=0022 archive "$revision" | tar --same-permissions -xf - -C "$work/context"
builder=$(docker buildx create --driver docker-container --driver-opt "image=$engine")
docker buildx build --builder "$builder" --platform "linux/$arch" --pull --no-cache \
  --provenance=false --sbom=false --tag "zoom-capture:$revision" \
  --build-arg "VCS_REF=$revision" --build-arg "SOURCE_DATE_EPOCH=$epoch" \
  --output "type=oci,dest=$work/layout,tar=false,rewrite-timestamp=true,oci-mediatypes=true,compression=gzip,compression-level=6" \
  "$work/context"

cd "$work/layout"
manifest=$(jq -er 'select(.schemaVersion == 2 and (.manifests | length) == 1) | .manifests[0]
  | select(.mediaType == "application/vnd.oci.image.manifest.v1+json") | .digest
  | select(test("^sha256:[0-9a-f]{64}$"))' index.json)
image="blobs/sha256/${manifest#sha256:}"
config=$(jq -er 'select(.schemaVersion == 2) | .config
  | select(.mediaType == "application/vnd.oci.image.config.v1+json") | .digest
  | select(test("^sha256:[0-9a-f]{64}$"))' "$image")
config_path="blobs/sha256/${config#sha256:}"
jq -e --arg arch "$arch" '.os == "linux" and .architecture == $arch' "$config_path" > /dev/null
# Verify every content-addressed file before recording distribution evidence.
for blob in blobs/sha256/*; do
  printf '%s  %s\n' "${blob##*/}" "$blob"
done | sha256sum --quiet -c -

# Normalize only the outer transport envelope. The image blobs are already finalized.
archive="$out/zoom-capture.oci.tar"
LC_ALL=C tar --format=ustar --sort=name --mtime="@$epoch" --owner=0 --group=0 --numeric-owner \
  --mode='u=rwX,go=rX' -cf "$archive" blobs index.json oci-layout
jq -n --arg revision "$revision" --arg architecture "$arch" --arg builder "$engine" \
  --arg manifest "$manifest" --arg config "$config" --arg index "sha256:$(sha256sum index.json | cut -d' ' -f1)" \
  --arg archive "sha256:$(sha256sum "$archive" | cut -d' ' -f1)" \
  --slurpfile image "$image" --slurpfile config_json "$config_path" \
  '{revision:$revision,architecture:$architecture,builder:$builder,archive:$archive,index:$index,
    manifest:$manifest,config:$config,layers:[$image[0].layers[].digest],diff_ids:$config_json[0].rootfs.diff_ids}' \
  > "$out/oci.json"
cat "$out/oci.json"
