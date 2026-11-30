# Qualifying the service runtime

The independent staging comparator needs a matching ffprobe executable on PATH. It enumerates every audio stream and independently hashes decoded PCM. The four Windows regression environments exercised FFmpeg/ffprobe 6.1.1, 7.1.1 and 9.1. Version 6.1.1 provided compatibility evidence after a hosted decoder returned success despite reporting a damaged track. [Windows configurations and outcomes](TEST-RESULTS.md)

Use the interpreter and PATH of the intended service identity. Run `python service.py check-runtime`, `python -m pip check` and `python tools/check_dependencies.py --include-dev`. The first command reads native versions and exits with status 1 when a component needs vendor review. Inventory includes the Python TLS library, the separate library loaded by PyCA, the Expat version, SQLite source ID, FFmpeg executable and selected journal policy. Record that output privately. Check the operating system’s security updates and vendor backports separately.

| Component | Original Windows regression environment | Isolated newer Windows environment |
|---|---|---|
| CPython | 3.13.3 | 3.13.18 and 3.12.16, independently installed managed standalone builds |
| SQLite / journal | 3.49.1 / DELETE | 3.54.1 / WAL, source ID `2026-10-16 14:45:20 555e07ef33f69a0957d24d8e555b702464a131d6f1607f4c3c1e4551e8e6ca76` |
| Python TLS | OpenSSL 3.0.16 | OpenSSL 3.5.9 |
| PyCA cryptography 50.0.2 | OpenSSL 4.0.3 | OpenSSL 4.0.3 |
| FFmpeg | 7.1.1 | 9.1 Gyan essentials, distribution ZIP SHA-256 `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd` |
| OS | Windows 11 10.0.26300 | Same kernel, independently installed interpreter, wheels and decoder. Expat 2.9.0 in this interpreter. |
| Browser tests | Chrome 158.0.8127.89, Playwright 1.62.1, axe-core 4.10.3 | Browser dependencies use the committed npm lockfile |

**SQLite.** Worker, dashboard, export and clock connections can overlap on one file. SQLite documents a rare WAL-reset race with multiple connections. The application chooses WAL on 3.51.3 or later, or on the documented 3.44.6+ and 3.50.7+ backport branches. Other builds use the DELETE rollback journal. Changing mode requires exclusive access, and failure stops initialization. With all processes stopped, initialize on a disposable copy. Open a fresh connection and read `PRAGMA journal_mode`, `SELECT sqlite_version(), sqlite_source_id()` and `PRAGMA integrity_check`. Keep the state DB on local storage. Never discard a journal/sidecar to make a backup pass. [SQLite vendor advisory](https://sqlite.org/wal.html#the_wal_reset_bug) · [SQLite backup API](https://sqlite.org/backup.html)

**Python and crypto.** Qualification uses the reviewed Python 3.12.16 and 3.13.18 upstream security floors for the supported minor series. The 3.13.18 security release ships as source from python.org. Verify a supported OS-vendor build or a checksum-verified isolated distribution. The November 24 OpenSSL advisory identifies corrections scheduled for December 1 in 3.5.10, 4.0.4 and 4.1.1. On November 30 the newer fixture consequently flagged both TLS libraries. The documented DANE/QUIC issues have specific prerequisites. Zoom Capture uses Requests HTTPS and PyCA Fernet. A deployment needs updated binaries, vendor evidence of backports, or a documented applicability decision for its actual build and other software that shares it. No application vulnerability or compromise was established by comparing version strings. [Python releases](https://www.python.org/downloads/source/) · [Python 3.13.18 release](https://www.python.org/downloads/release/python-31318/) · [OpenSSL advisory](https://openssl-library.org/news/secadv/20261124.txt)

**Media.** Install a vendor-maintained FFmpeg with MOV/M4A demuxing, the applicable audio decoders, PCM output and streamhash. Verify the program available to the service user. The reviewed upstream baselines are 7.1.5, 8.0.3, 8.1.4, 9.0.3 and 9.1 within their respective branches. Older downstream version strings need a vendor backport assessment. Run `python -B -m unittest discover -s tests -p test_archive_integrity.py` and the complete suite on the target build. Record the distribution digest and the executable hash. Exercise both a complete and truncated fixture. [FFmpeg releases](https://ffmpeg.org/download.html) · [Windows distributor and checksums](https://www.gyan.dev/ffmpeg/builds/)

**Platform and packages.** Install into a new venv with `python -m pip install -r requirements-wheels.txt` or `requirements-dev-wheels.txt` for tests. These locks include only public release wheels with SHA-256 for 31 deployment and two extra test packages. CI installs from the same locks. To review an update, edit the exact package pins, run `python tools/check_dependencies.py --write-wheel-lock`, review the diff against PyPI, do a fresh install and rerun qualification. npm uses `npm ci --ignore-scripts` and `npm audit`. Advisory coverage excludes arbitrary code defects and native OS packages. The checked Windows build passed a clean 33-package installation and pip dependency check. On Linux or macOS, use the intended distributor’s package/update and security records, run the same commands under the supervisor identity, and record filesystem and FFmpeg behavior. CI images do not qualify the deployed OS or supervisor. [pip secure installs](https://pip.pypa.io/en/stable/topics/secure-installs/)

The independent package review found a matching published wheel and committed digest for every pin on the six CI targets (198 of 198 pin/target combinations). macOS qualification targets Apple Silicon. On Intel macOS the current cryptography 50.0.2 release lacks a compatible wheel, so the locked installation fails closed. An independently built, vendor-supported and qualified environment would be needed there. [PyCA release files](https://pypi.org/project/cryptography/50.0.2/#files) · [GitHub runner architectures](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

## Measured hosted environments

The workflow captures the loaded libraries under each actual runner interpreter. All six of these cells selected the DELETE journal and reported PyCA OpenSSL 4.0.3. Release qualification still requires the deployed service account's binaries, patch sources and storage behavior. [Hosted native inventories](https://github.com/payown/Zoom-Capture/actions/runs/46511934621)

| Host | CPython | SQLite | Python OpenSSL | Expat | FFmpeg |
|---|---|---|---|---|---|
| Ubuntu 24.04 x64, Linux 7.0.0-1020-azure, glibc 2.39 | 3.12.16 / 3.13.18 | 3.45.1 | 3.0.13 | 2.9.0 | 6.1.1-3ubuntu5 |
| Windows Server 2025 x64, build 26100 | 3.12.10 | 3.49.1 | 3.0.16 | 2.7.1 | 9.1 essentials |
| Windows Server 2025 x64, build 26100 | 3.13.17 | 3.50.4 | 3.5.9 | 2.8.5 | 9.1 essentials |
| macOS 26.7.2 ARM64 | 3.12.10 | 3.49.1 | 3.0.16 | 2.7.1 | 9.0.2 |
| macOS 26.7.2 ARM64 | 3.13.17 | 3.50.4 | 3.5.9 | 2.8.5 | 9.0.2 |
