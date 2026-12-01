# Update or roll back an installation

## Before changing the image

1. Check the candidate's tests, image scan, architecture and runtime report. Record the current source revision, image ID and deployment file privately. With `zc() { docker compose --env-file deployment.env "$@"; }` defined in the installation directory, run `zc images` and `docker inspect "$(zc ps -q zoom-capture)" --format '{{.Image}}'`. Save the old image under a unique local tag if the installation previously used a shared tag.
2. Pause scheduling, wait for active jobs, and take a [verified full backup](BACKUP-AND-RESTORE.md). Keep a private copy of the old deployment file, its Git revision and a usable old image. Check local and remote receipts and record any pending work.
3. Obtain the reviewed source with `git fetch origin codex/production-remediation` and `git checkout --detach NEW_COMMIT`, replacing `NEW_COMMIT` with its full SHA. Change the deployment file to `ZOOM_CAPTURE_COMMAND=serve-paused`, the new full `ZOOM_CAPTURE_REVISION`, and a new `ZOOM_CAPTURE_IMAGE=zoom-capture:sha-NEW_COMMIT` tag. Rebuild with `zc build --pull zoom-capture`. A registry distribution should instead be selected and pulled by its verified manifest digest.
4. Run `zc up -d --no-build --wait`, `zc exec -T zoom-capture python service.py check-runtime`, `zc exec -T zoom-capture python service.py check-config` and `zc exec -T zoom-capture python service.py migration-report`. Verify sampled file hashes and compare the archive, account and queue inventory to the pre-upgrade record. The regression suite also exercises older configuration and ledger schemas. See the [original migration validation](../remediation-round-2/MIGRATION-VALIDATION.md).
5. After successful review change the deployment command to `serve`, recreate using `zc up -d --no-build --wait`, and explicitly start scheduling from Dashboard. Watch the next complete job and Dropbox verification.

## Roll back

Stop new work immediately. Preserve the upgraded state, newer receipts and newer recordings under their original storage root. Restore the **pre-upgrade** snapshot to fresh directories using the version that created it. Select the matching previous Compose file, image and deployment configuration. Start paused, compare the escrowed inventory and sample bytes, and account for all data created after the snapshot. Use stable Dropbox IDs to reconcile possible post-backup uploads. Forward accumulated work only after operator review. Native legacy installations have [separate rollback instructions](../remediation-round-2/ROLLBACK-VALIDATION.md).

## Which upgrade path CI exercises

The qualification workflow rehearses both directions against two local image tags. Its previous application comes from Git commit `4693cf4182b7492ad8220027fe5ee66d330237c8` and uses the candidate's exact native runtime and locked dependencies. It enrolls an owner, archives synthetic provider media, captures a pre-upgrade backup, starts the candidate paused and restores the previous snapshot under the previous application on fresh storage. It checks complete job history, media and queue receipts, encrypted Zoom and Dropbox credentials, keys, schema transition and preservation of a recording added after upgrade. This covers the application transition on that runtime. Rehearse changes of operating system, CPU architecture, storage or native runtime separately. [Two-image qualification](../../tests/container/upgrade.py) · [Container results](CONTAINER-TEST-RESULTS.md)

The two rehearsal images use the candidate's native admission check. The older application's original check expects Debian FFmpeg package names. The rehearsal checkpoints its stopped database before invoking its historical backup command. Application modules, schema and backup format in the previous image come from the recorded commit.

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

Normal branch pushes only build, test and scan. The separate manual workflow prepares versioned release-candidate and full commit tags under the GHCR package ending in `-candidate`. It requires successful qualification for both architectures, a candidate version, explicit confirmation and the remediation branch. Before enabling publication, the repository owner should configure required reviewers on the `ghcr-candidate` environment and make the workflow available to manual dispatch through the default branch's normal review process. Keep image digests with the deployment record. The workflow attaches a software bill of materials and build provenance. [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [Docker build attestations](https://docs.docker.com/build/metadata/attestations/)
