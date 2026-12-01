# First installation using Docker Compose

Use a dedicated remote Linux staging host, a supported rootful Docker Engine (28 or later), the maintained Compose plugin and a local filesystem with room for the archive and an independent backup. Sign in by SSH with an account authorized to use Docker and sudo. Start with empty storage. [Debian installation commands](VPS-DEPLOYMENT.md#install-docker-on-a-fresh-debian-13-host) · [Container test results](CONTAINER-TEST-RESULTS.md) · [Release blockers](RELEASE-BLOCKERS.md)

1. Obtain the reviewed source. In a fresh SSH shell on the host, paste the full 40-character commit from the successful qualification handoff at the prompt.

   ```sh
   set -eu
   printf 'Qualified Git commit: '
   read -r REVIEWED_COMMIT
   test "${#REVIEWED_COMMIT}" -eq 40
   sudo install -d -m 0755 -o "$(id -u)" -g "$(id -g)" /opt/zoom-capture
   git clone --branch codex/production-remediation https://github.com/payown/Zoom-Capture.git /opt/zoom-capture
   cd /opt/zoom-capture
   git checkout --detach "$REVIEWED_COMMIT"
   test "$(git rev-parse HEAD)" = "$REVIEWED_COMMIT"
   sudo sh docker/prepare-storage.sh
   ```

2. Build and start the installation. Keep the version and offline mode in a private, deployment-only environment file. The three data mounts are under `/srv/zoom-capture`. The dashboard port is bound to host loopback. New schedules start paused.

   ```sh
   umask 077
   printf 'ZOOM_CAPTURE_REVISION=%s\nZOOM_CAPTURE_IMAGE=zoom-capture:sha-%s\nZOOM_CAPTURE_COMMAND=serve-paused\n' "$(git rev-parse HEAD)" "$(git rev-parse HEAD)" > deployment.env
   docker compose --env-file deployment.env up -d --build --wait
   docker compose --env-file deployment.env exec -T zoom-capture python service.py check-runtime
   docker compose --env-file deployment.env exec zoom-capture python service.py setup-code
   ```

3. Keep the displayed enrollment code private and use it within 15 minutes. On **your own computer**, replace `ADMIN@HOST` with the SSH login and hostname, then run:

   ```sh
   ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:5500:127.0.0.1:5000 ADMIN@HOST
   ```

4. With that tunnel open, visit [the forwarded dashboard](http://127.0.0.1:5500/setup). Enter the code and a unique 12–1024 character passphrase, enroll and sign back in. Check Settings for `/data/archive`, `/data/logs`, the intended run time and time zone. Check Dashboard for the paused scheduler. Rehearse [backup and restore](BACKUP-AND-RESTORE.md).

5. When the administrator authorizes provider testing, change `ZOOM_CAPTURE_COMMAND=serve-paused` to `ZOOM_CAPTURE_COMMAND=serve` in `deployment.env`. Recreate with `docker compose --env-file deployment.env up -d --no-build --wait`. Open Accounts, choose Add Account and configure one authorized test account and its host IDs. Test the connection and use Manual Run for one known UTC date. Compare Archive, coverage and failures to the independent inventory. Configure an optional Dropbox destination under Dropbox archive, initially keeping all local copies. Enable scheduling only after the agreed checks pass. [Live Zoom checks](LIVE-ZOOM-ACCEPTANCE.md) · [Dropbox setup](DROPBOX-SETUP.md) · [Production checklist](PRODUCTION-CHECKLIST.md)
