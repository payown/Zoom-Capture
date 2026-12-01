# Troubleshoot from SSH or the dashboard

Run these commands from `/opt/zoom-capture` on the Docker host. Review logs privately. Collect the image revision, runtime blockers, health result, exit code, storage totals and counts when requesting help. Omit tokens, account IDs, meeting titles, signed URLs, destination paths and raw media from shared reports.

```sh
cd /opt/zoom-capture
docker compose --env-file deployment.env ps --all
docker compose --env-file deployment.env images
docker compose --env-file deployment.env logs --tail=50 zoom-capture
docker compose --env-file deployment.env exec -T zoom-capture python container_runtime.py health
docker compose --env-file deployment.env exec -T zoom-capture python service.py check-runtime
docker compose --env-file deployment.env exec -T zoom-capture python service.py check-config
docker compose --env-file deployment.env exec -T zoom-capture df -h /data/state /data/archive /data/logs
docker compose --env-file deployment.env exec -T zoom-capture df -i /data/state /data/archive /data/logs
```

`health` succeeds silently when the local HTTP route, SQLite worker table and mounted storage checks succeed. `check-runtime` reports the image revision, native software inventory, observed journal, advisory disposition and blockers. Docker health status and the restart policy are separate. `unless-stopped` handles process exit and daemon restart. An unhealthy running process needs investigation. [Docker restart policy](https://docs.docker.com/engine/containers/start-containers-automatically/) · [Runtime qualification](RUNTIME-QUALIFICATION.md)

| Symptom | What to do |
| --- | --- |
| Build or qualification fails | Record the architecture, image revision and exact public package or blocker name. Compare to the CI results for the same commit. Correct missing registry, Debian snapshot, SQLite source or wheel access if that is the reported failure. Use a newly qualified image for a runtime or advisory change. |
| Missing mount, permissions or read-only filesystem | Check `ZOOM_CAPTURE_DATA_ROOT` in `deployment.env`. Inspect the selected host paths with `sudo stat -c '%u:%g %a %n' /srv/zoom-capture/{state,archive,logs}` in Bash, substituting your actual root. Each directory must be service-owned, 10001:10001, mode 0700 on supported local storage. Verify the mount and its free space. Preserve existing data while correcting its actual ownership or attachment. [Storage requirements](STORAGE-REQUIREMENTS.md) |
| Already owned, archive identity changed, or incomplete restore | Review this project's `ps --all`, the backup operation, and any other deployment pointed at these paths. Stop the extra writer. Reattach the original physical archive or restore the full snapshot into fresh directories. Keep ownership markers and recovery files intact. |
| Dashboard unavailable or HTTPS required | Confirm local container health, the forwarded host port and the SSH tunnel. The SSH destination must be the host's published loopback port. Behind HTTPS, pass the original approved Host, overwrite the scheme and client IP headers, and trust exactly the actual upstream peer IP. An unexpected Host can give HTTP 400. [Remote access](REMOTE-ACCESS.md) |
| Unclaimed installation or failed sign-in | Retrieve the enrollment code privately from `docker compose --env-file deployment.env exec zoom-capture python service.py setup-code`. Enrolled owners use Sign in. For an expired credential form, use its sign-in link, return, review the draft and reenter cleared secrets. Recover a forgotten passphrase from the stopped host. [Owner recovery](SECURITY.md#recover-a-forgotten-dashboard-passphrase) |
| Dashboard accessible, no scheduled jobs | In Dashboard read Scheduling and the next run, then check enabled accounts, host coverage, IANA zone and daily time. `serve-paused` blocks provider operations. After approval switch to `serve`, recreate, then explicitly start scheduling. [Configuration](CONFIGURATION.md) |
| Zoom partial run or missing recording | Inspect the exact job and unresolved coverage pages. Confirm host scope, interval, source availability and retry deadline. Preserve private candidates. After stopping other work, use the documented archive recovery procedure. A playable file alone does not establish a complete recording. [Live Zoom acceptance](LIVE-ZOOM-ACCEPTANCE.md) |
| Dropbox backlog, quota or remote discrepancy | Read the failed item and free space, then check the configured folder and grant. Reconcile missing and moved files before retrying an uncertain commit. Preserve every local copy awaiting verification and each private retention candidate. [Dropbox recovery](DROPBOX-RECOVERY.md) |
| Database, decryption or signing-key error | Stop the installation. Restore state, matching keys, recordings and logs from a witnessed backup to fresh mounts. A newly generated key cannot decrypt an earlier credential. [Backup and restore](BACKUP-AND-RESTORE.md) |

After fixing the underlying condition, start the designated service with `docker compose --env-file deployment.env up -d --no-build --wait`, rerun local health and compare recording counts against the last independently verified inventory.
