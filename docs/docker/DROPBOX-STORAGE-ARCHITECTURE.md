# Dropbox archive architecture

Zoom Capture uses the direct Dropbox HTTP API. SQLite records exactly which local recording was transferred, which remote file was verified and which action is still pending. The Docker image uses the application’s hash-locked HTTP client and TLS dependencies. The host needs no Dropbox client.

| Method evaluated | Operational consequence |
| --- | --- |
| Direct Dropbox API | One application owns the queue, resumable session offsets, scoped account identity, stable file IDs, revisions and content verification. The owner dashboard can surface each decision. |
| Rclone Dropbox backend | Supports headless authorization, hashing and chunked transfer. A separate process and credential configuration would require coordination with the recording ledger for verification, restarts and retention. [Rclone Dropbox backend](https://rclone.org/dropbox/) |
| External folder synchronization | Useful as a separately managed copy of a completed archive. A synchronizer may mirror deletions or create conflict files, and local publication alone supplies no app-visible remote receipt. |

## What persists

The local state mount contains the SQLite queue and verification receipts, configuration, owner authentication, signing key and credential encryption key. The refresh token and pending PKCE verifier are encrypted using the installation’s Fernet key. Short-lived access tokens stay in process memory. The archive mount holds downloaded bytes, private recovery files and the published local recordings. Logs have their own local mount. Include all three in a protected backup. Keep active state and staging on supported local filesystems. [Storage requirements](STORAGE-REQUIREMENTS.md) · [Backup and restore](BACKUP-AND-RESTORE.md)

Discovery records account, host, meeting occurrence and file identity. After local publication and verification, a ledger sweep creates a durable upload row. This also covers process loss between local publication and first queue insertion. Each row binds the local archive, Dropbox account, app key and destination. Paths preserve the existing `YYYYMMDD/account` folders and readable filename with a full scoped identity suffix. Normalization and byte-length limits keep leaf names portable. Dropbox add mode uses strict conflict handling. An occupied destination requires matching identity, size and content evidence before it can be adopted.

Files through 8 MiB use a single upload. Larger files use sequential sessions with 8 MiB chunks and saved offsets. Dropbox limits each upload request to 150 MiB, sessions to seven days, and each session file to 2,199,019,061,248 bytes. When a session expires the local copy supports a fresh session. The worker serializes writes, uses bounded retries, and observes Dropbox’s HTTP 429 retry delay. Dropbox publishes no fixed request quota. [Upload sessions](https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/files/upload-session-start) · [Dropbox performance guidance](https://docs.dropboxapi.com/dropbox-api/docs/performance)

Remote verification compares the metadata byte count and Dropbox content hash. This hash applies SHA-256 to each 4 MiB block, concatenates the binary block digests and hashes that sequence. The ordinary whole-file SHA-256 remains the local preservation receipt. A successful remote receipt records the stable file ID, revision, size, content hash, verification time and observed path. [Dropbox content hash](https://docs.dropboxapi.com/dropbox-api/docs/technical-reference/content-hash) · [Dropbox file identifiers](https://docs.dropboxapi.com/dropbox-api/docs/file-access)

Full Dropbox uses the authorizing member’s default namespace. An administrator with team-space requirements must first verify that the intended folder is addressable and passes both connection and write checks. A new folder with a reused name can have a different file ID. Resolve an identity discrepancy before resuming pending uploads.
