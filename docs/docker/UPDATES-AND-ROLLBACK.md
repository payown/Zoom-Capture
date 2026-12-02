# Update or roll back an installation

## RackNerd offline update from 0491d0c

Run in Bash over the existing administrator SSH connection. These commands assume the standard Compose installation, an existing private `deployment.env`, and an independently mounted encrypted backup filesystem. Enter its actual mountpoint and the full SHA from the successful TLS qualification handoff when prompted. Keep this shell open through verification. The old service can continue serving the private dashboard while the replacement image builds.

```bash
set -euo pipefail
umask 077
cd /opt/zoom-capture
OLD=0491d0c2770f05a634f7cd118529e982c0d6b520
read -rp 'Qualified 40-character commit: ' NEW
[[ "$NEW" =~ ^[0-9a-f]{40}$ && "$NEW" != "$OLD" ]]
read -rp 'Existing encrypted backup mountpoint: ' BACKUP_MOUNT
mountpoint -q "$BACKUP_MOUNT"
test -f deployment.env
test "$(git rev-parse HEAD)" = "$OLD"
git diff --quiet && git diff --cached --quiet || exit 1
zc() { docker compose --env-file deployment.env "$@"; }
CID=$(zc ps -q zoom-capture)
test "$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$CID")" = "$OLD"
test "$(docker inspect --format '{{json .Config.Cmd}}' "$CID")" = '["serve-paused"]'
mounts() { docker inspect --format '{{range .Mounts}}{{if eq .Type "bind"}}{{println .Source .Destination}}{{end}}{{end}}' "$1" | sed '/^$/d' | sort; }
expected=$(printf '%s\n' '/srv/zoom-capture/archive /data/archive' '/srv/zoom-capture/logs /data/logs' '/srv/zoom-capture/state /data/state')
test "$(mounts "$CID")" = "$expected"
df -h /srv/zoom-capture "$BACKUP_MOUNT" /var/lib/docker
docker image tag "$(docker inspect --format '{{.Image}}' "$CID")" "zoom-capture:rollback-$OLD"
saved=$(mktemp -d "$HOME/zoom-capture-update-XXXXXXXX")
cp -p deployment.env "$saved/deployment.env"
printf 'Previous deployment file: %s\n' "$saved/deployment.env"
git fetch origin codex/production-remediation
git merge-base --is-ancestor "$OLD" "$NEW"
git merge-base --is-ancestor "$NEW" origin/codex/production-remediation
git checkout --detach "$NEW"
test "$(git rev-parse HEAD)" = "$NEW"
tag="zoom-capture:sha-$NEW"
next=$(mktemp ./.deployment-next-XXXXXXXX)
awk '!/^[[:space:]]*(export[[:space:]]+)?ZOOM_CAPTURE_(IMAGE|REVISION|COMMAND)[[:space:]]*=/' deployment.env > "$next"
printf 'ZOOM_CAPTURE_IMAGE=%s\nZOOM_CAPTURE_REVISION=%s\nZOOM_CAPTURE_COMMAND=serve-paused\n' "$tag" "$NEW" >> "$next"
newzc() { docker compose --env-file "$next" "$@"; }
newzc config --format json | python3 -c '
import json, sys
s = json.load(sys.stdin)["services"]["zoom-capture"]
assert s["image"] == sys.argv[1] and s["command"] == ["serve-paused"]
assert s["build"]["args"]["VCS_REF"] == sys.argv[2]
assert {m["target"]:m["source"] for m in s["volumes"]} == {"/data/"+n:"/srv/zoom-capture/"+n for n in ("state","logs","archive")}
' "$tag" "$NEW"
newzc build --pull zoom-capture
docker run --rm --network none "$tag" check-runtime
```

Confirm sufficient capacity for a full snapshot. Take and verify the backup while all writers are stopped. The snapshot contains the administrator, SQLite state, all installation keys, configuration, logs and archive. Escrow the deployment file and the printed backup name and digest privately and independently.

```bash
BK="$BACKUP_MOUNT/zoom-capture"
sudo install -d -m 0700 -o 10001 -g 10001 "$BK"
SNAP=pre-tls-$(date -u +%Y%m%dT%H%M%SZ)
zc stop zoom-capture
DIGEST=$(zc run --rm --no-deps -v "$BK:/backup" --entrypoint python zoom-capture docker_snapshot.py create "/backup/$SNAP")
[[ "$DIGEST" =~ ^[0-9a-f]{64}$ ]]
zc run --rm --no-deps -v "$BK:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py verify "/backup/$SNAP" --digest "$DIGEST"
printf 'Verified backup %s  SHA-256 %s\n' "$SNAP" "$DIGEST"
mv -- "$next" deployment.env
zc up -d --no-build --wait zoom-capture
NEW_CID=$(zc ps -q zoom-capture)
test "$(docker inspect --format '{{.Image}}' "$NEW_CID")" = "$(docker image inspect --format '{{.Id}}' "$tag")"
test "$(mounts "$NEW_CID")" = "$expected"
zc exec -T zoom-capture python service.py check-runtime
zc exec -T zoom-capture python service.py check-config
zc port zoom-capture 5000
```

Expect the configured loopback port, PyCA OpenSSL 4.1.1, CPython OpenSSL 3.5.9, `staging_tls_disposition: ["python_tls"]` and an empty runtime blocker list. Use the existing SSH tunnel and administrator password, confirm the offline inspection banner and compare the dashboard inventory. Leave the deployment command at `serve-paused`. If backup verification fails before cutover, the original stopped container can resume with `zc start zoom-capture`. For a failure after cutover, stop the candidate, preserve its state and use the saved deployment file, rollback image and verified pre-update snapshot on fresh storage. [Restore commands](BACKUP-AND-RESTORE.md#restore-into-a-fresh-installation-or-perform-a-drill)

## Before changing the image

1. Check the candidate's tests, image scan, architecture and runtime report. Record the current source revision, image ID and deployment file privately. With `zc() { docker compose --env-file deployment.env "$@"; }` defined in the installation directory, run `zc images` and `docker inspect "$(zc ps -q zoom-capture)" --format '{{.Image}}'`. Save the old image under a unique local tag if the installation previously used a shared tag.
2. Pause scheduling, wait for active jobs, and take a [verified full backup](BACKUP-AND-RESTORE.md). Keep a private copy of the old deployment file, its Git revision and a usable old image. Check local and remote receipts and record any pending work.
3. Obtain the reviewed source with `git fetch origin codex/production-remediation` and `git checkout --detach NEW_COMMIT`, replacing `NEW_COMMIT` with its full SHA. Change the deployment file to `ZOOM_CAPTURE_COMMAND=serve-paused`, the new full `ZOOM_CAPTURE_REVISION`, and a new `ZOOM_CAPTURE_IMAGE=zoom-capture:sha-NEW_COMMIT` tag. Rebuild with `zc build --pull zoom-capture`. A registry distribution should instead be selected and pulled by its verified manifest digest.
4. Run `zc up -d --no-build --wait`, `zc exec -T zoom-capture python service.py check-runtime`, `zc exec -T zoom-capture python service.py check-config` and `zc exec -T zoom-capture python service.py migration-report`. Verify sampled file hashes and compare the archive, account and queue inventory to the pre-upgrade record. The regression suite also exercises older configuration and ledger schemas. See the [original migration validation](../remediation-round-2/MIGRATION-VALIDATION.md).
5. After successful review change the deployment command to `serve`, recreate using `zc up -d --no-build --wait`, and explicitly start scheduling from Dashboard. Watch the next complete job and Dropbox verification.

## Roll back

Stop new work immediately. Preserve the upgraded state, newer receipts and newer recordings under their original storage root. Restore the **pre-upgrade** snapshot to fresh directories using the version that created it. Select the matching previous Compose file, image and deployment configuration. Start paused, compare the escrowed inventory and sample bytes, and account for all data created after the snapshot. Use stable Dropbox IDs to reconcile possible post-backup uploads. Forward accumulated work only after operator review. Native legacy installations have [separate rollback instructions](../remediation-round-2/ROLLBACK-VALIDATION.md).

## Which upgrade path CI exercises

The native jobs rebuild deployed revision `0491d0c2770f05a634f7cd118529e982c0d6b520` with its original Dockerfile and hash-locked wheels. One rehearsal begins there with PyCA 50.0.2 / OpenSSL 4.0.3. A second retains the schema migration from `4693cf4182b7492ad8220027fe5ee66d330237c8`, using its original application and matching dependency lock on the deployed native base. That older application uses the deployed image admission adapter for the source-built FFmpeg. Each upgrade opens the same synthetic storage using the candidate's actual wheel, signs in with the existing password, compares all installation keys and encrypted grants, validates recorded media and queue receipts, then restores the previous snapshot into fresh directories. [Two-image qualification](../../tests/container/upgrade.py)

## Preserve the exact image for rollback or transfer

Before stopping the running service, use the `zc` function from step 1 and set `IMAGE_EXPORT_ROOT` to an existing private backup directory outside the checkout. Record the printed tar checksum, image ID and tag separately from the export. Transfer the tar through an approved channel to a host of the same CPU architecture. Application state and recordings require their own verified backup.

```sh
(
  set -eu
  umask 077
  export_dir=$(mktemp -d "$IMAGE_EXPORT_ROOT/zoom-image-XXXXXXXX")
  image_id=$(docker inspect --format '{{.Image}}' "$(zc ps -q zoom-capture)")
  image_tag="zoom-capture:verified-${image_id#sha256:}"
  docker image tag "$image_id" "$image_tag"
  docker image save --output "$export_dir/zoom-capture.tar" "$image_tag"
  sha256sum "$export_dir/zoom-capture.tar"
  printf 'Image ID %s\nImage tag %s\n' "$image_id" "$image_tag"
)
```

On the destination, set `EXPECTED_TAR_SHA256` and `EXPECTED_IMAGE_ID` from that separate record, then run the following in the directory containing the transferred tar. A mismatch stops verification. Configure `ZOOM_CAPTURE_IMAGE` in the deployment environment file with the printed verified tag and use `zc up -d --no-build --wait` after the matching state restore has passed.

```sh
(
  set -eu
  printf '%s  zoom-capture.tar\n' "$EXPECTED_TAR_SHA256" | sha256sum -c -
  docker image load --input zoom-capture.tar
  image_tag="zoom-capture:verified-${EXPECTED_IMAGE_ID#sha256:}"
  test "$(docker image inspect --format '{{.Id}}' "$image_tag")" = "$EXPECTED_IMAGE_ID"
  printf 'Verified %s\n' "$image_tag"
)
```

For an authorized registry image, preserve its full `REGISTRY/IMAGE@sha256:MANIFEST_DIGEST` reference and use that reference for an explicit `docker pull`. The locally built image ID and the registry manifest digest are recorded separately. [Docker image save](https://docs.docker.com/reference/cli/docker/image/save/) · [Docker image load](https://docs.docker.com/reference/cli/docker/image/load/) · [Pull by digest](https://docs.docker.com/reference/cli/docker/image/pull/#pull-an-image-from-a-registry-by-digest-immutable-identifier)

## Publishing a candidate

Branch pushes run qualification. Candidate publication requires a separate manual dispatch on `codex/production-remediation`, a version such as `1.0.0-rc.1`, and the confirmation `publish-nonproduction-candidate`. Before enabling it, configure required reviewers on the `ghcr-candidate` environment, restrict package writes to trusted publishers, enable GitHub artifact attestations, and make the workflow dispatchable through the default branch's normal review process. [Candidate workflow](../../.github/workflows/publish-candidate.yml) · [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

Both ordinary regression and native container qualification must have succeeded on a push of the exact requested revision. The workflow checks the archived evidence from that run, rebuilds on separate AMD64 and ARM64 hosts, and compares the complete OCI transport archive and its manifest, configuration and layer digests against both measured builds of each architecture. Expired evidence requires a new successful qualification of that revision. The protected job verifies the archive bytes again and assembles an index pointing to the two approved manifests.

The package name ends in `-candidate`. The job uploads by digest, reads back each registry manifest, attaches signed provenance to the index and the corresponding qualified CycloneDX SBOM to each platform manifest, then sets the candidate version and `sha-<full Git commit>` tags. An existing tag with a different digest stops publication. If publication is interrupted after assigning one tag, an authorized rerun with the same revision and version verifies the matching tag and finishes assigning the missing one. Use the index digest printed in the successful workflow summary for deployment and preserve it with the backup. Verify provenance with `gh attestation verify oci://REGISTRY/PACKAGE@sha256:DIGEST --repo payown/Zoom-Capture`, replacing the registry, package and digest with the candidate reference. [GitHub artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)
