# Deployment and dashboard settings

Keep deployment-specific values in a private `deployment.env` next to `compose.yaml` in `/opt/zoom-capture`. Pass it with `docker compose --env-file deployment.env` for each command. Each line is `NAME=value`. Use the authenticated dashboard for provider credentials. Previously exported variables in your SSH shell can take precedence over this file. Check the effective service definition privately before recreating a container.

```sh
cd /opt/zoom-capture
docker compose --env-file deployment.env config --quiet
docker compose --env-file deployment.env config --images
```

| Setting | Meaning and default |
|---|---|
| ZOOM_CAPTURE_IMAGE | Local image reference, default `zoom-capture:local`. Use a revision-specific tag, or a previously loaded and verified image reference with `--no-build`. The service uses `pull_policy: never`. |
| ZOOM_CAPTURE_REVISION | Full Git SHA recorded in the image label at build time. |
| ZOOM_CAPTURE_DATA_ROOT | Host parent for state, archive and logs. Defaults to /srv/zoom-capture. |
| ZOOM_CAPTURE_COMMAND | Compose defaults to `serve`. The quick start sets `serve-paused` to disable provider operations and pause the persistent clock. Returning to `serve` enables operator actions and honors the saved clock. Select Start scheduling when authorized. |
| ZOOM_CAPTURE_HOST_PORT | Loopback port on the remote host, default 5000. Update the SSH forwarding destination if changed. |
| ZOOM_CAPTURE_SUBNET and ZOOM_CAPTURE_GATEWAY | Dedicated bridge defaults to 172.30.248.0/28 and 172.30.248.1. Choose a free, nonoverlapping subnet with its matching gateway before starting. |
| ZOOM_CAPTURE_TRUSTED_HOSTS and ZOOM_CAPTURE_TRUSTED_PROXY | Comma-separated exact DNS hostnames (omit schemes, ports and wildcards) and one trusted proxy's literal peer IP. The defaults allow loopback hosts and trust no proxy. Compose separately derives `ZOOM_CAPTURE_TUNNEL_PEER` from its gateway. |

Settings in the authenticated dashboard persist in the state mount. Specify the daily run time in the selected IANA time zone. Recent reconciliation defaults to 7 days and the historical window to 365 days. A manual date is a UTC meeting date. Distinguish a paused scheduler, a failed account and a missed discovery interval on Dashboard. Attendance collection is optional and has a separate retention policy. Configure local copy retention on the Dropbox page. [Storage layout](STORAGE-REQUIREMENTS.md) · [Dropbox retention](DROPBOX-RETENTION.md)

Docker fixes the in-container archive and log paths at `/data/archive` and `/data/logs`. To relocate an existing deployment, prepare new host storage and use the witnessed restore procedure. Pointing the existing database at a different empty directory triggers storage-identity protection. Apply ordinary deployment environment changes with `docker compose --env-file deployment.env up -d --no-build --wait`. [Backup and restore](BACKUP-AND-RESTORE.md)
