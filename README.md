# Zoom Capture

Zoom Capture archives M4A cloud recordings from selected hosts across Zoom accounts. The Flask dashboard manages credentials, hosts and scheduling, reports account and host outcomes, and browses the archive inventory. SQLite tracks discovery, retries and verified files. An unpublished or invalid transfer cannot replace an existing archive file.

## Install on a remote Docker host

For a fresh staging installation use Docker Compose. One non-root service runs the dashboard and scheduler. Configuration, keys, history, pending work, logs and recordings survive replacement in private host directories. Local archival works independently. The optional Dropbox destination verifies each uploaded file and keeps local copies by default.

Start with the [Docker quick start](docs/docker/QUICK-START.md), [installation guide](docs/docker/INSTALLATION.md), [Dropbox setup](docs/docker/DROPBOX-SETUP.md), [RackNerd encrypted backup and restore](docs/docker/RACKNERD-RECOVERY.md) and [current release gates](docs/docker/RELEASE-BLOCKERS.md).

## Install and start a native service

1. Create a private CPython 3.12 or 3.13 virtual environment and install `python -m pip install -r requirements-wheels.txt`. Install a maintained FFmpeg with MOV/M4A, AAC and streamhash support. Under the service identity, run `python service.py check-runtime` and review flagged components. [Native runtime requirements](docs/remediation-round-2/RUNTIME-REQUIREMENTS.md)
2. Prepare a private local state directory and a separate, dedicated archive directory. On POSIX, the service user must own the state directory with mode 0700. On Windows, restrict the inherited ACL to the service identity and designated administrators. Use the canonical archive path. SQLite and locks belong on local storage. For existing installations, take a witnessed backup and inspect a copy with `serve-paused`. [Migration](docs/remediation-round-2/MIGRATION-VALIDATION.md) · [Rollback](docs/remediation-round-2/ROLLBACK-VALIDATION.md)
3. Run `python service.py --state-dir <private-directory> setup-code` on the service computer. Run `python service.py --state-dir <private-directory> serve` using the same identity. The dashboard listens on loopback port 5000. Complete setup at [the local dashboard](http://127.0.0.1:5000) with the displayed code and a private passphrase.
4. Configure archive and log paths, scheduling time, IANA time zone and reconciliation windows in Settings. Add an account, choose its intended recording hosts, and test its connection. Activate the read scopes required for your coverage. [Zoom setup](ZOOM_SETUP.md)
5. New clocks start paused. Obtain staging authorization and qualify the target runtime before connecting an isolated test tenant. Confirm intended hosts, source sizes and independent file hashes. Review durable gaps, unverified candidates and missing files before enabling scheduling. [Current release gates](docs/remediation-round-2/RELEASE-BLOCKERS.md) · [Staging acceptance](docs/remediation-round-2/STAGING-CHECKLIST.md)

The default recent window is seven UTC dates. A rotating historical sweep revisits earlier dates within a configurable horizon, initially 365 days. A manual date run covers that UTC meeting date. Archive folders use the recording segment's UTC date. Filenames retain the topic and add an identity suffix. Ambiguous legacy files remain in place and appear as unidentified inventory entries.

## Operating the service

The supported entry point owns a local Waitress server and one coordinated scheduler. Service templates for [systemd](services/zoom-archival.service) and [launchd](services/zoom-archival.plist) assume a dedicated service user. For SSH-only administration, forward a local loopback port to the dashboard. The browser-based Dropbox return uses localhost port 5500. [Tunnel setup](docs/docker/DROPBOX-SETUP.md#connect-through-the-private-tunnel) Keep environment files, secret keys, SQLite sidecars, backups, logs and recordings outside version control. [Configuration and recovery](docs/remediation-round-2/MIGRATION-VALIDATION.md)

Stop scheduling pauses automatic dispatch. Current work can finish. Start scheduling resumes it. Attendance expiration and status maintenance continue while paused. The Dashboard shows unresolved discovery intervals and the Archive page lists unverified media. `python service.py --state-dir <private-directory> scan-archive` refreshes physical inventory. `recover-archive` attempts recovery using local files and receipts without contacting Zoom. Each archive root belongs to one installation. [Recording evidence](docs/remediation-round-2/RECORDING-INTEGRITY.md) · [Recovery and relocation](docs/remediation-round-2/RECOVERY-VALIDATION.md)

When upgrading an earlier round-two installation, stop all old writers and inspect a paired copy of the state and archive. The first startup withdraws earlier verified receipts. Run `recover-archive` on the copy. Intact recordings can regain verified status offline. A previously public damaged recording keeps its path and bytes and appears as unresolved. Compare current counts and hashes before resuming scheduling. [Migration procedure](docs/remediation-round-2/MIGRATION-VALIDATION.md)

## Development and validation

Use a disposable environment, install `requirements-dev-wheels.txt`, ensure FFmpeg is on PATH, and run `python -B -m unittest discover -s tests`. The permanent suite uses fabricated credentials, generated audio, temporary state and controlled Zoom responses. For keyboard and accessibility checks, install the test packages with `npm ci --ignore-scripts`, install Chromium with `npx playwright install chromium` and run `npm run test:browser`. The browser test uses the active Python environment or BROWSER_TEST_PYTHON. Historical characterizations intentionally demonstrate defects on their original commit. [Current test results](docs/remediation-round-2/TEST-RESULTS.md) · [Findings tracker](docs/remediation-round-2/FINDINGS-STATUS.md)
