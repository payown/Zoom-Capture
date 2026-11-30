# Zoom Capture

Zoom Capture archives M4A cloud recordings from selected hosts across Zoom accounts. The Flask dashboard manages credentials, hosts and scheduling, reports account and host outcomes, and browses the archive inventory. SQLite tracks discovery, retries and verified files. An unpublished or invalid transfer cannot replace an existing archive file.

## Install and start

1. Install CPython 3.12 or 3.13 and a maintained FFmpeg build with the MOV demuxer and an AAC decoder. Ensure the service identity can execute FFmpeg. Create a virtual environment and run `python -m pip install -r requirements.txt` in it.
2. Prepare a private local state directory and a separate writable archive directory. On POSIX, the service user must own the state directory with mode 0700. On Windows, limit the inherited ACL to the service identity and designated administrators. Use the canonical path to a stable archive volume. SQLite and lock files belong on local storage. Existing installations should follow the [migration guide](docs/remediation/MIGRATION-GUIDE.md).
3. Run `python service.py --state-dir <private-directory> setup-code` on the service computer. Run `python service.py --state-dir <private-directory> serve` using the same identity. The dashboard listens on loopback port 5000. Complete setup at [the local dashboard](http://127.0.0.1:5000) with the displayed code and a private passphrase.
4. Configure archive and log paths, scheduling time, IANA time zone and reconciliation windows in Settings. Add an account, choose its intended recording hosts, and test its connection. Activate the read scopes required for your coverage. [Zoom setup](ZOOM_SETUP.md)
5. Make a small manual run against your staging account. Review coverage, errors and verified files before enabling unattended production use. [Staging acceptance](docs/remediation/PRODUCTION-VALIDATION.md)

The default recent window is seven UTC dates. A rotating historical sweep revisits earlier dates within a configurable horizon, initially 365 days. A manual date run covers that UTC meeting date. Archive folders use the recording segment's UTC date. Filenames retain the topic and add an identity suffix. Ambiguous legacy files remain in place and appear as unidentified inventory entries.

## Operating the service

The supported entry point owns a local Waitress server and one coordinated scheduler. Service templates for [systemd](services/zoom-archival.service) and [launchd](services/zoom-archival.plist) assume a dedicated service user. A remote dashboard requires a configured TLS reverse proxy. Keep environment files, secret keys, SQLite sidecars, backups, logs and recordings outside version control. [Configuration and recovery](docs/remediation/MIGRATION-GUIDE.md)

Stop scheduling pauses automatic dispatch. Current work can finish. Start scheduling resumes it. A partial job, a permission error and an empty successful search have distinct outcomes. The Archive page shows the most recent indexed inventory. `python service.py --state-dir <private-directory> scan-archive` refreshes the physical inventory without claiming ownership of legacy media.

## Development and validation

Use a disposable environment, install `requirements-dev.txt`, ensure FFmpeg is on PATH, and run `python -B -m unittest discover -s tests`. The permanent suite uses fabricated credentials, generated audio, temporary state and controlled Zoom responses. For keyboard and accessibility checks, install the test packages with `npm ci --ignore-scripts`, install Chromium with `npx playwright install chromium` and run `npm run test:browser`. The browser test uses the active Python environment or BROWSER_TEST_PYTHON. Historical characterizations belong to the original baseline and deliberately demonstrate defects. [Corrected test results](docs/remediation/TEST-RESULTS.md) · [Findings tracker](docs/remediation/FINDINGS-STATUS.md)
