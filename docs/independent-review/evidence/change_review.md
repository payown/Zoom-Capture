# Architecture, change and evidence coverage

The reviewed patch `39231d0..0067367` contains **74 files, 8,383 insertions and 4,245 deletions**. The patch was traversed from the Git objects, including added, modified and removed lines. The table records the architectural or evidence boundary assessed for every affected path. Deep checks and observed counterexamples are in the topic reports. A path's presence in this inventory does not imply each statement was executed.

The parent of the preserved baseline is `06e75871020704d6efad4c58185082f2449f0a04`. Its six edited and three new application files and the original audit were captured at `39231d0`. There are 21 commits after `39231d0`, or 22 after the original audited commit when the baseline capture itself is included. Historical audit tests and results were preserved as reference data.

## State and archive ownership

On the supported single state database, both scheduled and manual job locks derive from its path. Archive shard locks use the same database filename and the first digest byte. Competing runtimes sharing that database correctly see one worker. Different local state databases have independent run locks, checkpoint/ownership records, native archive shard locks and SQLite uniqueness boundaries. The sole shared boundary in that topology is no-replace publication at the destination pathname.

Two temporary schedulers with separate local SQLite databases pointed at the same disposable archive and processed the same exact account, host, occurrence and file ID concurrently. A barrier held both transfers before publication. Each job succeeded and recorded one download in its own database. The archive contained two media paths with identical independently computed SHA-256 and matching synthetic source bytes. Each database had one verified receipt. This demonstrated duplicate work and independent ownership under a recovery misconfiguration, with no overwritten bytes observed. It is outside the migration guide's single-service topology. An isolated restore needs its own archive copy before the restored service can start. A two-state claim must not be treated as protected by interprocess locks merely because both processes run on one machine.

```powershell
& .\.venv-remediation\Scripts\python.exe -I -B docs/independent-review/evidence/change_shared_root.py
```

One assertion-bearing test passed in 0.564 seconds. This is separate from the 12 discovery tests. It used real local SQLite databases, native file locks, actual archive publication, FFmpeg and synthetic transport. SMB, NFS and remote service managers were outside this check. [Shared-root fixture](change_shared_root.py)

## Complete patch inventory

| Changed path | Lines | Review decision or boundary |
|---|---:|---|
| `.github/workflows/regression.yml` | +54 / −0 | Adds a six-cell OS/Python matrix and Chromium job. Configuration is evidence of intent. A completed native matrix and service-manager acceptance require separate records. |
| `.gitignore` | +17 / −0 | Adds keys, SQLite sidecars, logs, media, staging files and npm/environment exclusions. These patterns neither provision deployment permissions nor validate backups. |
| `README.md` | +13 / −94 | Replaces the quick-start and documents the decoder, loopback WSGI and rolling windows. Its broad M4A coverage statement omits the separate track class in DISC-01. |
| `ZOOM_SETUP.md` | +12 / −43 | Moves from single-user access to selected hosts or the active roster and distinguishes grants. Disappeared hosts and separate audio still require disposition in the UI. |
| `app.py` | +636 / −441 | Replaces global initialization with app-scoped services and request guards. Manual selection, log read limits, archive pages, revision-checked edits and scoped exports are visible at the route boundary. Service startup and terminal worker behavior must also be tested below Flask. |
| `archive_store.py` | +413 / −0 | Introduces scoped archive objects, SHA receipts, per-root inventory, stage states, no-replace publication and retry. Archive work locks are derived from the local database path. A second independent database cannot coordinate those locks. |
| `config_manager.py` | +309 / −244 | Adds schema validation, per-config mutation lock, Fernet migration, field predicates and immutable worker snapshots. Credential and complete-state restore still require matching secrets and environment. |
| `discovery_state.py` | +184 / −0 | Persists per-selector watermarks, aliases, provider file status and retry dispatch times. Failed sweep dates have no independent durable queue. The due-account query starts at individual files. |
| `docs/remediation/ACCESSIBILITY-VALIDATION.md` | +35 / −0 | Provides manual AT workflows and records local automated runs. Speech/virtual-cursor checks are proposed future work. |
| `docs/remediation/DEPENDENCY-REVIEW.md` | +70 / −0 | Maps old advisories to pins and distinguishes test-only dependencies and system FFmpeg. Its dated release matches cannot establish native decoder or current deployment safety. |
| `docs/remediation/FINDINGS-STATUS.md` | +83 / −0 | All historical IDs have ledger entries. Several claimed fixes pass the named regression but fail their original acceptance criteria in independent checks. |
| `docs/remediation/IMPLEMENTATION-SUMMARY.md` | +74 / −0 | Maps commit sequence to intended invariants and tests. Partial results survive many failures. The sweep and worker-pool counterexamples limit the advertised recovery and isolation. |
| `docs/remediation/MIGRATION-GUIDE.md` | +14 / −0 | Prescribes paired keys/config, independent archive, quiescence, backups, one process on one host and external staging identities. Fresh service startup can dispatch immediately if its clock is enabled. |
| `docs/remediation/PRODUCTION-VALIDATION.md` | +75 / −0 | Requires independent roster and interval comparison beyond file counts. This matters because a comparator with two empty inventories cannot establish complete host discovery. |
| `docs/remediation/RELEASE-NOTES.md` | +12 / −0 | Summarizes corrected paths for operators. Recovery statements should be qualified by failed historical dates, pending roster changes and the actual supported recording classes. |
| `docs/remediation/REMAINING-RISKS.md` | +14 / −0 | Acknowledges host selection, retention bounds, filesystem semantics, decoder error concealment, optional attendance and human AT. An explicitly failed in-bounds sweep can be silently dropped, a narrower and material residual defect. |
| `docs/remediation/ROLLBACK-GUIDE.md` | +10 / −0 | Preserves pre/post-upgrade evidence and directs operators to matching old code, paths, credentials and state. Old code retains its original data-preservation defects even after rollback. |
| `docs/remediation/TEST-RESULTS.md` | +71 / −0 | Distinguishes historical characterization, locked-environment tests, automated browser coverage and unexecuted external gates. Its score is an assessment and must be recomputed control by control. |
| `file_manager.py` | +130 / −145 | Replaces size/metadata heuristics with box parsing, full first-audio-stream decoding, positive output time and a bounded subprocess. Container usability, source completeness and target filesystem persistence are distinct checks. |
| `log_storage.py` | +73 / −0 | Adds directory/file checks for service-owned logs, guarded opens and rotation. Rotate/read/write behavior must be judged at the real storage and permission boundary. |
| `package-lock.json` | +71 / −0 | Pins the browser test dependency graph. The Chromium binary and its OS libraries are outside this graph. |
| `package.json` | +11 / −0 | Defines the Playwright/axe browser command. It is a development fixture without the deployment service and AT stack. |
| `requirements-dev.txt` | +3 / −0 | Includes runtime pins plus HTML parsing dependencies used by tests. Advisory/installation results depend on the environment actually resolved. |
| `requirements.txt` | +32 / −8 | Replaces broad ranges with installed-graph pins and the Waitress/locking dependencies. FFmpeg and the runtime interpreter remain externally supplied. |
| `runtime_secrets.py` | +97 / −0 | Adds owner/bootstrap, signing and encryption key creation and validation. A restored config can be unreadable when its key or process-level override differs. |
| `scheduler.py` | +577 / −583 | Moves old daily discovery into per-account/per-host work, four bounded account threads, stable IDs and durable outcomes. Listing, media publication and attendance share workers and provider pagination time. |
| `service.py` | +113 / −0 | Creates the loopback Waitress server, loads the named state environment, owns clock lifecycle and exposes operator commands. An isolated launch must repoint both credentials and archive paths before the first possible tick. |
| `services/zoom-archival.plist` | +11 / −21 | Uses a named macOS service identity, restrictive umask and private state arguments. Requires precreated directories and a validated FFmpeg PATH. |
| `services/zoom-archival.service` | +10 / −7 | Uses a named Linux identity, private StateDirectory, umask and finite stop grace. Linux supervisor behavior on an active transfer remains an external acceptance item. |
| `static/css/style.css` | +56 / −119 | Replaces framework styling with local CSS and visible/compact controls. Browser scan and layout tests address selected states; magnification and high-contrast workflows still require users. |
| `static/js/accounts.js` | +227 / −0 | Manages dialog focus, coverage fields, account test results and updates. Native dialog accessibility and asynchronous busy/failure announcements depend on actual browser/AT behavior. |
| `static/js/app.js` | +45 / −90 | Centralizes authenticated fetch, CSRF handling and persistent status/error messaging. Session expiry and retained form state require cross-tab workflow evidence. |
| `static/js/auth.js` | +21 / −0 | Enhances HTML forms with confirmation and validation feedback. A browser-driven success check and spoken error correction cover different outcomes. |
| `static/js/jobs.js` | +160 / −0 | Tracks named jobs, posted account IDs, polling and error details. Correctly rendered success can still be false when the worker excludes pending host/date work. |
| `static/js/logs.js` | +42 / −0 | Adds rotation, errors-only filtering, bounded older pages and conditional refresh. Byte cursor and version boundaries are external to this JS and must agree with the route. |
| `static/js/settings.js` | +56 / −0 | Sends field revision tokens, path-test results and validated edits. Disk/retention effects occur server-side after validation. |
| `static/js/stats.js` | +76 / −0 | Links export scope to date/account controls and renders local chart/table views. Stats use meeting dates. Segment day lookup is not supplied by this change. |
| `stats_collector.py` | +17 / −6 | Scopes and caches attendance fetches by account and occurrence. A complete-looking partial page can freeze a snapshot. DISC-08 places optional work across the four-account scheduling boundary. |
| `stats_manager.py` | +467 / −397 | Rebuilds legacy tables, stores account-scoped rows, performs short transactions and groups at meeting level. The file field called recording_start receives meeting start, which is material for ARC-11. |
| `templates/_job_status.html` | +8 / −0 | Adds live progress and persistent details. Its correctness depends on the underlying job outcome, accessible refresh and AT behavior. |
| `templates/accounts.html` | +54 / −330 | Moves editable data to forms and data attributes, delegates dialog actions and labels the host selection. Active population and hidden pending items require live operational checks. |
| `templates/archive.html` | +14 / −0 | Adds indexed paging for tracked and unidentified files. Shows segment date and last verification time but no precise segment-start timestamp, host coverage ledger or date search. |
| `templates/base.html` | +23 / −86 | Centralizes language, skip link, navigation, logout and status regions. Browser-visible focus and low-vision behavior require inspection beyond static tags. |
| `templates/dashboard.html` | +17 / −188 | Displays clock health, material archive inventory and job status. A recent successful retry/single-date job cannot certify all configured accounts. |
| `templates/login.html` | +8 / −65 | Uses a native labeled form with retained error text. Speech and password-manager interactions require real users/browser combinations. |
| `templates/logs.html` | +12 / −106 | Provides date, rotation, previous segment, filter and download controls. Large-file/rotation tests matter more than a short rendered sample. |
| `templates/manual_run.html` | +13 / −271 | Names UTC meeting-date, full history and reconciliation options. Selection posts account IDs, and page status follows the accepted job. |
| `templates/settings.html` | +29 / −142 | Exposes schedule zone, recent overlap, horizon and retention fields. Configuring a horizon does not preserve an in-horizon failed date as the horizon moves. |
| `templates/setup.html` | +12 / −80 | Requires owner code and passphrase with native controls. First-run access and recovery depend on the operator’s service identity and stored keys. |
| `templates/stats.html` | +21 / −454 | Splits global/all-time from filtered metrics and names the alternative tables/exports. These are meeting-level reports. |
| `tests/browser/check.cjs` | +257 / −0 | Exercises 13 page/dialog states, keyboard interactions and rendered content with Chromium and axe. Some provider and job responses are intercepted, and no screen reader runs. |
| `tests/browser/fixture.py` | +74 / −0 | Uses Flask routes, temporary state, an ephemeral local port and synthetic settings. Mocks job and clock methods and forbids real Zoom HTTP. |
| `tests/fixtures/legacy_schema.sql` | +42 / −0 | Captures one old database schema. It cannot represent every installed variant or storage failure during recovery. |
| `tests/test_archive.py` | +173 / −0 | Checks real publication, byte survival and retry through transfer/DB boundaries on disposable bytes. Scope is a single state database. |
| `tests/test_archive_recovery.py` | +204 / −0 | Covers child-process exit, conflict, lost mounts and several recovery branches. A supplied local filesystem is different from target NAS crash durability. |
| `tests/test_archive_transfer.py` | +76 / −0 | Checks an exclusively created stage, origin/redirect, rate response and descriptor ownership using synthetic transport. Real address/grant compatibility remains external. |
| `tests/test_archive_worker.py` | +106 / −0 | Runs the handoff from worker to archive and checks counters and bytes. Its fixed input does not exercise delayed pages or missing hosts. |
| `tests/test_attendance.py` | +24 / −0 | Checks that an explicit exception stays retryable and an empty completed snapshot is cached. No contradictory page metadata is introduced. |
| `tests/test_configuration.py` | +137 / −0 | Exercises threads and spawned writers, key generation, wrong keys, duplicate account names and preservation on failed writes. A paired, end-to-end external backup remains necessary. |
| `tests/test_inventory_view.py` | +31 / −0 | Parses an unscanned and scanned dashboard and requires a real timestamp. It does not demonstrate physically accurate storage at the next poll. |
| `tests/test_service.py` | +68 / −0 | Inspects unit declarations, installation key stability and simulated Waitress lifecycle. These are useful contract checks before native acceptance. |
| `tests/test_service_http.py` | +87 / −0 | Starts and stops a disposable loopback service and checks its scheduler lock is released. No actual systemd or launchd unit is started. |
| `tests/test_staging_manifest.py` | +50 / −0 | Checks real generated media, a missing identity and an invalid byte stream. The supplied source manifest is synthetic and cannot validate host completeness. |
| `tests/test_statistics.py` | +168 / −0 | Tests lifetime/filtered aggregates and repeatable schema work, complete snapshots and reader isolation. The original segment timestamp is absent even if these pass. |
| `tests/test_upgrade.py` | +109 / −0 | Compares copied config, database and archive bytes after a synthetic upgrade and backup restore. It does not start a functional old service after rollback. |
| `tests/test_web.py` | +413 / −0 | Uses Flask test-client routes to check forms, selection, scoped exports and rotation. Browser focus, speech and actual worker discovery require different evidence. |
| `tests/test_worker_discovery.py` | +421 / −0 | Uses mocked ZoomClient feeds with real jobs, SQLite and AAC. Retained processing IDs and outages are covered. No expiring continuation during media, failed historical floor date or departed-roster queue is exercised. |
| `tests/test_worker_runtime.py` | +186 / −0 | Tests clock pause/start, OS exclusion, dead owner and calendar. Executor failure replaces _submit in full, so it cannot catch day consumption after save. |
| `tests/test_worker_transport.py` | +57 / −0 | Uses response/clock mocks to verify errors, token renewal, scope messaging and a requested 120-second sleep. It cannot show that a discovery-only cooldown schedules new work. |
| `tools/check_dependencies.py` | +38 / −0 | Queries per-release PyPI metadata for exact pins. It does not compare installed files or query FFmpeg, OS packages or the browser binary. |
| `tools/compare_staging_manifest.py` | +159 / −0 | Reads an immutable backup and compares identity, digest and decoded samples, exposing private HMACs in the report. Its result is conditional on a complete, independently prepared manifest and successful run flag. |
| `worker_runtime.py` | +450 / −0 | Introduces clock/run OS locks, durable run rows and scheduled dates. Lock ownership is derived from SQLite path. A day is committed before thread start, and a due run spanning midnight can disappear. |
| `zoom_api.py` | +280 / −325 | Implements roster, recording and attendance pagination, occurrence encoding and scoped media transfer. Page parsing, detail-expansion policy and separate audio classes define the actual archive coverage. |
| `zoom_transport.py` | +171 / −0 | Adds S2S grant handling, renewal, tenant cluster and response-specific delays. Failure before file discovery requires an explicit retryable discovery record outside transport. |

## Preserved original audit material

The 29 files below are the original reference set. The 10 remediation documents are enumerated individually in the patch table. The original evidence JSON files overlap the normalized original inventory and were not added together as independent findings. Audit scripts were inspected as evidence for the original behaviors. They were not rerun as if they were a post-remediation acceptance suite.

| Original path | How it informed the independent review |
|---|---|
| `docs/audit/ACCESSIBILITY-REVIEW.md` | Original keyboard, live feedback, focus and contrast criteria distinguish DOM checks from spoken outcomes. |
| `docs/audit/ARCHITECTURE.md` | The audited object includes uncommitted application modules later frozen by 39231d0. Reviewing only its parent omits the SQLite analytics layer. |
| `docs/audit/CODE-REVIEW.md` | Used the severity definitions and confirmed IDs, including the missing UI-08 identifier in the upstream numbering. |
| `docs/audit/COVERAGE-CHECKLIST.md` | Separates smoke testing, characterization, source review and deployment-only evidence. Preserved that separation in independent outcomes. |
| `docs/audit/evidence/access.json` | Eight original UI findings and acceptance criteria; UI-08 is absent from the source inventory. |
| `docs/audit/evidence/browser-observations.json` | 24 original browser observations and dialog/action records; these describe the old views only. |
| `docs/audit/evidence/dependency-advisories.json` | Dated machine inventory of historical environments and per-release matches. Kept separate from a fresh audit. |
| `docs/audit/evidence/enhancements.json` | Four optional items. Excluded these from confirmed finding counts. |
| `docs/audit/evidence/fresh-environment.txt` | 32 historical pinned distributions. They describe the fresh baseline environment and differ from the remedial deployment graph. |
| `docs/audit/evidence/operations.json` | Thirteen operational/DB/config/QA/IO entries, including a suspected descriptor issue that is outside the 48. |
| `docs/audit/evidence/performance.json` | Three bottlenecks with measurable criteria for dashboard scans, optional attendance and log reads. |
| `docs/audit/evidence/recordings.json` | Thirteen ARC entries. Reused the stated acceptance conditions for retained files, quiet months, partial pages and both UTC instants. |
| `docs/audit/evidence/security.json` | Twelve original SEC/DEP entries. Used their original scopes and external boundaries. |
| `docs/audit/EXECUTIVE-SUMMARY.md` | Supplies the four-control scale, 13 weights and 27.375 original unrounded total. Release-blocker logic applies independently of score. |
| `docs/audit/FINDINGS.json` | Authority for 48 confirmed IDs, the extra suspected IO-01 and four enhancement entries. Entries may appear in more than one evidence family. |
| `docs/audit/FUTURE-ENHANCEMENTS.md` | Archive search, notifications, storage forecasting and parallelism are optional unless a narrower original acceptance criterion requires a behavior. |
| `docs/audit/PERFORMANCE-REVIEW.md` | One-byte fixture metadata walks, simulated API call counts and bounded logs describe three different costs. They do not predict real archive readback or decoding throughput. |
| `docs/audit/RECORDING-RELIABILITY.md` | Tracks original data-loss/omission paths and identifies the discovery, file, database and operator boundaries for this audit. |
| `docs/audit/REMEDIATION-PLAN.md` | Its gates require file/interval accountability, recovery, native storage, accessible outcomes and independent staging. A successful happy-path run is insufficient. |
| `docs/audit/SECURITY-REVIEW.md` | Separates original secret, network, CSV, file and dependency risks. Historical reachability and inventory evidence is not present-day host security approval. |
| `docs/audit/TEST-RESULTS.md` | The historical tests explicitly characterize old defects. Their pass counts cannot be counted as corrected-build regressions. |
| `docs/audit/tests/accessibility.py` | Historical structural assertions against copied original templates. Kept as baseline characterization. |
| `docs/audit/tests/advisory_inventory.py` | Queries public advisory information and alias collisions for original release pins; it is not the deployment environment inventory. |
| `docs/audit/tests/browser_probe.cjs` | Historical browser observations captured page and dialog states. Not a substitute for new markup/browser execution. |
| `docs/audit/tests/dashboard-behavior.cjs` | Models original dashboard state transitions with fixture inputs; the new job scripts and status API are substantially different. |
| `docs/audit/tests/dependency_history.py` | Historical dependency/history scan. A prior count of matches is not evidence that a current binary is safe. |
| `docs/audit/tests/operations.py` | Original synthetic run and config adversarial cases establish failures on the old fixture. Reviewed its expectations rather than interpreting old tests as current pass requirements. |
| `docs/audit/tests/performance.py` | Baseline timings and call counts are fixture-specific. The independent five-account check tests an unmeasured boundary in the new pool. |
| `docs/audit/tests/recording_probes.py` | Assertions describe old API/archival behavior, including deliberately broken states. Kept distinct from post-remediation executable checks. |
