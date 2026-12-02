# RackNerd backup, restore and rollback

The VPS has 100 GB of storage and no separate encrypted backup mount. Create a fresh LUKS2-encrypted file for each backup, copy the closed file off the VPS, and verify it on an independent recovery machine. Its contents include the owner login, both application keys, configuration, SQLite history, upload receipts, logs, recordings and a copy of the exact rollback image. Anyone who opens the volume can use the grants inside. Keep the recovery passphrase and the two SHA-256 witnesses in an independent password manager or offline escrow accessible after losing the VPS and Dropbox account. [Ubuntu LUKS format manual](https://manpages.ubuntu.com/manpages/resolute/man8/cryptsetup-luksFormat.8.html)

## Prepare encrypted space

Use an interactive Bash SSH session as `payown`. Pause scheduling, let active jobs finish, stop any external writers, and record the expected accounts, verified counts, queue counts and a few recording hashes privately. The current deployment is enrolled and already runs in offline inspection. Allow time to read every recording. These commands reserve the estimated space up front. If the disk lacks capacity, use an attached encrypted volume or move to a larger trusted host before cutover.

```bash
set -euo pipefail
umask 077
cd /opt/zoom-capture
zc() { sudo docker compose --env-file deployment.env "$@"; }
sudo apt-get update
sudo apt-get install --no-install-recommends cryptsetup e2fsprogs
CID=$(zc ps -q zoom-capture)
IMAGE=$(sudo docker inspect --format '{{.Image}}' "$CID")
REV=$(sudo docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$CID")
[[ "$REV" =~ ^[0-9a-f]{40}$ && "$REV" == "$(git rev-parse HEAD)" ]]
test "$(sudo docker inspect --format '{{json .Config.Cmd}}' "$CID")" = '["serve-paused"]'
test "$(zc port zoom-capture 5000)" = 127.0.0.1:5000
sources=$(sudo docker inspect --format '{{range .Mounts}}{{if eq .Type "bind"}}{{println .Source .Destination}}{{end}}{{end}}' "$CID" | sed '/^$/d' | sort)
test "$sources" = "$(printf '%s\n' '/srv/zoom-capture/archive /data/archive' '/srv/zoom-capture/logs /data/logs' '/srv/zoom-capture/state /data/state')"
BYTES=$(sudo du -sb /srv/zoom-capture | cut -f1)
IMAGE_BYTES=$(sudo docker image inspect --format '{{.Size}}' "$IMAGE")
SIZE=$(( (BYTES + IMAGE_BYTES) * 5 / 4 + 512 * 1024 * 1024 ))
FREE=$(df -B1 --output=avail "$HOME" | tail -1)
(( FREE > SIZE + 1024 * 1024 * 1024 ))
BUNDLE=$(mktemp --suffix=.luks "$HOME/zoom-capture-XXXXXXXX")
fallocate -l "$SIZE" "$BUNDLE"
MAP=zc-backup-${BUNDLE##*/}
MAP=${MAP%.luks}
MNT=$(sudo mktemp -d /run/zoom-capture-XXXXXXXX)
sudo cryptsetup luksFormat --type luks2 --verify-passphrase "$BUNDLE"
test ! -e "/dev/mapper/$MAP"
sudo cryptsetup open --type luks "$BUNDLE" "$MAP"
lock_backup() {
  if sudo mountpoint -q "$MNT"; then sudo umount "$MNT" || return 1; fi
  if sudo cryptsetup status "$MAP" >/dev/null; then sudo cryptsetup close "$MAP"; fi
}
printf 'Recovery mount %s  mapping %s\n' "$MNT" "$MAP"
trap 'lock_backup || echo "Check the printed mount and mapping immediately." >&2' EXIT
trap 'exit 1' HUP INT TERM
sudo mkfs.ext4 -q "/dev/mapper/$MAP"
sudo mount -o nodev,nosuid,noexec "/dev/mapper/$MAP" "$MNT"
sudo chmod 0700 "$MNT"
test "$(sudo findmnt -nro MAJ:MIN --mountpoint "$MNT")" = "$(lsblk -dnro MAJ:MIN "/dev/mapper/$MAP" | xargs)"
sudo install -d -m 0700 -o 10001 -g 10001 "$MNT/snapshot"
sudo install -m 0600 deployment.env "$MNT/deployment.env"
git archive "$REV" | sudo tee "$MNT/source.tar" >/dev/null
sudo docker image tag "$IMAGE" "zoom-capture:rollback-$REV"
sudo docker image save --output "$MNT/rollback.tar" "zoom-capture:rollback-$REV"
printf 'Image %s\nSource %s\n' "$IMAGE" "$REV"
```

The only format targets above are the newly created file and its new mapping. Confirm the filename at the cryptsetup prompt. If a command fails, check the mount and mapping before continuing. When no processes use the mount, `sudo umount "$MNT"` and `sudo cryptsetup close "$MAP"` lock the file. Retain an interrupted copy separately.

## Seal and transfer

Use the same shell. Stop the service before the snapshot. The snapshot command holds both service locks, checks the database, validates the keys, archive identity and verified receipts, and hashes the captured files. Preserve any error and investigate before using a new bundle. Skip the update on a failed backup.

```bash
zc stop zoom-capture
# Use the inspected, immutable old image and its exact persistent mounts.
snap() {
  sudo docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777 --volumes-from "$CID:rw" \
    --mount "type=bind,src=$MNT/snapshot,dst=/backup$1" --entrypoint python "$IMAGE" docker_snapshot.py "${@:2}"
}
SNAP=before-update
DIGEST=$(snap "" create "/backup/$SNAP")
[[ "$DIGEST" =~ ^[0-9a-f]{64}$ ]]
snap ",readonly" verify "/backup/$SNAP" --digest "$DIGEST"
lock_backup
trap - EXIT HUP INT TERM
sha256sum "$BUNDLE"
printf 'Snapshot %s  manifest %s\nImage %s  revision %s\n' "$SNAP" "$DIGEST" "$IMAGE" "$REV"
```

Keep the printed witnesses privately outside the bundle. From a separate trusted recovery machine with OpenSSH, copy **only the closed encrypted file**. In Bash enter the VPS hostname and the absolute encrypted filename printed by `sha256sum`. Sign in using the existing verified SSH host key and administrator key. An immutable or disconnected copy under an independently controlled account protects against loss of the VPS.

```bash
set -euo pipefail
umask 077
read -rp 'VPS hostname: ' VPS
read -rp 'Absolute .luks path printed on VPS: ' REMOTE_BUNDLE
read -rp 'Escrowed encrypted-file SHA-256: ' EXPECTED
[[ "$EXPECTED" =~ ^[0-9a-f]{64}$ && "$REMOTE_BUNDLE" =~ ^/home/payown/zoom-capture-[A-Za-z0-9]+\.luks$ ]]
read -rp 'Existing independent private backup directory: ' STORE
test -d "$STORE"
COPY=$(mktemp --suffix=.luks "$STORE/zoom-capture-XXXXXXXX")
scp -o StrictHostKeyChecking=yes "payown@$VPS:$REMOTE_BUNDLE" "$COPY"
printf '%s  %s\n' "$EXPECTED" "$COPY" | sha256sum -c -
printf 'Verified independent encrypted copy: %s\n' "$COPY"
```

Confirm the independent custodian can locate this copy and the separate recovery witnesses. For Windows PowerShell, use `scp` to a new file in that storage and compare `(Get-FileHash -Algorithm SHA256 -LiteralPath $Copy).Hash` with the independently recorded value.

An optional additional copy of the closed ciphertext can go to Dropbox through a separately authorized backup account. Use independent recovery credentials and escrow the encryption passphrase elsewhere. A Dropbox outage, lost MFA, account closure, or deletion must leave another recoverable replica. Keep names neutral and recognize that file size and timing remain visible. Use the application's recording upload queue only for recordings. Keep live SQLite, cleartext snapshots and keys outside synced folders.

## Restore or roll back

Rehearse with the off-server copy on a private Linux AMD64 recovery host. For a recovery drill, mount encrypted operational storage under `/srv` on the recovery machine first. Check its source with `findmnt -T /srv` and inspect its backing devices with `sudo lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS`. Confirm the intended encrypted mapping or independently verified encrypted volume, free space for the restored data and root-controlled parent directories. The deployed VPS keeps its existing operational storage architecture. Install Git, Docker/Compose and cryptsetup. Before a permanent rollback, capture the newer paused deployment using the backup steps above, including its deployment.env and any new recordings. If the candidate cannot start, preserve its operational root and save its deployment.env on encrypted storage before replacing that file. Stop the candidate with `cd /opt/zoom-capture && sudo docker compose --env-file deployment.env stop zoom-capture`. Keep its data root, new recordings and receipts for reconciliation. The same commands below select a **new** root on the chosen host. On a new host the encrypted bundle includes the tracked source for the old image. The commands below use it when the project directory is empty. The [quick start](QUICK-START.md) also supports a fresh Git checkout.

In a fresh Bash shell, use the independently held values for the backup. Select the exact old revision, image and configuration captured together. These commands restore the enrolled RackNerd instance. On a drill host use loopback and SSH forwarding just as on the VPS.

```bash
set -euo pipefail
umask 077
if ! test -d /opt/zoom-capture; then
  sudo install -d -m 0755 -o "$(id -u)" -g "$(id -g)" /opt/zoom-capture
fi
cd /opt/zoom-capture
read -rp 'Path to the encrypted recovery file on this host: ' BUNDLE
read -rp 'Escrowed encrypted-file SHA-256: ' EXPECTED
read -rp 'Escrowed snapshot manifest SHA-256: ' DIGEST
read -rp 'Escrowed Git revision: ' REV
read -rp 'Escrowed image ID including sha256 prefix: ' IMAGE
[[ "$EXPECTED" =~ ^[0-9a-f]{64}$ && "$DIGEST" =~ ^[0-9a-f]{64}$ ]]
[[ "$REV" =~ ^[0-9a-f]{40}$ && "$IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]]
test -f "$BUNDLE"
printf '%s  %s\n' "$EXPECTED" "$BUNDLE" | sha256sum -c -
MNT=$(sudo mktemp -d /run/zoom-capture-read-XXXXXXXX)
MAP=${MNT##*/}
test ! -e "/dev/mapper/$MAP"
sudo cryptsetup open --type luks --readonly "$BUNDLE" "$MAP"
lock_backup() {
  if sudo mountpoint -q "$MNT"; then sudo umount "$MNT" || return 1; fi
  if sudo cryptsetup status "$MAP" >/dev/null; then sudo cryptsetup close "$MAP"; fi
}
printf 'Recovery mount %s  mapping %s\n' "$MNT" "$MAP"
trap 'lock_backup || echo "Check the printed mount and mapping immediately." >&2' EXIT
trap 'exit 1' HUP INT TERM
sudo mount -o ro,noload,nodev,nosuid,noexec "/dev/mapper/$MAP" "$MNT"
if test -d .git; then
  git diff --quiet && git diff --cached --quiet || exit 1
  git checkout --detach "$REV"
else
  test -z "$(ls -A)"
  sudo cat "$MNT/source.tar" | tar -xf -
fi
sudo docker image load --input "$MNT/rollback.tar"
TAG="zoom-capture:rollback-$REV"
test "$(sudo docker image inspect --format '{{.Id}}' "$TAG")" = "$IMAGE"
RESTORED=$(sudo mktemp -d /srv/zoom-capture-restored-XXXXXXXX)
sudo sh docker/prepare-storage.sh "$RESTORED"
restore_env=$(mktemp ./.deployment-restore-XXXXXXXX)
sudo awk '!/^[[:space:]]*(export[[:space:]]+)?ZOOM_CAPTURE_(IMAGE|REVISION|DATA_ROOT|COMMAND)[[:space:]]*=/' "$MNT/deployment.env" > "$restore_env"
printf 'ZOOM_CAPTURE_IMAGE=%s\nZOOM_CAPTURE_REVISION=%s\nZOOM_CAPTURE_DATA_ROOT=%s\nZOOM_CAPTURE_COMMAND=serve-paused\n' "$TAG" "$REV" "$RESTORED" >> "$restore_env"
rc() { sudo docker compose --env-file "$restore_env" "$@"; }
rc config --format json | python3 -c '
import json, sys
s = json.load(sys.stdin)["services"]["zoom-capture"]
assert s["command"] == ["serve-paused"] and s["image"] == sys.argv[2]
assert {m["target"]: m["source"] for m in s["volumes"]} == {"/data/"+n:sys.argv[1]+"/"+n for n in ("state","logs","archive")}
assert all(p["host_ip"] == "127.0.0.1" for p in s["ports"])
' "$RESTORED" "$TAG"
rc run --rm --no-deps -T -v "$MNT/snapshot:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py verify /backup/before-update --digest "$DIGEST"
rc run --rm --no-deps -T -v "$MNT/snapshot:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py restore /backup/before-update --digest "$DIGEST"
lock_backup
trap - EXIT HUP INT TERM
rc run --rm --no-deps zoom-capture reset-owner-password
mv -- "$restore_env" deployment.env
zc() { sudo docker compose --env-file deployment.env "$@"; }
zc up -d --no-build --wait
zc exec -T zoom-capture python service.py check-config
zc exec -T zoom-capture python service.py migration-report
zc port zoom-capture 5000
```

The restored owner, history, grants and receipts come from the same snapshot. Resetting the owner password revokes restored browser sessions. Sign in through the tunnel, verify the offline banner, compare the inventory and sampled recording hashes, then stop the drill service. Reconcile activity after the snapshot against the preserved newer root before any live work. [Dropbox recovery](DROPBOX-RECOVERY.md)

After a successful independent drill, use the [offline update commands](UPDATES-AND-ROLLBACK.md#racknerd-offline-update-from-0491d0c) on the original VPS. For a backup-only maintenance window, restart its original stopped, paused service with `sudo docker compose --env-file deployment.env start zoom-capture`.
