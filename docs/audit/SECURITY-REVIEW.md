# Security, privacy and dependencies

**The dashboard is unsafe to expose as shipped.** The distributed services supply a fixed example signing key that the web application accepts. If the example is installed unchanged, dashboard authentication cannot establish who issued an administrative session. Both services also supply a malformed example encryption key; an unchanged install can store newly entered OAuth secrets in plaintext. These findings establish defects in the distributed configuration. The production environment, real keys, firewall and cloud account access were outside this review. [Flask web security](https://flask.palletsprojects.com/en/stable/web-security/) · [Fernet 43.0.3](https://cryptography.io/en/43.0.3/fernet/)

Audit date: 2026-11-30. The source is the dirty working tree rooted at commit `06e75871020704d6efad4c58185082f2449f0a04`, including untracked statistics code. Every finding here is confirmed by source inspection; the occurrence of its prerequisites on a production installation is unverified. Full evidence, inspection procedure, alternatives, impact, implementation risks and acceptance criteria for each finding are in the [structured records](evidence/security.json).

## Trust boundaries

| Boundary | Current controls | Residual risks |
|---|---|---|
| Browser to dashboard | Global pre-request auth gate; static assets exempt. Single administrator password, salted verifier, constant-time comparison, signed cookie, POST logout, state-changing APIs require session CSRF token. Login and manual-run throttles. | Service signing template, enrollment and transport weaknesses affect all accounts. CSRF renewal and throttles can disrupt operations. Per-process in-memory IP limits reset on restart. A reverse proxy can collapse clients onto one rate-limit key unless configured safely. |
| Browser rendering | Jinja autoescape, toast and log text escaping, masked secret on account API/blank edit field, DENY frame header, nosniff and CSP. | Account and client identifiers are available in full to authenticated API consumers. A normal-length secret exposes a four-character suffix; exactly four characters would expose that entire unusually short value. The UI needs only an “is configured” indication. SEC-06 identifies an unsafe code context. |
| Browser assets | Bootstrap 5.3.3, Bootstrap Icons 1.11.3, Chart.js 4.4.7 have versioned CDN URLs. | CSS/JS depend on external availability, with no subresource integrity digests; inline scripts and event handlers require permissive CSP. Third-party script execution shares the administrator page’s authority. Self-host tested assets or verify hashes. No compromised dependency was observed. |
| Service to Zoom | Fixed HTTPS OAuth/API base, Basic client authentication for token exchange, bearer access in memory, default certificate verification, short token cache, client session closure in account finally. | Returned download URL determines initial bearer destination. Redaction is incomplete. Production Zoom credentials, endpoint responses and network retrieval were never used. |
| Config, reports, dashboard exports | JSON updates use local lock and mkstemp/replace; Fernet can protect client secrets. Query values in statistics use SQLite parameters. No generic file browser/download API for recordings was found. | Data directory, backups and service files are a single trust domain. Host and participant emails, names, times, recording paths and account IDs are sensitive even with Fernet enabled. |
| Archive/log filesystem | mkstemp for recording staging; dates in log read/download routes constrained to eight digits with fixed filename; configured root selected by administrator. | Account name directories, filesystem links, advisory path probe and storage sharing need isolation. Mount ownership and ACLs, NAS semantics, log permissions and actual archive access were not inspected. |
| Local and remote deployment | Linux unit specifies a dedicated user. Debug and development reloader are off. Flask sets HSTS when request.is_secure. | `app.run` binds all IPv4 interfaces over HTTP. Proxy forwarding is not configured. A system-domain launchd job has no UserName restriction here; per-user launch agents have different privileges. Service templates embed the two secrets in conventional environment definitions. |

The same account password grants administrative write access, logs, participant exports, scheduler control and settings. The application documents a single administrator, so lack of multi-role authorization is not counted as a standalone defect. An authenticated settings path test lets the server check paths visible to its own user, and the native picker acts on the **server desktop**. The service has no route accepting an arbitrary remote URL for download. Initial Zoom trust is therefore a necessary condition for SEC-11. [OWASP Top 10](https://owasp.org/projects/top-ten) · [ASVS 5.0](https://asvs.owasp.org/) · [Python 3.13 security considerations](https://docs.python.org/3.13/library/security_warnings.html)

For a localhost-only administrator, binding loopback limits network exposure. Local users/processes, browser sessions, backups and shared mounts remain relevant. For a network deployment, enroll the owner before exposing the port, terminate TLS at a trusted boundary, configure cookie and proxy behavior deliberately and keep the backend from accepting direct remote connections. The Linux unit’s dedicated account needs explicit access to writable application state, archive/log directories and read-only secrets. A system launch daemon needs a dedicated account or equivalent privilege controls. Store secrets outside readable unit/plist definitions, apply owner-only ACLs to secrets and private metadata and verify that restore includes matching encryption keys. No service changes were made. [Flask production deployment](https://flask.palletsprojects.com/en/stable/deploying/) · [systemd execution credentials](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) · [Apple launchd job domains](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)

## Confirmed findings

### SEC-01 · P0 · Service templates accept a publicly known session signing key

The signing-key guard recognizes an empty value and one unrelated sample string. Both distributed service templates set a different fixed sample. A service template is installed without replacing its placeholder, and another party can reach the dashboard.

The dashboard password provides no reliable boundary under this condition. All connected accounts and confidential reporting share one administrator identity. Generate or provision a private persistent key out of band. Reject all placeholders, short/invalid keys and missing production keys at startup. Remove literal key assignments from service templates.

Source locations: `app.py:30-39,131-142`, `services/zoom-archival.service:12-15`, `services/zoom-archival.plist:22-30`. [Official guidance](https://flask.palletsprojects.com/en/stable/web-security/)

### SEC-02 · P1 · First-run ownership and dashboard credentials cross a plaintext network boundary

The documented command starts an HTTP listener on every IPv4 interface. Initial administrator setup needs no proof of local ownership. The session cookie does not explicitly require HTTPS. Reachable network interface before setup, or remote administrator login over plaintext HTTP. Local firewall or a private TLS proxy changes exposure.

A reachable uninitialized instance can be claimed by its first visitor. Remote plaintext sessions can expose passwords, cookies and newly entered Zoom secrets on the network. Default to loopback, restrict bootstrap to an owner-controlled channel, require TLS for remote access, configure Secure/HttpOnly/SameSite cookies, trusted proxies/hosts and bounded request sizes.

Source locations: `app.py:131-142,180-196,207-227,787-794`, `README.md:58-72`, `services/zoom-archival.service:6-10`, `services/zoom-archival.plist:7-16`. [Official guidance](https://flask.palletsprojects.com/en/stable/web-security/)

### SEC-03 · P1 · Missing or invalid encryption keys silently change credential handling

A missing or malformed Fernet key leaves the cipher unset. Writes then persist the clear client secret. Wrong or missing decryption keys return ciphertext as a usable credential. Creating/editing accounts without a valid key or restoring encrypted config under a different key.

Anyone with read access to an affected config or backup can recover plaintext OAuth secrets. A restore with a wrong key can stop archival for every affected account. Fail closed for credential writes and protected reads. Provide an explicit offline migration with a verified backup and a documented key backup/rotation process.

Source locations: `config_manager.py:40-96,99-122,166-182`, `app.py:12-13,47-52`, `services/zoom-archival.service:13-15`, `services/zoom-archival.plist:22-30`, `README.md:54-72`. [Official guidance](https://cryptography.io/en/43.0.3/fernet/)

### SEC-04 · P1 · Archive directory components and the path write probe can affect unrelated files

An editable display name is combined with an archive root as a path. Existing directories and links are followed. The path probe writes and unlinks a predictable child filename even if it already exists. An administrator supplies an unintended path-like name, a shared storage writer can change links, or a selected directory already contains the probe filename. OS access remains limited by service-account permissions.

Recordings may be written outside the intended tree. A legitimate file used as the probe can be overwritten and removed during a settings check. Separate the stable directory component from the display name. Confine resolved destinations to owned roots and account for symlink changes in writable parents. Probe with an exclusively created temporary file and unlink only that file.

Source locations: `file_manager.py:27-33,64-70`, `app.py:322-339,354-365,449-503,557-601`, `scheduler.py:355-377,387-414`. [Official guidance](https://docs.python.org/3.13/library/tempfile.html)

### SEC-05 · P2 · The dashboard password verifier uses one fast hash

Salted SHA-256 lacks the computational and memory cost expected of a password verifier. A third party obtains the stored verifier and the password is guessable.

Offline guesses can be tested at low cost independently of the online rate limit. Adopt a versioned memory-hard verifier, e.g. Werkzeug’s supported scrypt or Argon2id. Upgrade a verified legacy hash on successful login.

Source locations: `app.py:109-111,156-166,187-195`, `config_manager.py:244-254`. [Official guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

### SEC-06 · P2 · Editable account names are embedded in executable event-handler text

The delete handler treats an account display name as JavaScript string content inside an HTML attribute. HTML autoescaping is insufficient for this second parsing context; CSP permits inline scripts. An account name contains punctuation such as an apostrophe, or untrusted names have entered the account configuration. Editing accounts already requires administrator access.

Ordinary names can break deletion. Crafted stored text would be evaluated in the administrative page’s execution context if activated. Attach a static event listener and read a data attribute or use the account ID to look up the name; render confirmation with textContent.

Source locations: `templates/accounts.html:45-57,320-333`, `app.py:213-221,322-339,354-365`. [Official guidance](https://flask.palletsprojects.com/en/stable/web-security/)

### SEC-07 · P2 · Upstream errors and recording URLs can enter logs and job status

OAuth errors include raw response text. Download and API exceptions can carry full request URLs; the scheduler logs exceptions and places some exception messages into status. A network, Zoom or download error contains sensitive text, signed query parameters, meeting identifiers or titles.

Short-lived recording access information or private metadata can be copied into accessible logs or diagnostics. Map exceptions to safe error codes, HTTP status and request references. Redact URL query data, bodies, credentials and control characters before any logger or status result.

Source locations: `zoom_api.py:78-89,145-161,240-263`, `scheduler.py:407-416,434-460,583-593`, `app.py:409-421,640-643`. [Official guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

### SEC-08 · P2 · Spreadsheet exports treat imported meeting and participant text as cell content

CSV quoting preserves delimiters but does not give text cells a type. Spreadsheet software can interpret formula-like meeting or participant values when opening an export. An administrator opens an export containing external names or topics in a formula-evaluating spreadsheet.

The spreadsheet may interpret external data as commands or calculations under its own security settings. Offer a spreadsheet-safe export with cells explicitly typed as strings or defined text encoding for all supported spreadsheet readers. Preserve exact data in JSON.

Source locations: `stats_manager.py:347-365,399-419`, `app.py:734-772`. [Official guidance](https://owasp.org/www-community/attacks/CSV_Injection)

### SEC-09 · P2 · Attendance data persists by default without retention or sidecar safeguards

Participant names, emails and attendance times enter a long-lived SQLite database if Zoom allows the request. The service offers no independent opt-in or purge policy. Git rules exclude .db files but omit active WAL/SHM sidecars. The optional participant API is authorized and returns data. Git risk also requires operating in a checkout and adding the sidecars.

Personally identifying attendance data may outlive the intended purpose or be included in backups or source-control staging. Make attendance an explicit opt-in distinct from archive completeness, minimize fields, expose retention/purge settings, isolate the DB and its sidecars in a protected data directory and add ignore rules.

Source locations: `scheduler.py:299-315`, `stats_manager.py:13-49,69-75,187-207`, `app.py:726-772`, `.gitignore:1-8`. [Official guidance](https://sqlite.org/wal.html)

### SEC-10 · P2 · CSRF rotation invalidates further actions on a long-lived page

The first mutation after the age threshold is accepted and changes the signed session token. The current page continues submitting its original token. Login and setup compare tokens without an age check. An administrative page stays open longer than one hour and performs successive changes without a full reload.

A second save, scheduler control or logout can fail with a generic 403. Implement a single documented token lifetime. Refresh client tokens coherently or use a maintained CSRF implementation and explicitly handle expiration and reauthentication.

Source locations: `app.py:57-104`, `static/js/app.js:7-33`, `templates/base.html:6,61-65`. [Official guidance](https://flask.palletsprojects.com/en/stable/web-security/)

### SEC-11 · P2 · Bearer authorization is bound to HTTPS but not the initial download origin

Recording URLs are supplied by the authenticated Zoom API. The client checks only the HTTPS prefix before attaching its OAuth bearer. Redirect policy is the Requests default. The upstream response supplies a foreign, incorrect or compromised HTTPS destination. No route accepts arbitrary dashboard-provided download URLs.

If the upstream trust boundary fails, the account’s short-lived token could reach an unintended origin, or the service could fetch an unintended resource. Confirm documented regional and vanity origins with Zoom. Attach credentials only to a validated first-party origin; validate redirect destinations and TLS scheme, and omit bearer headers where a signed CDN URL suffices.

Source locations: `zoom_api.py:203-229,240-261,294-321`, `scheduler.py:369-375`. [Official guidance](https://requests.readthedocs.io/en/latest/user/advanced/)

### DEP-01 · P1 · Dependency ranges admit publicly affected builds and cannot reproduce a deployment

The audit host satisfies direct ranges while carrying affected versions of Requests and urllib3. No tested lock or hashes identify a deployment. The cryptography upper bound excludes all releases from 44 onward. Reusing an affected environment, or installing the same unpinned requirements at different times. Practical impact depends on vulnerable features and runtime input.

Security and runtime behavior vary across otherwise identical deployments. Produce tested platform/Python-specific constraints and hashes, rerun a public advisory scan in CI, triage component reachability, and advance targeted security bounds. Verify Fernet compatibility and rollback before changing its cap.

Source locations: `requirements.txt:1-8`, `README.md:39-54`. [Official guidance](https://pip.pypa.io/en/stable/topics/repeatable-installs/)

## Dependency evidence and applicability

The host Python 3.13.3 installed metadata supplied eight direct and 25 active transitive distributions for this Windows interpreter. Every active dependency edge met its installed version constraint. The separately obtained [fresh installation inventory](evidence/fresh-environment.txt) lists 32 distributions and differs materially from the host. The omitted Windows colorama edge depends on the installed Click version. The host snapshot is not a manifest of a running deployment. Python’s 3.10 branch reached upstream end-of-life in October 2026; distinguish application syntax compatibility from a supported security-maintained deployment. The stated 3.10+ range also admits untested future Python majors. [Python version status](https://devguide.python.org/versions/) · [Repeatable installs](https://pip.pypa.io/en/stable/topics/repeatable-installs/)

| Host package | Exact version | Relation | Requires Python (package metadata) | License metadata |
|---|---|---|---|---|
| APScheduler | 3.11.2 | Direct | >=3.8 | MIT License |
| blinker | 1.9.0 | Transitive | >=3.9 | MIT License |
| certifi | 2025.4.26 | Transitive | >=3.6 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 1.17.1 | Transitive | >=3.8 | MIT License |
| charset-normalizer | 3.4.2 | Transitive | >=3.7 | MIT License |
| click | 8.2.1 | Transitive | >=3.10 | BSD-3-Clause |
| colorama | 0.4.6 | Transitive | !=3.0.*,!=3.1.*,!=3.2.*,!=3.3.*,!=3.4.*,!=3.5.*,!=3.6.*,>=2.7 | BSD License |
| cryptography | 43.0.3 | Direct | >=3.7 | Apache Software License; BSD License |
| Deprecated | 1.3.1 | Transitive | >=2.7, !=3.0.*, !=3.1.*, !=3.2.*, !=3.3.* | MIT License |
| filelock | 3.18.0 | Direct | >=3.9 | Unlicense |
| Flask | 3.1.2 | Direct | >=3.9 | BSD-3-Clause |
| Flask-Limiter | 3.12 | Direct | >=3.10 | MIT License |
| idna | 3.10 | Transitive | >=3.6 | BSD License |
| itsdangerous | 2.2.0 | Transitive | >=3.8 | BSD License |
| Jinja2 | 3.1.6 | Transitive | >=3.7 | BSD License |
| limits | 5.8.0 | Transitive | >=3.10 | MIT |
| markdown-it-py | 3.0.0 | Transitive | >=3.8 | MIT License |
| MarkupSafe | 3.0.3 | Transitive | >=3.9 | BSD-3-Clause |
| mdurl | 0.1.2 | Transitive | >=3.7 | MIT License |
| mutagen | 1.47.0 | Direct | >=3.7 | GNU General Public License v2 or later (GPLv2+) |
| ordered-set | 4.1.0 | Transitive | >=3.7 | MIT License |
| packaging | 25.0 | Transitive | >=3.8 | Apache Software License; BSD License |
| pycparser | 2.22 | Transitive | >=3.8 | BSD License |
| Pygments | 2.19.1 | Transitive | >=3.8 | BSD License |
| python-dotenv | 1.1.1 | Direct | >=3.9 | BSD License |
| requests | 2.32.3 | Direct | >=3.8 | Apache Software License |
| rich | 13.9.4 | Transitive | >=3.8.0 | MIT License |
| typing_extensions | 4.14.1 | Transitive | >=3.9 | PSF-2.0 |
| tzdata | 2025.2 | Transitive | >=2 | Apache Software License |
| tzlocal | 5.3.1 | Transitive | >=3.9 | MIT License |
| urllib3 | 2.4.0 | Transitive | >=3.9 | MIT |
| Werkzeug | 3.1.5 | Transitive | >=3.9 | BSD-3-Clause |
| wrapt | 2.1.1 | Transitive | >=3.9 | BSD-2-Clause |

All direct requirements have active responsibilities. Flask and Flask-Limiter implement routing and request quotas, APScheduler dispatches jobs, Requests retrieves Zoom data, Mutagen parses containers, filelock guards JSON file access, cryptography provides Fernet and python-dotenv loads secrets. SQLite and CSV are from the standard library. Direct ranges fit this host. APScheduler’s upper bound protects APIs used by the existing 3.x integration. A major upgrade demands job/scheduler lifecycle tests. Mutagen validation should be regression-tested on normal and damaged files; a version bump alone cannot establish media integrity. Test older and new Fernet envelopes with the same key and legacy configs before changing the cryptography cap. Platform/Python markers can select other transitive packages. No application license was present among tracked files. Mutagen’s GPLv2+ metadata merits a distribution-specific review if packaging the application for redistribution; this inventory makes no legal determination. [APScheduler 3.x](https://apscheduler.readthedocs.io/en/3.x/userguide.html) · [Requests](https://requests.readthedocs.io/en/latest/user/advanced/) · [Mutagen](https://mutagen.readthedocs.io/en/latest/) · [filelock](https://py-filelock.readthedocs.io/en/latest/) · [PyCA 43.0.3](https://cryptography.io/en/43.0.3/fernet/)

**Independently checked public advisories.** Host Requests 2.32.3 falls below 2.32.4, the fix for CVE-2024-47081. The advisory requires particular URL input and relevant netrc credentials; this audit did not inspect any such file. Host urllib3 2.4.0 falls within the published affected range for GHSA-2xpw-w6gg-jr37, which concerns streaming compressed HTTP responses. The service actually streams remote downloads, while input and compression still determine practical exposure. The fresh solve selected Requests 2.34.2 and urllib3 2.8.0. A package-level match is sufficient to justify a dependency fix, but does not show a production compromise. [Requests advisory](https://github.com/psf/requests/security/advisories/GHSA-9hjg-9r4m-mvj7) · [urllib3 streaming advisory](https://github.com/urllib3/urllib3/security/advisories/GHSA-2xpw-w6gg-jr37) · [OSV](https://osv.dev/)

### Complete scan of the host and fresh Python inventories

On November 30, 2026 at 17:42 UTC, the audit queried public PyPI release metadata for all 56 distinct name/version pairs across both environments. For each active record returned by PyPI, the audit looked up the public OSV entry. Counts group aliases for the same advisory within the package and exclude withdrawn records and publications after the audit date. Every version lookup succeeded and every publication date was available. The [machine-readable results](evidence/dependency-advisories.json) list each release, its source URL, all associated identifiers and the reported fix versions. [PyPI release API](https://docs.pypi.org/api/json/) · [OSV API](https://google.github.io/osv.dev/api/)

| Audited environment | Packages examined | Packages with version matches | Distinct package/advisory matches | Affected packages (matches) |
|---|---:|---:|---:|---|
| Windows host | 33 | 10 | 27 | cryptography (6), filelock (4), urllib3 (8), requests (2), Werkzeug (2), Flask (1), certifi (1), idna (1), Pygments (1), python-dotenv (1) |
| Fresh Windows solve | 32 | 2 | 19 | cryptography 43.0.3 (6), filelock 3.32.7 (13) |

Both fresh matches have relevant fixes outside the project's current upper bounds. PyPI lists cryptography fixes from 44.0.1 through 49.0.0 for the matched records. It lists filelock 4.0.9 or 4.2.1 for the 13 fresh-version records. Evaluate each affected operation against Fernet and the specific filelock APIs used here. A different, newer filelock 3.x resolved in the clean environment, and the applicability intervals and features differ between its advisories and the host's. Test supported lock and file-ownership semantics before admitting a new major release; lock-directory ACLs are an independent control. Counts measure published affected versions; an application exploit, production installation or incident was not demonstrated. [PyPI cryptography 43.0.3](https://pypi.org/pypi/cryptography/43.0.3/json) · [PyPI filelock 3.32.7](https://pypi.org/pypi/filelock/3.32.7/json)

The initial pip-audit CLI attempt referenced a temporary file from a different sandbox invocation. Regenerating the pins within one shell fixed the path. Its PyPI lookup then failed on sandbox DNS and the escalation wait was interrupted. The approved metadata scan above completed after that failure. Python-version CI across supported OSes, a full reachability decision for each affected feature, and a dedicated browser-package advisory scan remain outside this Python version scan.

### Dependency reachability cross-checks

On the fresh solve, eleven of the thirteen filelock advisories concern soft-lock or read/write-lock classes. Zoom Capture requests the ordinary platform `FileLock` in `ConfigManager.__init__`. The two findings directly relevant to its normal native lock paths concern inherited Windows ACLs and Unix lock-file handling in a directory writable by someone other than the service. Confirm which backend runs on each target, including any fallback on network storage. Of the six cryptography advisories, three concern certificate verification, one concerns elliptic-curve validation and two concern OpenSSL shipped in binary wheels. Zoom Capture invokes Fernet; no application invocation of the named certificate or curve APIs was found. The installed wheel and OpenSSL version still belong in the deployment inventory. [Windows lock ACL advisory](https://github.com/advisories/GHSA-8mx5-7m5m-r77g) · [Unix lock-file advisory](https://github.com/advisories/GHSA-69hj-f68j-2879) · [Fernet](https://cryptography.io/en/43.0.3/fernet/) · [All matched advisory IDs](evidence/dependency-advisories.json)

| Audited component | Published evidence and relevance |
|---|---|
| cryptography 43.0.3, host and fresh | The PyCA wheel advisory covers bundled OpenSSL in versions 42.0.0 through 44.0.0. The requirements cap excludes the wheel release carrying its fix. The application invokes Fernet for local secret storage. This does not establish use of the affected OpenSSL TLS feature by Fernet; Requests uses its own Python TLS stack. [PyCA advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-79v4-65xg-pq4g) |
| Flask 3.1.2, host | Affected session access patterns can omit the cookie Vary header when using a caching proxy. Protected routes here also call session.get, and caching proxy behavior is unknown. Do not cache private admin responses. The fresh Flask 3.1.3 includes the published fix. [Flask advisory](https://osv.dev/vulnerability/GHSA-68rp-wp8r-4726) |
| filelock 3.18.0, host | A published lock-file link handling issue matters when an untrusted user can write to a shared lock directory. The configured lock is next to config.json; deployment directory ownership determines reachability. [filelock advisory](https://osv.dev/vulnerability/GHSA-w853-jp5j-5j7f) |
| python-dotenv 1.1.1, host | The project uses load_dotenv. The published issue concerns set_key and unset_key when rewriting files, which the application does not call. [python-dotenv advisory](https://osv.dev/vulnerability/GHSA-mf9w-mj56-hr94) |

## History, sensitive files and verification

Five reachable Git commits, 37 unique blobs. No tracked production .env, config.json, .db or .m4a blobs matched the history check. The initial commit contained a local assistant settings file with eight permission entries, removed in the next commit; a structure-only check found no mentions of the four secret field names scanned there. The tracked `fixed` is a 242-line historical review artifact. Current implementation was inspected independently. The credential heuristic returned zero non-placeholder literal matches for its provider/private-key formats, literal assignments and literal bearer patterns. This small heuristic cannot establish that every opaque string is harmless, detect arbitrary Zoom-format IDs reliably, or cover unreferenced objects, other clones, remotes, caches or release artifacts. No matched secret values were printed. Git ignores .env, config.json and the primary database; a synthetic check confirmed missing ignores for SQLite sidecars and example log/archive paths. Ignore rules constrain Git behavior only. [Git ignore semantics](https://git-scm.com/docs/gitignore) · [SQLite WAL files](https://sqlite.org/wal.html)

The following commands produced the count-only review, installed-metadata inventory and scoped scanner attempts. The temporary pin list contained public package names and versions only; no application imports were required. The audit interpreter in this shell was the already-installed Python, used read-only with `-B`, and the generated pin file and scanner cache were under the shell’s temporary directory.

```powershell
git log --all --pretty=format:'%h %as' --name-only
git branch --all
git check-ignore --no-index .env config.json zoom_capture.db zoom_capture.db-wal zoom_capture.db-shm logs/zoom_archival_20000101.log archive/20000101/synthetic.m4a
python -B docs/audit/tests/dependency_history.py --history
$auditPins = Join-Path ([IO.Path]::GetTempPath()) 'zoom-capture-audit-362aca83-pins.txt'
python -B docs/audit/tests/dependency_history.py --pins $auditPins
python -m pip_audit --version
$auditCache = Join-Path ([IO.Path]::GetTempPath()) 'zoom-capture-audit-362aca83-pip-audit'
python -m pip_audit -r $auditPins --disable-pip --no-deps --cache-dir $auditCache --timeout 8 --progress-spinner off --format json -o docs/audit/evidence/python-advisories.json
python -B docs/audit/tests/advisory_inventory.py
```

pip-audit reported version 2.10.0. The commands above did not exercise HTTP attack paths or an active service. Security regression criteria in [the finding records](evidence/security.json) are proposed controls. Synthetic operational tests, static analyzer output and fresh install results are recorded in [TEST-RESULTS.md](TEST-RESULTS.md). No sensitive data was sent to external advisory services.

