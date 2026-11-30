# Audit coverage

**Tested** means the named behavior was exercised with disposable fixtures. **Reviewed** means the implementation, configuration or published contract was inspected. **Partially verified** means important behavior still needs the target environment. **Not verified** identifies a boundary where there is no runtime evidence. These labels apply to specific behaviors; passing a characterization test can confirm a defect. See [test results](TEST-RESULTS.md) and [finding-level evidence](FINDINGS.json).

## Files in the baseline

| File | Status | Evidence and boundary |
|---|---|---|
| `app.py` | Tested | Copied Flask routes, first setup, account creation/toggle/profile mock, settings, status, logs and statistics. All route families reviewed, including auth/CSRF, path checks, picker, log attachments, exports and Start/Stop. Browser and source review supplements are linked below. |
| `config_manager.py` | Tested | Defaults, corrupt files, wrong schema, Fernet round-trip, edits, rejected replace, and independent concurrent writers. Actual production keys and contents excluded. |
| `scheduler.py` | Tested | Scheduled callback and manual POST, single/all scopes, overlapping runs, restarts, DST, status, logs, delayed availability, failures and boundary days. |
| `zoom_api.py` | Tested | Requests recorded in offline mocks, token refresh, pages, error codes, backoff, transfers, interruptions, optional participants. Provider contract cross-checked; tenant behavior requires staging. |
| `file_manager.py` | Tested | Real temporary directories; size shortcut, naming, real Mutagen parsing, success/skip/collision/cleanup and measured inventory traversal. |
| `stats_manager.py` (local) | Tested | SQLite WAL creation, legacy migration, lost/conflicting legacy entry, occurrence/time/attendance aggregates, query date boundary and shared transaction visibility. Export routes/source reviewed. |
| `stats_collector.py` (local) | Tested | Partial participant pages, repeated collection and real serial scheduling with mocked external calls. No attendee information accessed. |
| `templates/base.html` | Reviewed | Shared language, title, nav, footer, main, toast and CSRF integration, responsive dependencies. |
| `templates/dashboard.html` | Tested | Render, active/last/next status, counts, recent-error markup, quick stats and polling. |
| `templates/accounts.html` | Tested | Render; enabled state, add/edit/delete dialogs, validation, named controls, credential masking and connection feedback traced. |
| `templates/settings.html` | Tested | Render and JSON settings workflow; time and path feedback. Native desktop picker only reviewed. |
| `templates/manual_run.html` | Tested | Date/account form, progress and completion markup; real manual route and independent worker. |
| `templates/logs.html` | Tested | Render, date selection, filter, refresh and download controls; rotated history and error behavior inspected. |
| `templates/login.html` | Tested | Rendered with synthetic context and scanned with axe. Static error/name and focus behavior reviewed; speech needs human verification. |
| `templates/setup.html` | Tested | First-run page and valid password initialization through the Flask client. |
| `templates/stats.html` (local) | Tested | Render, chart/table alternatives, export controls, range/account parameter propagation, populated vs empty views. |
| `static/js/app.js`, `static/css/style.css` | Reviewed | Fetch/CSRF handling, toast semantics, CSS focus/contrast/layout, and interactions with Bootstrap and Chart.js. |
| `requirements.txt` | Tested | All eight direct packages; fresh installation with pip check, exact resolution, relevant transitive metadata/advisory audit. |
| `services/zoom-archival.service` | Partially verified | Parsed service settings; fixed paths, service identity, key provisioning, restart policy and missing health detection. Native systemd execution excluded. |
| `services/zoom-archival.plist` | Partially verified | Parsed with plistlib; arguments, operating identity, KeepAlive and file paths reviewed. Native launchd execution excluded. |
| `README.md`, `ZOOM_SETUP.md` | Reviewed | Supported Python claim, OAuth scopes, setup/restart and browsing feature against source and official APIs. |
| `.gitignore` | Reviewed | Current and historical treatment of config, environment, SQLite, private user directories and generated files. |
| `fixed` | Reviewed | Tracked historical security notes, treated as background; current source and safe evidence control the findings. |
| Git history, installation scripts, CI, tests | Reviewed | Five reachable commits; no baseline automated tests, Actions workflows, deployment/upgrade script or locked dependency build. Existing test discovery run recorded separately. |
| Ignored `.env`, `config.json`, private mail/settings, recordings, deployed service | Not verified | Fingerprints of the two config files were compared privately for preservation only. Private fixture data, runtime accounts, archive contents, service managers and deployment ACLs were excluded. |

[Recording and API evidence](RECORDING-RELIABILITY.md) · [Security and dependencies](SECURITY-REVIEW.md) · [Interface and assistive technology evidence](ACCESSIBILITY-REVIEW.md) · [Performance evidence](PERFORMANCE-REVIEW.md)

## Administrator workflows

| # | Workflow | Status | Outcome or remaining boundary |
|---|---|---|---|
| 1 | First-time installation | Tested | A fresh Windows Python 3.13 venv installed all declared packages with pip check. Temporary import created config/database. Native Unix service install and the full claimed Python range need release testing. |
| 2 | Initial configuration | Tested | Initial redirect and password setup, defaults and path/time update through a test client; corrupt local config cannot be safely recovered by the application. |
| 3 | Add a Zoom account | Tested | Synthetic account added and encrypted. Overlapping writes can lose it. |
| 4 | Test credentials | Partially verified | Successful mocked profile response and failed auth paths. Authentication plus correct scopes and coverage of two hosts need an authorized tenant. |
| 5 | Enable/disable | Tested | Toggle persists; daily excludes disabled accounts. Re-enabling has no automatic backfill. In-flight jobs use their original account snapshot. |
| 6 | Set archive location | Tested | A changed/missing root with historical completion flags suppresses repair. Controlled filesystem errors tested; removed mount and actual NAS remain unverified. |
| 7 | Set daily run time | Tested | Valid active edit updates the cron trigger. Invalid config and forced reschedule errors have misleading or blocking outcomes. |
| 8 | Complete a scheduled run | Tested | Registered callback executed locally. Same-instance Stop/Start can leave the next due job unable to execute. |
| 9 | Complete a manual run | Tested | Authenticated POST returned 202, a real background worker completed; the archive harness exercised media separately. Polling is only process-local. |
| 10 | Archive multiple accounts | Tested | Two fixture accounts, one failing and one healthy, account identity and sequential processing. Multiple hosts of an actual single account remain unverified. |
| 11 | Recover a failed download | Tested | Transfer retry, expired locator, partial/corrupt content, disk errors and previous valid target exercised. No durable retry or verified repair. |
| 12 | Catch up after missed days | Tested | Date advancement and sparse-month history reproduce gaps. |
| 13 | Restart during archival | Tested | Isolated child exited mid-transfer; interrupted post-publish validation, surviving stage and restart skip observed. Native service kill and physical power loss remain unverified. |
| 14 | Diagnose from logs | Tested | Failure and date/log settings, runs with a missing log, retention and directory migration reviewed. No persistent per-identity run history. |
| 15 | Browse archived recordings | Reviewed | README advertises a browser. The route inventory contains counts, stats and logs; there is no archive browser, media route or search. Read-only inventory and playback have different privacy costs. |
| 16 | Change application settings | Tested | Ordinary edits survive restart, atomically failed replacement preserves old bytes; lost-update and effective-time problems reproduced. |
| 17 | Upgrade while preserving data | Partially verified | Synthetic legacy JSON to working-tree SQLite migration tested at success/error/conflict boundaries. Production backups, restoration, service upgrade and historical archive association need an operator-approved rehearsal. |

## Eight review passes and outstanding evidence

1. **Discovery.** Recorded OS, tools, Git state, initial source fingerprints, history, components, third-party dependencies and working-tree differences. Mapped both entry points and data stores.
2. **Functional correctness.** Traced eligibility, account/host scope, pagination, identity, source retention, storage publication, migration and scheduling across module boundaries.
3. **Security.** Reviewed routes, admin trust boundaries, keys, session/CSRF, rendering, transport, filesystem, history and resolved dependencies. Evidence is defensive. No live probes, credential use or attack validation.
4. **Accessibility and usability.** Examined every rendered page/shared asset, dialog, state transition and screen-reader information need. Eight page states and three more modal states ran in headless Chrome with axe and keyboard checks. The accessibility report distinguishes browser observations, inspection and unperformed assistive-technology runs.
5. **Reliability and performance.** Exercised concurrency, account isolation, restart, optional statistics load, configuration recovery, time boundaries, scaled file scans and log reads.
6. **Tests.** Collected the baseline suite, ran static tools and offline fixture harnesses. A fresh dependency resolution repeated core archive and operations cases.
7. **Independent verification.** Checked account-wide semantics against the Zoom contract. Challenged collision and media findings with distinct file IDs, control audio and an independent decoder. Rechecked scheduler restart with the registered daily job and a new service instance, and lost config writes across separate processes. Verified positive controls including valid files, clean pagination, ordinary noncolliding accounts and failed config replacement.
8. **Assessment.** Reconciled IDs, evidence status, severity, outputs, score weights and rollout gates. Optional functions are catalogued separately.

Native deployment (Linux/macOS), production privileges, reverse-proxy behavior, real account scopes, live quotas/redirects, Zoom retention settings, multi-hour WAN/NAS transfers, crash-consistency under actual power loss and independent NVDA/JAWS/VoiceOver operation all need environments or access beyond the offline fixtures. The audit makes no claim about an individual production recording.
