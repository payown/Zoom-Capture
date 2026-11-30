# Zoom Capture remediation

## Recovery baseline

Work began on main at 06e75871020704d6efad4c58185082f2449f0a04. Six tracked files had local edits (.gitignore, app.py, scheduler.py, zoom_api.py, templates/base.html and templates/dashboard.html). stats_manager.py, stats_collector.py and templates/stats.html were untracked along with docs/audit/. Commit 39231d0 on codex/production-remediation preserves the reviewed source, original audit and test fixtures. Its parent is the original main commit. The local private configuration and archive were excluded. The original 55 characterization results describe pre-remediation behavior.

## Archive ownership and recovery

The archival worker identifies each file by local account, canonical Zoom host, meeting occurrence UUID and recording-file ID. It uses a separate destination receipt for each configured root, checks mount identity, budgets filename bytes and preserves readable UTC date/account/topic organization. The same title and size can now represent multiple independent files. Missing IDs or malformed siblings produce visible incomplete results.

| Archive state | Durable action and recovery |
|---|---|
| Ready | Save a scoped object and expected source size. Inspect known receipts. A historical JSON flag or path without trustworthy ownership remains a hint. |
| Downloading | Reserve the owned random stage and intended destination in SQLite. Open the stage exclusively, stream bytes and leave the final destination untouched. A dead owner's partial stage is reclaimed under lock. |
| Validated | Check expected size where supplied, inspect the container, decode the first audio track through EOF using FFmpeg, require positive decoded time, compute SHA-256, flush bytes and persist the receipt. |
| Published / verified | Publish on the same volume without replacement and finalize the receipt. POSIX uses a hard link, Windows uses no-replace rename. A restart can observe either side of the filesystem/SQLite boundary and finish an already validated publication. |
| Retry or administrator action | Preserve prior bytes and receipts. Record the reason and retry eligibility. Restored or moved bytes can be adopted when the unique verified identity, size and digest agree with current source information. |

A filesystem scan populates the legacy inventory. Dashboard reads use SQLite. An unowned file remains intact, including one with the intended filename. A changed or missing mount fails closed. Independent review found and fixed a case where an old digest could incorrectly satisfy a refresh after the provider reported a new size. [Archive regressions](../../tests/test_archive_recovery.py)

## Provider discovery and coordination

Administrators select explicit hosts or enumerate active users. Authentication, listing, individual file access and optional attendance have distinct grants and outcomes. The transport renews account tokens, walks supported pages, verifies trusted origins and handles provider retry delays. The worker retains completed pages and valid sibling files when later pages or siblings fail. Expiring authenticated URLs and tokens are kept out of durable tracking.

Each host has a contiguous forward checkpoint and a rotating historical scan position. Normal runs combine a configurable recent overlap with catch-up and a 28-day historical interval. A manual historical run visits the full configured horizon. Persistent file identities drive later detail lookups for unfinished work outside recent windows. Scheduled and manual work share an OS run lock on one host. A separate clock lock selects one scheduler owner. Up to four independent account workers can progress during the job. Stops pause future dispatch; restarts recover abandoned work. Start/stop and last scheduled date survive process recreation.

Account, host and job results preserve unknown, empty, waiting, success, partial and failure outcomes. A one-date run retains its narrow scope. The dashboard reports last attempts and last successes independently, and reads the specific accepted job ID when following a manual request. A log-write failure is recorded before terminal job publication.

## Configuration, access and administration

Config mutations validate and replace JSON under a cross-process transaction lock. Malformed originals remain available for repair. Credentials retain Fernet compatibility and missing or incorrect keys fail explicitly. New installations initialize private keys and an owner-controlled setup code. Legacy password verification upgrades to scrypt after a successful login. The service uses a loopback Waitress server and explicitly configured local HTTPS proxy support. Importing the Flask module does not start services or migrate a live installation.

The migration preserves JSON history and merges valid hints into SQLite. Account-scoped queries use separate database connections. Statistics count meeting occurrences once and use the archive ledger to report verified downloads at the chosen root. Attendance collection is opt-in, cached per account/occurrence and subject to retention. CSV exports protect formula-like text. The dashboard uses local CSS and JavaScript, native controls, persisted error/status text and focused keyboard interactions.

## Validation and operator handoff

The permanent regression tests use isolated state, fabricated Zoom responses and locally generated media. [Tests and revised readiness assessment](TEST-RESULTS.md) · [Finding-by-finding status](FINDINGS-STATUS.md) · [Upgrade](MIGRATION-GUIDE.md) · [Rollback](ROLLBACK-GUIDE.md) · [Staging validation](PRODUCTION-VALIDATION.md) · [Accessibility acceptance](ACCESSIBILITY-VALIDATION.md) · [Remaining risks](REMAINING-RISKS.md) · [Release notes](RELEASE-NOTES.md)

## Independent review and protection checks

The source review covered recording discovery, download and publication boundaries, SQLite and JSON migrations, cross-process locks, dashboard rendering, accessibility and authentication, native service templates and the package graph. The reviewers challenged root changes, symlinks and aliases, case-only moves, provider size changes, visibility of old receipts, empty host coverage, concurrent edits, path probes and keyboard focus. The resulting corrections have permanent regressions. Per-file errors retain the meeting occurrence and file identity in the detailed job report. Automatic announcements summarize the transition.

The recovery commit preserves all nine pre-existing source changes and the 29 original audit documents, evidence files and tests. The audit tree remains identical to that commit. Both private configuration fingerprints matched their pre-work values. Application and media tests used isolated directories and generated keys. Only disposable service instances were started, without production Zoom accounts. The reachable-history credential scan identified a single synthetic string in the preserved historical performance test and zero configuration, database or recording blobs. The Git index excludes the private state and media. No remote operation or deployment was performed.

[Finding-by-finding status](FINDINGS-STATUS.md) · [Corrected tests](TEST-RESULTS.md) · [Dependency advisories](DEPENDENCY-REVIEW.md)

## Local commit ledger

The remediation branch descends from main at `06e7587`. Commits below are in application order. The final documentation commit records the validated findings, operator guides and readiness assessment; identify it as the branch tip with `git log -1 --oneline`. All commits are local.

| Commit | Finding IDs | Change |
|---|---|---|
| `39231d0` | Baseline | Preserve audited working tree and historical characterization evidence |
| `dd4a59d` | ARC-03, ARC-04, ARC-05, ARC-06, ARC-12, ARC-13, SEC-04, SEC-11, IO-01 | validate private stages and publish without replacement |
| `9c3c790` | ARC-06, ARC-13, PERF-01 | reconcile committed bytes and retain ambiguous legacy files |
| `8bd8100` | CFG-01, CFG-02, SEC-01, SEC-03, SEC-09 | protect credential keys and serialize validated settings updates |
| `a1febbc` | DB-01, DB-02, DB-03, SEC-08, SEC-09, UI-06 | preserve legacy state and report verified account-scoped analytics |
| `6a83678` | CFG-01, SEC-03 | serialize account name conflicts and durably initialize encryption keys |
| `9060e84` | SEC-01, SEC-02, OPS-05, DEP-01 | bind a supervised private service and pin audited runtime dependencies |
| `eaeb71c` | ARC-01, ARC-08, ARC-09, ARC-10, SEC-07 | paginate intended Zoom resources and respect provider retry responses |
| `7e07ae9` | OPS-01, OPS-02, OPS-03, OPS-04, OPS-05, OPS-06 | persist job ownership, clock health and outcomes |
| `d051373` | ARC-01, ARC-02, ARC-06, ARC-07, ARC-08, ARC-09, ARC-11, PERF-02 | reconcile host windows and retry unfinished file identities |
| `dfeb647` | ARC-06, SEC-04 | reject linked archive ancestors and retain ownership across case-only renames |
| `174f393` | ARC-06, ARC-13 | retain the current source size during receipt recovery and relocation |
| `d9aa4be` | ARC-01, ARC-09, ARC-10, OPS-03 | verify canonical hosts, encode attendance IDs and separate permission failures |
| `2b056ff` | CFG-01, SEC-02, SEC-05, SEC-06, SEC-08, UI-04, UI-06, UI-07 | protect dashboard requests and preserve concurrent form edits |
| `f599a28` | SEC-04, OPS-04, PERF-01 | confine log appends and rotations to verified local files |
| `9d4f063` | DB-01, OPS-05, SEC-09 | rehearse legacy restoration and smoke-test private WSGI startup |
| `8e15408` | ARC-01, ARC-05, ARC-06, SEC-09 | compare staging identities and verified media privately against independent inventory |
| `71383dd` | OPS-05 | close the actual Windows service test process and verify scheduler lock release |
| `0eabf4b` | UI-01, UI-02, UI-03, UI-04, UI-05, UI-06, UI-07, UI-09, SEC-10, PERF-01, PERF-03 | preserve keyboard focus and announce exact job and archive outcomes |
| `b6e8693` | QA-01, DEP-01 | run isolated cross-platform regression and accessible browser checks in CI |
| `43d4637` | DEP-01, QA-01 | check Python test pins and update the affected CSS selector parser |
| Branch tip · documentation | QA-01, ARC-01, OPS-05, UI-01 | Record the 48 dispositions, test results, staging decision, migration, rollback, operator instructions and manual acceptance requirements. |
