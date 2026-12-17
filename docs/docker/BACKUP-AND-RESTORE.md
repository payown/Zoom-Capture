# Back up and restore a Compose installation

A complete snapshot covers state, archive and logs together, including hidden keys, the owner password verifier, encrypted provider grants, the SQLite ledger and upload queue, private staging files, local recordings and receipts. It reads every recording. Plan downtime, free space and an encrypted backup filesystem that preserves regular files, directories and hard links. Budget for a second full copy during the restore drill. Protect the digest separately. A software copy cannot recover a Dropbox-only recording from a provider that has lost it. Maintain an independent media backup before selecting automatic local cleanup.

On the existing RackNerd VPS, start with the [encrypted file backup, off-server transfer and restore drill](RACKNERD-RECOVERY.md). It works without a pre-existing backup mount. The commands below apply to an installation that already has an independently mounted encrypted filesystem.

## Create and verify a stopped backup

1. On Dashboard pause scheduling, inspect active manual jobs and wait for them to finish. Stop all writers, including command-line recovery and external processes writing recordings. Run the following on the Docker host. Replace `/mnt/private-backup` with an **already mounted**, independent encrypted filesystem. Verify its encryption and mount identity before writing. The service user must own the backup directory.

   ```sh
   cd /opt/zoom-capture
   zc() { sudo docker compose --env-file deployment.env "$@"; }
   zc stop
   mountpoint -q /mnt/private-backup || exit 1
   sudo install -d -m 0700 -o 10001 -g 10001 /mnt/private-backup/zoom-capture
   BK=/mnt/private-backup/zoom-capture
   SNAP=backup-$(date -u +%Y%m%dT%H%M%SZ)
   DIGEST=$(zc run --rm --no-deps -v "$BK:/backup" --entrypoint python zoom-capture docker_snapshot.py create "/backup/$SNAP") || exit 1
   zc run --rm --no-deps -v "$BK:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py verify "/backup/$SNAP" --digest "$DIGEST"
   printf 'Backup %s manifest SHA-256 %s\n' "$SNAP" "$DIGEST"
   ```

2. Escrow the printed name and digest, the private deployment environment file, exact Git SHA and image identity separately. The manifest inside the backup contains private paths. Apply the site's retention and key escrow policies to every replica. A matching digest attests to the captured files. A fresh access test against a live account requires separate authorization.
3. While holding both service ownership locks, the tool asks SQLite to finish rollback-journal recovery or checkpoint its WAL, then closes the connection. This preserves committed transactions, including work whose pages had not yet reached the main database. No journal is removed by the script. A busy database or remaining sidecar prevents sealing. Stop other readers and writers, preserve the full set and investigate before retrying under a new backup name. A missing key, mismatched installation, changed verified bytes or insufficient space also prevents a usable snapshot. [SQLite checkpoint behavior](https://sqlite.org/pragma.html#pragma_wal_checkpoint) · [SQLite backup documentation](https://sqlite.org/backup.html)
4. Resume the previous service with `zc up -d --no-build --wait` when appropriate. Use Dashboard to confirm its scheduling state.

## Restore into a fresh installation or perform a drill

1. Obtain the exact previously tested image and Compose configuration, the encrypted backup and the independently held digest. On the fresh host prepare three empty storage directories using the installation script. For a drill on the same host choose a fresh root with a root-controlled parent. Keep the original service stopped during the drill or use an isolated second host. The commands below assume the same reviewed project directory.
2. Set the shell variables `BK`, `SNAP` and `DIGEST` to the backup parent, leaf name and escrowed digest. Use the standard internal `/data` paths. Shell environment values override those in `deployment.env`.

   ```sh
   cd /opt/zoom-capture
   # Pass overrides after sudo so they reach Compose.
   zc() { sudo env ZOOM_CAPTURE_DATA_ROOT="$ZOOM_CAPTURE_DATA_ROOT" ZOOM_CAPTURE_COMMAND=serve-paused docker compose --env-file deployment.env "$@"; }
   export ZOOM_CAPTURE_DATA_ROOT=/srv/zoom-capture-restored
   export ZOOM_CAPTURE_COMMAND=serve-paused
   sudo sh docker/prepare-storage.sh "$ZOOM_CAPTURE_DATA_ROOT"
   zc run --rm --no-deps -v "$BK:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py verify "/backup/$SNAP" --digest "$DIGEST"
   zc run --rm --no-deps -v "$BK:/backup:ro" --entrypoint python zoom-capture docker_snapshot.py restore "/backup/$SNAP" --digest "$DIGEST"
   # On an enrolled installation, revoke all sessions captured by the snapshot before startup.
   zc run --rm --no-deps zoom-capture reset-owner-password
   zc up -d --no-build --wait
   zc exec -T zoom-capture python service.py check-config
   zc exec -T zoom-capture python service.py migration-report
   zc exec -T zoom-capture python service.py recover-archive
   ```

3. Restore checks the complete copy, preserves hard-link relationships, translates witnessed archive identities to the fresh disk and places historical unconfirmed Dropbox uploads on hold. An incomplete restore leaves a startup blocker in the destination. Repeat into new empty storage after investigating. Leave the original backup sealed.
4. For an enrolled installation, sign in with the new recovery passphrase. For an unclaimed installation, omit the reset command and enroll through the private tunnel. Compare settings, accounts, job history, local verified counts, individual sample hashes, private candidates, Dropbox receipts and queued work to your retained inventory. Previously moved remote recordings require review by stable file ID. Follow [Dropbox recovery](DROPBOX-RECOVERY.md) before releasing any uncertain upload.
5. For an actual cutover, record the new root and paused mode in the intended deployment environment file before closing the shell. A drill copy may contain fully usable credentials. Keep it offline, stop it when finished and handle it under the backup retention policy. Approve resuming live work separately.
