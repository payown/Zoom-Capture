# Persistent storage

Use three different directories on locally attached, persistent Linux ext4, XFS or Btrfs storage. Run the service as UID and GID 10001. The service checks the exact mountpoints via Linux mount information, owner, mode, filesystem type and write/fsync behavior. It also tests hard-link publication on the archive before accepting jobs. The default Compose deployment targets rootful Linux Docker. User-namespace remapping and rootless storage require host-specific ownership mapping and separate qualification.

| Host directory by default | In the container | Contents |
| --- | --- | --- |
| `/srv/zoom-capture/state` | `/data/state` | Configuration, owner password hash, encryption/signing keys, encrypted Zoom/Dropbox credentials, SQLite database and sidecars, schedule, work ownership, discovery gaps, retries, upload queue and verification receipts |
| `/srv/zoom-capture/archive` | `/data/archive` | Human-readable recording tree, private staging candidates, interrupted media, recovery bytes and installation identity marker |
| `/srv/zoom-capture/logs` | `/data/logs` | Service-owned archival job log files; Docker captures process startup/shutdown diagnostics separately |
| `/opt/zoom-capture` (suggested checkout) | The build places application code under `/app` | Dockerfile, Compose file, deployment settings, code and operational documentation on the host |

From the checkout, prepare the default layout with `sudo sh docker/prepare-storage.sh`. Re-running the script checks the existing directories. It creates new directories with mode 0700. Existing ownership or permission errors require the administrator to inspect the named directory. There is no recursive permission change. For a different location, supply its canonical absolute path to the script and set `ZOOM_CAPTURE_DATA_ROOT` to that path in the Compose environment. Keep the three in-container names fixed when restoring or moving the host layout.

Each bind source must exist. Compose refuses to create missing source directories. A privileged host administrator can read the recording tree directly. For example, `sudo du -sh /srv/zoom-capture/archive` reports its size. Restrict access to both the archive and logs. The state directory includes the keys needed to decrypt credentials. Protect full backups at least as carefully as the live state. [Docker bind mounts](https://docs.docker.com/engine/storage/bind-mounts/) · [Compose bind options](https://docs.docker.com/reference/compose-file/services/#volumes)

## Ownership and publication

The service locks a file in both the state and archive mounts for its lifetime. The archive records the installation ID; the database records the archive device and inode. A replaced archive, a partial restore or a second service using the same storage prevents normal startup. Keep hidden files and directories in backups. The cold restore procedure accounts for device and inode changes and verifies the restored recording contents. [Backup and restore](BACKUP-AND-RESTORE.md)

Staging and the final recording must live on the same local filesystem. Publication uses a no-overwrite hard link or an equivalent supported local operation and persists file and directory changes. A nested mount can split this boundary and is rejected. Unsupported layouts include network mounts such as NFS and SMB, Docker Desktop file sharing, FUSE mounts, Dropbox mounts, synchronized cloud folders, and ephemeral filesystems. A synchronized folder may report an ordinary local filesystem type, so the storage provider also needs to be verified during host preparation. Dropbox, when enabled, receives verified files through its API. [SQLite WAL filesystem limitations](https://sqlite.org/wal.html) · [Dropbox storage architecture](DROPBOX-STORAGE-ARCHITECTURE.md)

## Capacity and lifecycle

Size the archive for the largest concurrent downloads, retained files, recovery candidates and a Dropbox outage that spans the intended retry window. Measure free bytes and inodes on all three mounts with `docker compose --env-file deployment.env exec zoom-capture df -h /data/state /data/archive /data/logs` and the same command with `-i`. The Compose file leaves CPU and memory uncapped so long validations and transfers have access to host capacity. Maintain enough space for a full cold backup on independent storage.

Docker rotates the process logs at 10 MB and keeps three files. The job log directory persists across container recreation. Files under `/tmp` are temporary. A normal stop gives the service up to five minutes before Docker can force termination. Check active work before planned maintenance. `docker compose --env-file deployment.env down` removes the service and bridge while keeping the bind-mounted host directories. [Docker storage](https://docs.docker.com/engine/storage/) · [Docker restart policy](https://docs.docker.com/engine/containers/start-containers-automatically/)
