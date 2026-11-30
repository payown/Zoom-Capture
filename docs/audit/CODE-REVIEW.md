# Technical findings

**Read the P0 findings before scheduling a backfill.** Increasing the number of hosts or dates processed increases the chance that two eligible files compete for an existing path. The safe order is to establish a restorable baseline, protect the existing archive, then broaden discovery. [Remediation plan](REMEDIATION-PLAN.md)

The audit examined all 36 Flask route declarations, seven Python modules, nine templates including the base layout, two static assets, service definitions, the package graph and repository history. Findings below apply to the recorded local working tree. Source locations are checkout-relative. User and operational effects are separated when the distinction changes what an administrator can observe. [Architecture](ARCHITECTURE.md) · [Coverage](COVERAGE-CHECKLIST.md) · [Tests](TEST-RESULTS.md)

## Classification

P0 denotes credible severe data loss, systemic omission or compromise. P1 denotes significant functional, reliability, security or accessibility harm. P2 denotes a material operational, portability, reporting or usability issue. P3 denotes localized low-impact work. Severity describes consequences under the stated conditions; confidence describes the evidence. Static review does not establish that an actual account, recording or service was affected. Suspected issues are excluded from confirmed totals. [Structured findings](FINDINGS.json) · [Optional enhancements](FUTURE-ENHANCEMENTS.md)

| Severity | Confirmed |
|---|---:|
| P0 | 5 |
| P1 | 20 |
| P2 | 23 |
| P3 | 0 |

1 suspected finding(s) are reported separately below.

## P0 · Critical

### ARC-01 · Account archive discovery addresses one user and uses an unsupported S2S alias

**P0 · Recording capture · High confidence · Confirmed through source inspection.**

**Source** — zoom_api.py:187-195,332-342 · app.py:388-408 · README.md:14-20 · ZOOM_SETUP.md:30-40.

Both connection testing and archive listing address me. The token grant is account-level, while the recording operation lists a single user's files. No host roster is queried.

**Evidence** — Request capture showed a profile call to /users/me and both pagination requests to /users/me/recordings. The official S2S guidance requires an explicit user identifier on a user route. The code never tests the recording operation during connection testing.

**Conditions and effects** — Account has multiple recording hosts, or Zoom enforces the documented S2S user-path contract. Other hosts' recordings can be invisible, or discovery can fail altogether. A successful token grant or profile response provides no count of covered hosts. Actual tenant behavior is unverified.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md. Compare the captured request paths with Zoom’s S2S contract. No tenant response was tested. Related cases or evidence: test_profile_and_two_recording_pages.

**Repair** — For standard accounts, enumerate authorized hosts with the paginated users API and list recordings for each explicit host. Use a scoped recording probe for setup and record per-host coverage. Validate with an authorized two-host acceptance account. An explicit configured roster can bound access for a deliberately restricted installation. Evaluate the primary/subaccount API only for verified eligible tenants.

**Implementation and regression gate** — High complexity. An incomplete host enumeration, status filter, or scope mismatch simply moves the blind spot. Preserve existing account mappings. Two distinct hosts on one account both appear in the archive inventory and failures identify which discovery scope or host was unavailable.

[developers.zoom.us · using-zoom-apis](https://developers.zoom.us/docs/api/using-zoom-apis/) · [developers.zoom.us · users](https://developers.zoom.us/docs/api/users/) · [developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [developers.zoom.us · ma](https://developers.zoom.us/docs/api/ma/) · [developers.zoom.us · ma](https://developers.zoom.us/docs/api/meetings/ma/) · [developers.zoom.us · oauth-scopes-overview](https://developers.zoom.us/docs/internal-apps/oauth-scopes-overview/)

### ARC-02 · Daily discovery advances past delayed, failed and offline dates

**P0 · Recording capture · High confidence · Confirmed through testing.**

**Source** — scheduler.py:200-207,243-265,317-321,419-454 · stats_manager.py:16-33,130-185.

Each timed run requests only the previous host-local calendar date. Neither job restart nor discovery consults a durable checkpoint or queue.

**Evidence** — A leap-day recording appeared after the original run. On March 2 and after four more missed scheduled runs, only March 1 and March 6 were queried. No bytes arrived until an explicit leap-day rerun. Re-enabling an account had the same one-day behavior.

**Conditions and effects** — Cloud processing finishes after a date's only scheduled poll, or the instance/account was unavailable during the poll. A recording or late sibling may disappear from the cloud before anyone notices its absence. Several successful runs can follow a gap. The database cannot name a recording never returned by discovery.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_late_file_and_extended_outage_not_revisited · test_disabled_account_skipped_then_enabled_without_backfill.

**Repair** — Persist per-host completed query intervals, revisit a rolling window for late files, record file states and retry due work independently of discovery. Periodically reconcile available history against the archive, bounded by an explicit retention horizon. Event notifications can lower latency. Preserve polling for recovery from undelivered events and periods offline.

**Implementation and regression gate** — High complexity. Overlapping windows re-expose naming collisions and can exceed rate budgets until stable identity and reservations are in place. A delayed file, late sibling, account outage and multi-day process outage all archive without a manual date selection while Zoom still retains the files.

[support.zoom.com · article?id=zm_kb&sysparm_article=KB0062627](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0062627) · [developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/)

### ARC-03 · Different recording IDs share one destination and can be skipped or overwritten

**P0 · Recording capture · High confidence · Confirmed through testing.**

**Source** — file_manager.py:36-78 · scheduler.py:323-366,372-405 · zoom_api.py:266-276 · stats_manager.py:168-185.

A destination consists of account display name, meeting date and sanitized topic. Equal sizes cause an unverified skip. Different sizes lead to replacement. File and meeting IDs are absent from the path.

**Evidence** — Two segments of the same meeting yielded one download and one skip. Two recurring instances with different file IDs and sizes yielded two successes and two DB flags but only the second file remained. A same-sized file of arbitrary bytes also counted as a skip.

**Conditions and effects** — Distinct files map to the same date/account/topic, including normalized spaces, punctuation, case on case-insensitive volumes, truncation, or repeated meeting titles. Unique conversations or segments can be missing even though the job reports success. Multiple successful ledger entries can point to the same physical file. Historical ownership can be ambiguous.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_two_segments_equal_size_silently_skip · test_recurring_instances_different_sizes_overwrite · test_existing_same_size_invalid_bytes_skipped · test_filename_boundaries.

**Repair** — Reserve a unique destination per stable recording identity in a transaction. Keep an unused readable legacy path for the first owner, then use a deterministic ID suffix for conflicts. Verify ownership and integrity before treating existing content as archived. New recordings could use an immutable ID-based layout while retaining old paths and a read-only legacy index.

**Implementation and regression gate** — High complexity. Never infer a legacy owner's ID solely from date, topic or size. Serialize concurrent claims and preserve Unicode display names. Every distinct ID has a distinct verified archive object, repeat runs change no verified bytes, and all ambiguous legacy files remain intact.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [docs.python.org · os.html#os.replace](https://docs.python.org/3/library/os.html#os.replace)

### ARC-04 · Failed downloads delete a pre-existing recording

**P0 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:249-288 · scheduler.py:372-395,408-417 · file_manager.py:117-123.

The media client stages data but publishes before validation. On a retryable exception the scheduler deletes the final path, including any older file that the client never touched.

**Evidence** — After a valid fixture was archived, a colliding download hit a connection error before receiving data. The previous file disappeared. Returning HTML as a new payload first replaced and then deleted the previous file. The first ID retained its downloaded flag.

**Conditions and effects** — An existing destination differs from incoming expected size and the new transfer or validation fails. A previously working local copy can be destroyed, including the last available copy after cloud retention. Retries erase forensic evidence and leave stale completion records.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_network_failure_deletes_prior_file · test_html_after_valid_file_removes_predecessor · test_permissions_and_disk_full.

**Repair** — Keep ownership of the private stage through validation. On failure remove only that stage. Publish a verified candidate to an exclusively allocated destination without clobbering an unrelated file; commit the ledger afterward. If a verified replacement is explicitly requested in a later repair workflow, retain and verify the predecessor until an atomic swap and confirmation succeed.

**Implementation and regression gate** — Medium complexity. A check-then-replace sequence is still racy across processes. Handle failure between publish and database commit. An existing verified file is byte-identical after HTTP, ENOSPC, permission and validation failures or competing writers.

[docs.python.org · os.html#os.replace](https://docs.python.org/3/library/os.html#os.replace) · [requests.readthedocs.io · quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/)

### SEC-01 · Service templates accept a publicly known session signing key

**P0 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — app.py:30-39,131-142 · services/zoom-archival.service:12-15 · services/zoom-archival.plist:22-30.

The signing-key guard recognizes an empty value and one unrelated sample string. Both distributed service templates set a different fixed sample.

**Evidence** — Compare the template values with the initialization guard and the boolean authenticated flag checked in the signed Flask session. Environment settings also take precedence over dotenv defaults.

**Conditions and effects** — A service template is installed without replacing its placeholder, and another party can reach the dashboard. The dashboard password provides no reliable boundary under this condition. All connected accounts and confidential reporting share one administrator identity. Treat such an installation as having no trustworthy session identity until its key is replaced and sessions invalidated. No deployed key was examined.

**Verification** — Static verification only. Compare the template values with the initialization guard and the boolean authenticated flag checked in the signed Flask session. Environment settings also take precedence over dotenv defaults. Related cases or evidence: SEC-01-REVIEW (executed source inspection) · SEC-01-REG (proposed acceptance regression).

**Repair** — Generate or provision a private persistent key out of band. Reject all placeholders, short/invalid keys and missing production keys at startup. Remove literal key assignments from service templates. Use an owner-readable secret file or OS service credential store.

**Implementation and regression gate** — Low complexity. Rotating the key signs out current administrators. Service startup should point to precise setup instructions. Key validator rejects every shipped template and accepts a generated key. Existing sessions become invalid on rotation. No secret appears in service metadata or logs.

[flask.palletsprojects.com · web-security](https://flask.palletsprojects.com/en/stable/web-security/)

## P1 · High

### ARC-05 · A recording with no decodable audio can be reported and indexed as complete

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:259-276 · scheduler.py:378-405 · file_manager.py:80-115.

The size check only logs a warning. Nonempty MP4 metadata that Mutagen can parse satisfies validation even when the media payload is missing.

**Evidence** — A synthetic AAC fast-start M4A had its entire mdat atom removed. The advertised size remained the full file size. The job reported success and one download, the database recorded completion, and FFmpeg emitted zero PCM bytes. The intact control emitted audio.

**Conditions and effects** — A response ends successfully at an invalid boundary or contains parseable metadata without corresponding media. Clean transport framing alone cannot detect a wrong response body. An apparently archived recording can be unplayable. Later runs trust the completion flag and may never retrieve a good copy.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_metadata_only_file_reported_downloaded · test_valid_download_repeat_and_restart · test_invalid_media_after_promotion_and_same_size_restart.

**Repair** — Validate reliable positive expected bytes before publish. Confirm that an audio track has samples within the staged media extents and playable content. Record measured size and a local digest. Reject invalid candidates and keep them retryable. Use decoding targeted to unknown-size, suspect or high-value files; evaluate full decoding cost. Content type and a local hash alone cannot prove authenticity or completeness.

**Implementation and regression gate** — Medium complexity. Upstream size changes or content transformations need an explicit discrepancy state. Duration is approximate, especially for segments. A zero-packet, truncated, HTML, JSON, empty or known-size-mismatched candidate never increments successful downloads; a valid file passes and remains readable after restart.

[mutagen.readthedocs.io · mp4.html](https://mutagen.readthedocs.io/en/latest/api/mp4.html) · [developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [requests.readthedocs.io · quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/)

### ARC-06 · Download flags suppress recovery when the archive file is absent

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — scheduler.py:333-344 · stats_manager.py:168-185 · config_manager.py:258-265.

The DB and legacy branches check recording ID completion without verifying the indexed path, archive root or file size. Missing files are indistinguishable from valid archives.

**Evidence** — After an ordinary successful download, deleting the synthetic file led to a successful skip. Selecting a new empty archive root also yielded a skip and no file in the new root.

**Conditions and effects** — A file is removed, mount changes, archive-root selection changes or an earlier collision invalidates the index. The archive can lack a recording while every subsequent run treats it as present. Moving or restoring an archive requires external reconciliation; re-downloading to another root implicitly may be undesirable.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_missing_file_and_changed_archive_root_still_skipped · test_valid_download_repeat_and_restart.

**Repair** — Track stable archive-root identity, validated path, size and verification timestamp. Distinguish unavailable storage from missing files. Reconcile known objects and show repair choices for moved roots. A deliberate multi-root archive can continue recognizing old locations if verified online. Provide a read-only inventory with ambiguous/missing states before any repair.

**Implementation and regression gate** — Medium complexity. An unmounted share must not trigger writes into the local mountpoint or a mass download. Respect intentional moves and rename aliases. Lost or inaccessible local content produces an actionable status; a moved, verified file can be re-associated without renaming it or downloading it again.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [docs.python.org · os.html#os.replace](https://docs.python.org/3/library/os.html#os.replace)

### ARC-07 · Download All stops after two empty months even if older recordings remain

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — scheduler.py:243-246,285-301,480-525 · templates/manual_run.html:44-54.

Manual all-history mode stops after two consecutive months without meetings and has a fixed 120-month ceiling. A partial current month counts toward the two.

**Evidence** — On March 1 the mock provider held a January recording. The manual all-history run queried March 1 and leap-year February, stopped and reported zero downloads with success.

**Conditions and effects** — The host has seasonal use, is a new account here, or has a long gap in the cloud inventory. The advertised full backfill can omit older audio. Manual recovery offers false assurance when the oldest date reached is unknown to the administrator.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_all_stops_before_sparse_older_month · test_late_file_and_extended_outage_not_revisited.

**Repair** — Require an explicit lower date or verified retention boundary and query every month to it. Persist progress and mark any unscanned portion as such. Provide an inexpensive recent scan mode whose label accurately states its stopping rule.

**Implementation and regression gate** — Medium complexity. An unlimited first backfill can exhaust quotas; chunk work and resume it. A January recording is recovered through two empty months. The interface identifies the exact verified date span and incomplete intervals.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [developers.zoom.us · pagination](https://developers.zoom.us/docs/api/pagination/)

### ARC-08 · Malformed or partial discovery responses can discard work or report an empty success

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:175-201 · scheduler.py:258-283,317-331,358-376,442-449 · stats_manager.py:144-147,168-176.

Missing meetings defaults to an empty page, missing IDs collapse to one empty session key, and absent URLs raise an unhandled per-file ValueError. A late page failure discards prior page results for archival. A repeated nonempty continuation token has no cycle guard.

**Evidence** — A success body reporting 12 total records without meetings was accepted as empty. Invalid JSON failed the account. A missing URL before a valid sibling prevented all media GETs. Two ID-less items produced one success, one skip and no durable completed ID. A failed page two prevented page one's item from downloading.

**Conditions and effects** — Provider returns an incomplete object, unexpected schema, expired page token or omitted locator. These are injected fault conditions, not evidence about live response frequency. One malformed item can hide unrelated recordings or produce impossible success counts. Operators cannot reliably distinguish an empty interval from an unusable response, or resume at the last known good page.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_empty_body_is_success_but_malformed_json_is_error · test_missing_url_prevents_following_ready_sibling · test_missing_ids_are_collapsed_and_not_persisted · test_page_two_failure_discards_page_one.

**Repair** — Validate page shape and required fields. Persist discovered valid items page by page, isolate malformed items, detect token cycles/count inconsistencies, and checkpoint only fully enumerated windows. Re-list a rejected page safely with idempotent ingestion. Retain raw schema diagnostics in redacted form without personal data. Retry with a fresh date-range request if the continuation has expired.

**Implementation and regression gate** — Medium complexity. A live collection may change while paging; treat count mismatch as an incomplete inventory and reconcile before alleging loss. No incomplete page marks an interval complete; a malformed file does not suppress a valid sibling; absent IDs cannot produce completed entries.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [developers.zoom.us · pagination](https://developers.zoom.us/docs/api/pagination/)

### ARC-09 · Media retries repeat stale URLs or credentials and disregard provider backoff

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:63-95,119-151,250-275 · scheduler.py:368-376,408-428.

JSON API calls refresh after 401 and retry on 429/5xx. Media GETs use a separate code path; outer retries reuse the same locator with fixed waits. Discovery caps numeric Retry-After at 60 seconds, even when the provider specifies longer.

**Evidence** — Three media 401 responses produced three GETs against one URL and only one token request and listing. The JSON retry test received Retry-After 120 and slept 60. The interrupted stream, quota exhaustion and ENOSPC cases all ended without durable retry state.

**Conditions and effects** — A locator goes stale, a token is invalidated before its cached expiry, or a tenant rate limit outlasts the in-process attempts. Recoverable recordings can be abandoned until a manual rerun. Identical requests consume quota and delay later accounts. Repeated permanent 403/404 media errors add no useful information.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_expired_link_reuses_url_and_cached_token · test_exhausted_rate_limit · test_transient_and_permanent_list_errors · test_interrupted_stream_cleans_stage.

**Repair** — Classify failures by operation. Refresh a 401 token once, re-list for a stale locator, honor Retry-After, durably schedule retries and record the final response class. Distinguish unavailable content from authorization failure. Keep the memory-only 100-second token renewal margin. Back off by host/account with a retry budget to avoid blocking independent tenants.

**Implementation and regression gate** — Medium complexity. Do not repeatedly mint tokens or assume every 404 means permanent deletion. Avoid caching media URLs as identity. A stale credential or locator can recover using fresh data, retry scheduling respects a 120-second server delay, and unrecoverable files are visible by identity.

[developers.zoom.us · using-zoom-apis](https://developers.zoom.us/docs/api/using-zoom-apis/) · [developers.zoom.us · rate-limits](https://developers.zoom.us/docs/api/rate-limits/) · [requests.readthedocs.io · quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/)

### ARC-13 · Abrupt termination leaves stages and can bypass validation on restart

**P1 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:249-288 · scheduler.py:356-386 · file_manager.py:71-101.

The stage is cleaned only when Python catches a normal exception. Publishing before validation opens a crash interval where the next run's size-only skip bypasses validation entirely.

**Evidence** — An isolated child exiting during a staged write left a .tmp file across an ordinary rerun. Injected SystemExit after promotion but before validation left a three-byte JSON file; restart reported a successful matching-size skip with no durable download row.

**Conditions and effects** — Service termination or power interruption during the write, or between promotion, validation and ledger completion. Invalid content may be shown in the archive and never fetched again; repeated crashes can fill storage with orphan files. There is no startup recovery of staged or orphaned objects or safe way to decide which interrupted stage belongs to a live owner.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_abrupt_exit_leaves_unowned_stage_after_restart · test_invalid_media_after_promotion_and_same_size_restart · test_interrupted_stream_cleans_stage.

**Repair** — Store operation ownership and a recoverable state; validate before publish. Reconcile crash windows after obtaining an exclusive lease; remove only recognized, expired private stages after checking ownership. Quarantine ambiguous legacy orphans for review. Consider fsync staging and parent directory where required by the qualified storage durability policy.

**Implementation and regression gate** — Medium complexity. Automated cleanup must respect concurrent workers, slow shares and pre-existing archives. Filesystem rename durability varies. Forced stops at write, validate, publish and commit converge to one verified object or a visible pending retry and never delete earlier verified bytes.

[docs.python.org · os.html#os.replace](https://docs.python.org/3/library/os.html#os.replace) · [mutagen.readthedocs.io · mp4.html](https://mutagen.readthedocs.io/en/latest/api/mp4.html)

### CFG-01 · Concurrent settings and account edits can erase each other

**P1 · Configuration · High confidence · Confirmed through testing.**

**Source** — config_manager.py:98-154,166-283 · app.py:327-341 · stats_manager.py:96-124.

Each load and save holds a file lock; business operations release it between snapshot and replacement.

**Evidence** — Two ConfigManager instances both returned success. Exactly one of the new account or the changed schedule survived. A forced replace failure separately preserved old bytes.

**Conditions and effects** — A configuration edit overlaps another edit, startup migration or a job’s timestamp update. A newly configured account or changed credential/settings can disappear. The next job uses stale configuration with no conflict notification.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_03_lost_update_two_separately_locked_writers and test_02_failed_config_replace_keeps_prior_bytes. Related cases or evidence: test_03_lost_update_two_separately_locked_writers · test_02_failed_config_replace_keeps_prior_bytes.

**Repair** — Hold the same interprocess lock from read through validation, mutation and replacement. Include duplicate checks and first-time initialization in the transaction. Versioned compare-and-swap can provide explicit conflicts to UI callers.

**Implementation and regression gate** — Medium complexity. Nested lock use, decryption or a stale saved snapshot can reintroduce loss. Parallel writers in threads and processes preserve unrelated changes and generate visible conflicts for incompatible edits.

[py-filelock.readthedocs.io · latest](https://py-filelock.readthedocs.io/en/latest/) · [docs.python.org · os.html#os.replace](https://docs.python.org/3.13/library/os.html#os.replace)

### CFG-02 · Invalid configuration can prevent startup or silently diverge from the active schedule

**P1 · Configuration · High confidence · Confirmed through testing.**

**Source** — config_manager.py:123-153,184-199,233-243 · app.py:433-468,787-792 · scheduler.py:93-105,122-135,609-617.

Loading backfills keys but does not validate root/field types or recover previous settings. An empty run time can be persisted. The reschedule wrapper absorbs failures.

**Evidence** — Empty/malformed JSON and a null accounts field raise. An empty time made scheduler start raise. A forced reschedule failure returned normally with the old job. A valid active time update worked.

**Conditions and effects** — Damaged or legacy config, invalid client payload or scheduler error while saving settings. Configuration or web startup can fail, or the indicated run time may never take effect. A supervisor can restart a failing service indefinitely. No last-known-good recovery or effective-time signal.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_04_malformed_json_and_schema and test_14_invalid_settings_and_clock_change and test_13_browser_to_scheduler_workflow. Related cases or evidence: test_04_malformed_json_and_schema · test_14_invalid_settings_and_clock_change · test_13_browser_to_scheduler_workflow.

**Repair** — Validate a versioned config at read and mutation boundaries, retain a restricted verified backup and report a typed startup/schedule error. Confirm effective schedule before acknowledging a change. Allow read-only diagnostic startup with an explicit recovery command.

**Implementation and regression gate** — Medium complexity. An over-strict schema could reject legitimate old fields or silently reset credentials. Valid legacy and unknown fields round-trip. Invalid payloads return field errors and preserve both the old file and active schedule. Corrupt files are preserved for recovery.

[docs.python.org · json.html](https://docs.python.org/3.13/library/json.html) · [apscheduler.readthedocs.io · userguide.html](https://apscheduler.readthedocs.io/en/3.x/userguide.html)

### DB-01 · Startup migration discards unmigrated entries and freezes incomplete metadata

**P1 · Data and analytics · High confidence · Confirmed through testing.**

**Source** — app.py:47-51 · stats_manager.py:91-127,130-174 · config_manager.py:123-134.

Migration counts ignored inserts, skips errors and removes the entire historical list after any apparent success. Later insert-or-ignore never fills missing metadata.

**Evidence** — A good entry plus a malformed entry lost the latter. A pre-existing discovery row plus legacy success counted as migrated but remained undownloaded. A migrated row did not acquire its meeting UUID on rediscovery.

**Conditions and effects** — Upgrade with mixed or overlapping legacy records, interruption/retry, or rediscovery of a migrated ID. Archival history and associations may be lost even though the media remains on disk. Downgrade to the old application only sees the emptied JSON list. Reports can omit migrated files.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_09_migration_drops_unaccepted_legacy_entry and test_10_migration_conflict_and_metadata_never_enriched. Related cases or evidence: test_09_migration_drops_unaccepted_legacy_entry · test_10_migration_conflict_and_metadata_never_enriched.

**Repair** — Back up both stores, version the migration and upsert/verify every row before retiring any legacy record. Keep unresolved entries for review. Support safe reruns and metadata enrichment. Stage an immutable migration manifest and switch readers only after verification.

**Implementation and regression gate** — Medium complexity. Incorrectly merging similar IDs can falsely mark new media archived. Originals survive failures and rollback. Seed conflicts, corrupt entries and repeated imports yield exact accepted, unresolved and verified counts.

[docs.python.org · sqlite3.html](https://docs.python.org/3.13/library/sqlite3.html) · [sqlite.org · wal.html](https://sqlite.org/wal.html)

### DEP-01 · Dependency ranges admit publicly affected builds and cannot reproduce a deployment

**P1 · Dependencies · High confidence · Confirmed through source inspection.**

**Source** — requirements.txt:1-8 · README.md:39-54.

The audit host satisfies direct ranges while carrying affected versions of Requests and urllib3. No tested lock or hashes identify a deployment. The cryptography upper bound excludes all releases from 44 onward.

**Evidence** — Version-specific PyPI and OSV lookups for 56 package/version pairs found 27 distinct package/advisory matches in 10 of 33 host packages, and 19 in 2 of 32 fresh packages (cryptography 43.0.3 and filelock 3.32.7). No metadata or publication-date checks failed. Application reachability differs for each advisory and the production environment was not inspected.

**Conditions and effects** — Reusing an affected environment, or installing the same unpinned requirements at different times. Practical impact depends on vulnerable features and runtime input. Security and runtime behavior vary across otherwise identical deployments. The archive consumes HTTP responses through Requests/urllib3. A clean Windows solve materially changed package versions, and package advisory matches do not establish an incident.

**Verification** — Run python -B docs/audit/tests/advisory_inventory.py using the audited host inventory and saved fresh-environment.txt. Compare evidence/dependency-advisories.json with the upstream affected intervals. No active application requests are required. Related cases or evidence: DEP-01-REVIEW (executed source inspection) · DEP-01-REG (proposed acceptance regression).

**Repair** — Produce tested platform/Python-specific constraints and hashes, rerun a public advisory scan in CI, triage component reachability, and advance targeted security bounds. Verify Fernet compatibility and rollback before changing its cap. Use a versioned deployment image or hashed wheelhouse with reproducible locks per target.

**Implementation and regression gate** — Medium complexity. Newer Python floors and optional dependencies vary. Keep APScheduler on 3.x until ported. Exercise HTTP streaming, rate limits, Fernet recovery and file locking. A clean supported environment resolves to the approved inventory with verified hashes. Each actionable advisory is patched or has a named, time-bound exception and verified exposure analysis.

[pip.pypa.io · repeatable-installs](https://pip.pypa.io/en/stable/topics/repeatable-installs/) · [github.com · GHSA-9hjg-9r4m-mvj7](https://github.com/psf/requests/security/advisories/GHSA-9hjg-9r4m-mvj7) · [github.com · advisories](https://github.com/urllib3/urllib3/security/advisories) · [osv.dev · documentation](https://osv.dev/)

### OPS-01 · A restarted scheduler advertises future jobs that its executor rejects

**P1 · Scheduling, deployment and operations · High confidence · Confirmed through testing.**

**Source** — scheduler.py:78-120,136-144,596-607 · app.py:645-664 · templates/dashboard.html:12-30.

Stop then Start reuses a shut-down thread pool. Status uses a local flag and the trigger’s future timestamp.

**Evidence** — An immediate job fired before Stop. After Start APScheduler logged a submission error, the callback did not fire, and status still returned active with a future time. Observed on 3.11.2 and 3.11.3.

**Conditions and effects** — Administrator uses the dashboard Stop and Start in the same process. Scheduled captures can cease indefinitely while appearing healthy. Schedulers, web checks and process supervisors disagree about health.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_06_scheduler_lifecycle_restart. Related cases or evidence: test_06_scheduler_lifecycle_restart.

**Repair** — Implement pause/resume for a paused schedule or construct a fresh scheduler after shutdown. Persist intended state and last dispatched/completed tick. Surface submission and misfire events. A dedicated supervised single worker can own the scheduler.

**Implementation and regression gate** — Medium complexity. Preserve edits made while paused and avoid duplicate registration on restart. Multiple stop/start cycles each dispatch exactly one due job. An injected executor failure marks scheduler unhealthy.

[apscheduler.readthedocs.io · userguide.html](https://apscheduler.readthedocs.io/en/3.x/userguide.html)

### OPS-02 · Manual and scheduled runs can write concurrently and mask active work

**P1 · Scheduling, deployment and operations · High confidence · Confirmed through testing.**

**Source** — scheduler.py:83-90,146-181,464-473 · app.py:610-634.

Admission checks and the worker’s running flag occupy separate critical sections. Cron calls the worker directly. State and locks belong to one process.

**Evidence** — Two manual requests were admitted before dispatch. A scheduled callable entered while a manual worker waited and reset is_running while the manual worker remained active.

**Conditions and effects** — Two browsers, a manual run crossing cron time, or independent scheduler processes. Runs can target the same artifact and a user may be told work finished early. Run counters, archive paths, database writes and callbacks can interfere.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_05_two_manual_jobs_accepted_before_workers_start and test_17_manual_and_scheduled_overlap_and_midrun_edit. Related cases or evidence: test_05_two_manual_jobs_accepted_before_workers_start · test_17_manual_and_scheduled_overlap_and_midrun_edit.

**Repair** — Atomically claim pending work in a durable store. Deduplicate each archival identity and lease each attempt. Return the committed run ID to its caller. An interprocess singleton gate works as an interim measure with explicit busy feedback.

**Implementation and regression gate** — High complexity. A leaked mutex or stale lease could block recovery. Submit concurrently from two clients and a scheduled tick in two workers. Each identity has one owner, each accepted run a durable terminal state.

[apscheduler.readthedocs.io · userguide.html](https://apscheduler.readthedocs.io/en/3.x/userguide.html) · [docs.python.org · sqlite3.html](https://docs.python.org/3.13/library/sqlite3.html)

### OPS-03 · Success timestamps and logs cannot reconstruct account coverage

**P1 · Scheduling, deployment and operations · High confidence · Confirmed through testing.**

**Source** — scheduler.py:317-321,419-454,463-477,547-594 · config_manager.py:278-284 · templates/accounts.html:39-42 · app.py:555-580.

Empty discoveries bypass the account timestamp; a finished loop updates it after download failures. Completed runs exist chiefly in process memory. The daily log collapses successes to counts and errors to categories.

**Evidence** — A run with zero successful downloads and a failed file updated last_successful_run. A successful empty account stayed at Never. Reconstructing the scheduler erased last_run. Logs contain no durable mapping of run ID, expected identities, result, and attempt.

**Conditions and effects** — Partial account failure, healthy empty account, restart, or a retrospective investigation. An administrator cannot establish when each account was last completely and successfully archived. Distinct events that need a retry, healthy empty results and missing discovery can be confused weeks later.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_13_browser_to_scheduler_workflow and test_16_account_failure_marked_last_success. Related cases or evidence: test_13_browser_to_scheduler_workflow · test_16_account_failure_marked_last_success.

**Repair** — Persist run/account/window outcomes, a last complete and last attempted time, per-file dispositions and redacted actionable reasons. Drive the dashboard and exports from the same records. Write an append-only structured event journal with explicit completion markers.

**Implementation and regression gate** — Medium complexity. Legacy timestamps cannot be upgraded into proof of complete coverage. Zero-result success, partial, failed, skipped and unknown remain distinguishable across restart and can be traced from run to file.

[docs.python.org · sqlite3.html](https://docs.python.org/3.13/library/sqlite3.html) · [docs.python.org · logging.handlers.html](https://docs.python.org/3.13/library/logging.handlers.html)

### OPS-05 · Web process ownership makes unattended deployment fragile

**P1 · Scheduling, deployment and operations · High confidence · Confirmed through source inspection.**

**Source** — app.py:13,47-52,778-794 · scheduler.py:78-116,146-165 · services/zoom-archival.service:5-14 · services/zoom-archival.plist:6-22.

Service templates invoke Flask’s development server. WSGI import creates/migrates data and constructs a process-local scheduler, but only the script entry point starts scheduling. Multiple workers can each receive Start/run commands.

**Evidence** — Flask import in the disposable app presented an idle scheduler; explicit Start dispatched the real scheduled callable. Unit/plist parsing confirmed executable and restart policy. Native service behavior was inspected only.

**Conditions and effects** — Documented service deployment, moving to WSGI, restart during a manual download or multiple workers. The dashboard may be reachable with no scheduled archive, or different sessions may observe different jobs. Restart/KeepAlive checks process liveness, not archival progress. Daemon manual threads have no shutdown drain or durable resumption.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_13_browser_to_scheduler_workflow and test_15_service_definition_syntax. Related cases or evidence: test_13_browser_to_scheduler_workflow · test_15_service_definition_syntax.

**Repair** — Use a production WSGI entry point and exactly one supervised worker; move migrations to controlled startup, coordinate status via the ledger, and implement bounded draining/checkpoints. A supervised single process with explicit ownership is a short-term deployment option.

**Implementation and regression gate** — High complexity. Starting both legacy and new workers would duplicate writes. Native service boots, web restarts, multi-worker requests and TERM during staging leave exactly one owner; a stale heartbeat is visible.

[flask.palletsprojects.com · deploying](https://flask.palletsprojects.com/en/stable/deploying/) · [apscheduler.readthedocs.io · userguide.html](https://apscheduler.readthedocs.io/en/3.x/userguide.html)

### SEC-02 · First-run ownership and dashboard credentials cross a plaintext network boundary

**P1 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — app.py:131-142,180-196,207-227,787-794 · README.md:58-72 · services/zoom-archival.service:6-10 · services/zoom-archival.plist:7-16.

The documented command starts an HTTP listener on every IPv4 interface. Initial administrator setup needs no proof of local ownership. The session cookie does not explicitly require HTTPS.

**Evidence** — Follow setup and login flow from main, check bind address and compare with README’s localhost link. No firewall, TLS listener or proxy configuration is supplied.

**Conditions and effects** — Reachable network interface before setup, or remote administrator login over plaintext HTTP. Local firewall or a private TLS proxy changes exposure. A reachable uninitialized instance can be claimed by its first visitor. Remote plaintext sessions can expose passwords, cookies and newly entered Zoom secrets on the network. Loopback-first startup and pre-enrollment are important before connecting any real accounts. Debugger and reloader are disabled.

**Verification** — Static verification only. Follow setup and login flow from main, check bind address and compare with README’s localhost link. No firewall, TLS listener or proxy configuration is supplied. Related cases or evidence: SEC-02-REVIEW (executed source inspection) · SEC-02-REG (proposed acceptance regression).

**Repair** — Default to loopback, restrict bootstrap to an owner-controlled channel, require TLS for remote access, configure Secure/HttpOnly/SameSite cookies, trusted proxies/hosts and bounded request sizes. Expose a pre-enrolled loopback-only service through an authenticated tunnel.

**Implementation and regression gate** — Medium complexity. Keep local HTTP usable with an explicit local mode. Coordinate WSGI deployment with exactly one archival worker. Fresh install permits owner enrollment only. Remote mode requires TLS, emits secure cookie/HSTS as appropriate and cannot be reached through an unmanaged plaintext listener.

[flask.palletsprojects.com · web-security](https://flask.palletsprojects.com/en/stable/web-security/) · [flask.palletsprojects.com · deploying](https://flask.palletsprojects.com/en/stable/deploying/)

### SEC-03 · Missing or invalid encryption keys silently change credential handling

**P1 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — config_manager.py:40-96,99-122,166-182 · app.py:12-13,47-52 · services/zoom-archival.service:13-15 · services/zoom-archival.plist:22-30 · README.md:54-72.

A missing or malformed Fernet key leaves the cipher unset. Writes then persist the clear client secret. Wrong or missing decryption keys return ciphertext as a usable credential.

**Evidence** — Follow _init_fernet → _encrypt → add_account and _decrypt → get_accounts. The service encryption placeholder is not a valid Fernet key. README gives no preflight.

**Conditions and effects** — Creating/editing accounts without a valid key or restoring encrypted config under a different key. Anyone with read access to an affected config or backup can recover plaintext OAuth secrets. A restore with a wrong key can stop archival for every affected account. Logs warn, while configuration changes can still report success. Recovery depends on preserving the real key separately.

**Verification** — Static verification only. Follow _init_fernet → _encrypt → add_account and _decrypt → get_accounts. The service encryption placeholder is not a valid Fernet key. README gives no preflight. Related cases or evidence: SEC-03-REVIEW (executed source inspection) · SEC-03-REG (proposed acceptance regression).

**Repair** — Fail closed for credential writes and protected reads. Provide an explicit offline migration with a verified backup and a documented key backup/rotation process. Use an OS secret store keyed by stable local account ID.

**Implementation and regression gate** — Medium complexity. Preserve legacy clear records during controlled migration. Never transform ciphertext to a new ciphertext of the old token. Unset, invalid, wrong and rotated keys yield explicit safe outcomes. A backed-up configuration and matching key restore synthetic accounts without revealing a secret.

[cryptography.io · fernet](https://cryptography.io/en/43.0.3/fernet/)

### SEC-04 · Archive directory components and the path write probe can affect unrelated files

**P1 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — file_manager.py:27-33,64-70 · app.py:322-339,354-365,449-503,557-601 · scheduler.py:355-377,387-414.

An editable display name is combined with an archive root as a path. Existing directories and links are followed. The path probe writes and unlinks a predictable child filename even if it already exists.

**Evidence** — Compare topic sanitization with the account-directory join. Inspect the write probe’s fixed leaf and exact-directory denylist. Log reads use a constrained date leaf but follow links in the log tree.

**Conditions and effects** — An administrator supplies an unintended path-like name, a shared storage writer can change links, or a selected directory already contains the probe filename. OS access remains limited by service-account permissions. Recordings may be written outside the intended tree. A legitimate file used as the probe can be overwritten and removed during a settings check. Impact increases when the service runs with elevated privileges or storage is shared with other writers.

**Verification** — Static verification only. Compare topic sanitization with the account-directory join. Inspect the write probe’s fixed leaf and exact-directory denylist. Log reads use a constrained date leaf but follow links in the log tree. Related cases or evidence: SEC-04-REVIEW (executed source inspection) · SEC-04-REG (proposed acceptance regression).

**Repair** — Separate the stable directory component from the display name. Confine resolved destinations to owned roots and account for symlink changes in writable parents. Probe with an exclusively created temporary file and unlink only that file. For shared storage, isolate a service-owned directory and use directory-relative no-follow operations where the platform supports them.

**Implementation and regression gate** — Medium complexity. Retain a mapped, read-only legacy directory for existing archives. Preserve legitimate UNC and configured absolute base roots. Names cannot escape the selected root on Windows/POSIX. Path testing preserves every pre-existing file, handles concurrent checks and respects the configured link policy.

[docs.python.org · tempfile.html](https://docs.python.org/3.13/library/tempfile.html) · [owasp.org · www-project-application-security-verification-standard](https://owasp.org/www-project-application-security-verification-standard/)

### UI-01 · Manual completion, authentication errors and path-test results lack an announcement

**P1 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/manual_run.html:91-117,214-260 · templates/dashboard.html:102-110,151-170 · templates/login.html:20,54-60 · templates/setup.html:21,50-53,69-75 · templates/settings.html:73,127-140.

Several user-initiated results change ordinary text or reveal a hidden card without moving focus or updating a live region.

**Evidence** — Rendered markup has eight affected targets outside any status/alert/log or aria-live ancestor. The status role on the spinner only encloses “Running...” and the shared toast region is a sibling. Update functions do not focus the results.

**Conditions and effects** — A result arrives asynchronously or password confirmation mismatches while focus stays elsewhere. A blind administrator must search the page to learn that the job ended or an action failed. A recoverable error or partial run may go unnoticed.

**Verification** — Run test_async_feedback_regions. Trace checkProgress → showResults, doLogin, doSetup and testPaths. Use the manual sequence in ACCESSIBILITY-REVIEW.md to verify actual speech. Related cases or evidence: test_async_feedback_regions · AT-common-3 · AT-common-4.

**Repair** — Keep a brief status region in the DOM from first render. Announce meaningful state transitions and completion counts; present errors with a field association or focused summary. Retain readable details. Move focus to a results heading on explicit completion when appropriate, preserving a route back to controls.

**Implementation and regression gate** — Low to medium complexity. Frequent polling must not repeat unchanged announcements; repeated errors should remain discoverable. Blind testers hear relevant success or failure once and can navigate to the full details. A spinner alone cannot satisfy the test.

[w3.org · status-messages](https://www.w3.org/TR/WCAG22/status-messages) · [w3.org · notifications](https://www.w3.org/WAI/tutorials/forms/notifications/)

### UI-02 · Progress polling can stop reflecting work without telling the operator

**P1 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/dashboard.html:149-170,189 · templates/manual_run.html:201-228 · app.py:41-46,639-642.

The dashboard checks once while idle. During a run, status fetch failures are discarded and previously displayed progress persists. The two-second manual poll competes with the hourly route quota.

**Evidence** — JS harness observed one idle status request and zero timers. A rejected manual poll preserved the old account, disabled Start button and progress card. Source specifies 200/hour per client per endpoint by default; about 400 s of two-second polling or 600 s at three seconds consumes 200 requests from an initially unused window. No quota load test was performed.

**Conditions and effects** — A job begins after initial load, a status request fails or the polling quota is exhausted. Shared browsers/IPs can reach quota earlier. An open dashboard can appear idle during a run or active after completion. Operators cannot distinguish stale status from a long-running or stuck job.

**Verification** — Run the two polling tests in dashboard-behavior.cjs. On a synthetic deployment also open an idle dashboard, start elsewhere, disconnect the status stub, reconnect and observe the terminal result. Related cases or evidence: idle dashboard takes one status sample without scheduling a later check · manual polling failure leaves prior progress visible and Start disabled · AT-common-4.

**Repair** — Use a bounded authenticated status polling budget, refresh while idle, handle temporary failures visibly, timestamp last confirmed state, back off and resume. Track the accepted run by ID. Deliver state changes through a single event stream with a reconnect/read-back path.

**Implementation and regression gate** — Medium complexity. Excess polling adds service load. A reconnect must not replay a manual start. An idle page discovers new work; the UI marks interrupted status stale; a long synthetic job remains trackable past an hour; reconnect shows the correct final result.

[flask-limiter.readthedocs.io · configuration.html](https://flask-limiter.readthedocs.io/en/stable/configuration.html) · [w3.org · status-messages](https://www.w3.org/TR/WCAG22/status-messages)

### UI-03 · Manual run silently disregards individual account exclusions

**P1 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/manual_run.html:57-79,154-179,193-206 · app.py:626-633 · scheduler.py:211-216.

The master checkbox begins checked. Individual changes never update it. When it remains checked the POST omits account_ids and the scheduler selects every enabled account.

**Evidence** — The actual startRun function omitted account_ids with a child unchecked. Clearing the master and selecting one child produced the expected explicit list as a control. Rechecking the master also checks disabled-account rows although the backend default excludes them.

**Conditions and effects** — A user changes an individual checkbox after the form opens or after enabling the master. An administrator’s selected accounts and actual processed accounts differ. Unrequested work can add archive writes, API requests and sensitive meeting processing.

**Verification** — Run the child-exclusion test. With two enabled synthetic accounts leave the master checked, uncheck the second and inspect the submitted selection. Related cases or evidence: child exclusion is omitted from the manual request when master stays checked · AT-common-4.

**Repair** — Make row selection the source of truth. Submit selected IDs, recompute checked/indeterminate state and define the policy for including disabled accounts explicitly. Use exclusive controls for all enabled versus explicit selection and disable inactive inputs.

**Implementation and regression gate** — Low complexity. Retain a coherent policy for explicitly selected disabled accounts and reject an empty set. Visual and accessible check states match the exact IDs received by the worker for full, partial, empty and disabled-account selections.

[w3.org · name-role-value](https://www.w3.org/TR/WCAG22/name-role-value)

## P2 · Medium

### ARC-10 · Participant collection treats incomplete pages as complete and misaddresses some instances

**P2 · Recording capture · High confidence · Confirmed through testing.**

**Source** — zoom_api.py:297-330 · stats_collector.py:27-48 · scheduler.py:303-315.

Instance UUIDs are inserted raw into the path. The endpoint requires double encoding when the UUID contains a slash. An HTTP failure returns the list accumulated so far with no completeness signal.

**Evidence** — A page of participants followed by a 403 yielded one participant as a normal result. The captured path contained an unencoded slash in a synthetic meeting identifier.

**Conditions and effects** — A valid meeting UUID contains a slash or a later participant page fails, including due to missing permission or retention limits. Attendance totals can appear complete while omitting people. Optional collection consumes time ahead of archival. The recording list remains the primary archive dependency.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_partial_participant_page_read_as_complete.

**Repair** — Normalize and encode the occurrence ID per this endpoint. Preserve a separate completion state for attendance and commit a replacement snapshot only on a complete, successful enumeration. Move optional work behind archive work. Skip participant collection when disabled or unpermitted; show unavailable instead of a zero observed count.

**Implementation and regression gate** — Low to medium complexity. Do not double-encode every arbitrary parameter or accidentally change the semantics of a numeric recurring meeting ID. Slash-containing instances use the documented encoding; a later page error leaves prior verified attendance intact and reports incomplete.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [developers.zoom.us · using-zoom-apis](https://developers.zoom.us/docs/api/using-zoom-apis/)

### ARC-11 · Segment storage date silently uses meeting start rather than the file start

**P2 · Recording capture · High confidence · Confirmed through testing.**

**Source** — scheduler.py:268-279,351-358,528-545 · stats_manager.py:140-158.

The scheduler ignores each file's recording_start and takes the date of meeting.start_time directly. An absent/malformed date falls back to the requested date or host-local yesterday.

**Evidence** — A meeting starting February 29 at 23:50 UTC had a file starting March 1 at 00:10 UTC. The file was filed under February 29.

**Conditions and effects** — Meetings cross midnight, sessions span days or an administrator expects the local recording date; the current date policy is undocumented. A recording may be difficult to locate by the date its audio began. Late segments are grouped with previous-day segments, increasing filename collisions.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_file_organized_by_meeting_day_across_midnight.

**Repair** — Define the archive-day policy explicitly. Persist both meeting and file UTC instants, handle absent values explicitly and apply a configured display timezone. Preserve established on-disk paths unless a migration is expressly chosen. Keeping meeting-day grouping is defensible if clearly labeled and indexed by the true segment start as well.

**Implementation and regression gate** — Low to medium complexity. Changing the date policy without an index risks duplicate files. Do not move historical files as part of enabling better metadata. Cross-midnight files expose both timestamps and are searchable under their actual segment day; storage and UI follow the documented date policy.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [docs.python.org · zoneinfo.html](https://docs.python.org/3/library/zoneinfo.html)

### ARC-12 · Filename character truncation can still exceed filesystem byte limits

**P2 · Recording capture · High confidence · Confirmed through source inspection.**

**Source** — file_manager.py:35-62 · scheduler.py:351-362,408-428.

The 200-character truncation counts Python characters before a date prefix and extension. On byte-limited native filesystems, multibyte Unicode titles can exceed a component's limit.

**Evidence** — The ordinary long-Unicode fixture generated a UTF-8 component exceeding 255 bytes. Accents and apostrophes survived. A topic equal to CON yielded an ordinary date-prefixed filename. Storage limits and normalized equivalence vary by filesystem.

**Conditions and effects** — A long multibyte title is archived on a filesystem with a component byte limit (e.g. a 255-byte volume). A legitimate title can prevent saving a recording. Retries repeat the same invalid destination until the naming policy changes.

**Verification** — Run the named cases in docs/audit/tests/recording_probes.py against a disposable checkout using the command in RECORDING-RELIABILITY.md.  Related cases or evidence: test_filename_boundaries.

**Repair** — Budget filename bytes/code units for the target filesystem, date, suffix and extension; truncate safely at character boundaries. Reserve a deterministic identity suffix and preserve the original title as metadata. Keep legacy names for existing objects. Supply an ID-only safe fallback when the display name cannot be represented.

**Implementation and regression gate** — Low complexity. Normalization and truncation can create new collisions. Include combining accents and case-folding volumes. A multibyte title at or beyond component limits archives uniquely on supported filesystems and the full original title remains accessible.

[man7.org · filename.7.html](https://man7.org/linux/man-pages/man7/filename.7.html) · [learn.microsoft.com · naming-a-file](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)

### DB-02 · Statistics count file rows and attendance joins as independent meetings

**P2 · Data and analytics · High confidence · Confirmed through testing.**

**Source** — stats_manager.py:187-207,211-273,274-286,304-317,330-345,373-419 · app.py:676-772 · templates/stats.html:235-272.

Duration is duplicated per file or combined with SUM(DISTINCT duration). Attendance is appended on each collection and joined once per recording. Meeting export uses any downloaded file for Yes. End-date text excludes the final second with a UTC suffix.

**Evidence** — Two 30-minute meetings with three file rows showed 90 minutes overall and 30 minutes in daily totals. One 60-second attendance returned 240 seconds after two collections/two files. A partially archived meeting was flagged downloaded; a 23:59:59Z occurrence was omitted by meetings range.

**Conditions and effects** — Multiple files per meeting, repeated discovery, equal-duration meetings, scoped exports or UTC boundary. Attendance reports and completeness claims can be wrong even when all queries succeed. Comparisons between daily totals, account totals and exports are unreliable.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_11_stats_granularity_and_repeated_attendance and test_18_sqlite_transaction_visibility_and_date_boundary. Related cases or evidence: test_11_stats_granularity_and_repeated_attendance · test_18_sqlite_transaction_visibility_and_date_boundary.

**Repair** — Aggregate once per occurrence, upsert unique attendance intervals, use half-open UTC ranges and distinguish no/partial/all eligible files verified. Coordinate with UI-06 on displayed and export scope. Mark historic estimates as incomplete where distinct attendance cannot be reconstructed.

**Implementation and regression gate** — Medium complexity. Legitimate reconnects, multiple hosts and split files must remain distinct. The fixture yields 60 meeting-minutes and 60 attendance-seconds; filtered exports and UI agree on complete, partial and boundary-day rows.

[docs.python.org · sqlite3.html](https://docs.python.org/3.13/library/sqlite3.html)

### DB-03 · Web readers and background writers share one SQLite transaction context

**P2 · Data and analytics · High confidence · Confirmed through testing.**

**Source** — stats_manager.py:65-75,130-178,187-211 · app.py:47-52,676-773.

The application-global manager creates one connection with check_same_thread disabled and no transaction ownership. WAL isolates connections; all threads here can see the same uncommitted writes.

**Evidence** — A second thread’s real get_summary read one uncommitted meeting on the shared connection. After rollback the meeting disappeared. The audit did not observe database file corruption.

**Conditions and effects** — An HTTP stats request overlaps an unfinished batch, or two background writers overlap. Statistics or archival decisions can observe data which disappears. Interleaved writes and unrelated commits share a transaction boundary and make deterministic recovery difficult.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_18_sqlite_transaction_visibility_and_date_boundary. Related cases or evidence: test_18_sqlite_transaction_visibility_and_date_boundary.

**Repair** — Use request/worker-local connections and explicit short transaction boundaries. Serialize state transitions with constraints and check affected rows. A single database writer with isolated reader connections also fits this workload.

**Implementation and regression gate** — Medium complexity. Holding write transactions across Zoom calls can starve other workers. A second reader cannot see an uncommitted batch. Concurrent claims, commit failures and rollbacks affect only their owner.

[docs.python.org · sqlite3.html](https://docs.python.org/3.13/library/sqlite3.html) · [sqlite.org · wal.html](https://sqlite.org/wal.html)

### OPS-04 · Daily logger keeps an obsolete directory and can fail after success is published

**P2 · Scheduling, deployment and operations · High confidence · Confirmed through testing.**

**Source** — scheduler.py:463-473,547-594 · app.py:555-603.

A logger named solely for the current date retains its first file handler. Each new day adds another registered handler without closing older ones. Rotation limits siblings for one date only.

**Evidence** — Two writes on one date following a log-path change both went to the old directory. A file in place of the log directory caused the finalizer to raise after status reported success.

**Conditions and effects** — Path changes on the same date, an unavailable log volume, or long unattended use. The log viewer can show no entry when work took place or can omit an evidence-write failure. Long-lived service holds obsolete file handles. No date retention policy exists. Rotated siblings are absent from the viewer.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_12_log_path_change_and_failure_after_success. Related cases or evidence: test_12_log_path_change_and_failure_after_success.

**Repair** — Use a bounded handler lifecycle and immutable run events. Close/rebind on path changes and report persistence failures separately from media results. Provide dated retention and access to rotated history. Use managed service logging plus a structured run ledger.

**Implementation and regression gate** — Medium complexity. Changing the output format can break existing log readers. Old handlers close, the new path receives the next entry, rotation remains browsable and failure to persist a result is visible.

[docs.python.org · logging.handlers.html](https://docs.python.org/3.13/library/logging.handlers.html)

### OPS-06 · Wall-clock schedule and archive dates lack an explicit timezone policy

**P2 · Scheduling, deployment and operations · High confidence · Confirmed through testing.**

**Source** — scheduler.py:93-103,197-207,528-545 · app.py:288-300 · templates/settings.html:35-40.

Cron uses host local time, yesterday uses the host calendar, and filenames use the date represented by Zoom’s meeting timestamp. No operator-selected IANA zone or daylight-transition policy is saved.

**Evidence** — At 02:30 on March 8 2026 the tested trigger represented 03:30 real local time; at 01:30 on November 1 it produced both folds an hour apart in LA and New York. 01:00 UTC on January 1 filed under January 1 despite both US zones still observing December 31.

**Conditions and effects** — DST transition, host timezone move or a meeting near local midnight. A run can fire at a surprising time and a file can be sought under the wrong local day. Unlabeled timestamps complicate recovery across date changes. The default afternoon time avoids the transition hour.

**Verification** — Run the isolated operations.py suite in TEST-RESULTS.md and inspect test_07_dst_and_archive_date and test_08_month_windows_and_leap_year. Related cases or evidence: test_07_dst_and_archive_date · test_08_month_windows_and_leap_year.

**Repair** — Define scheduling, source query and filing calendars separately. Store UTC instants and an explicit IANA schedule zone, show named zones and make repeated ticks idempotent. Retain UTC archival directory dates for backward compatibility and label/display them explicitly.

**Implementation and regression gate** — Medium complexity. Reinterpreting old directories or cursors can create duplicates/gaps. Both US zones, both DST transitions, leap day and year rollover produce a documented schedule and complete source interval.

[apscheduler.readthedocs.io · cron.html](https://apscheduler.readthedocs.io/en/3.x/modules/triggers/cron.html)

### PERF-01 · A dashboard request synchronously scans and stats the entire archive

**P2 · Performance · High confidence · Confirmed through testing.**

**Source** — app.py:249-262 · file_manager.py:125-157.

Every server-rendered dashboard GET walks each date subtree and calls stat for every M4A. An exception is swallowed at the page, so unavailable totals can look like zeros.

**Evidence** — Three warm samples of the exact production helper for 20,000 one-byte files took 2296.85–2770.64 ms; the median was 2595.65 ms. Medians for 1000 and 10000 were 115.82 and 1223.29 ms.

**Conditions and effects** — A configured accessible archive with many files. Directory metadata latency and multiple dashboard viewers magnify the cost. Opening the dashboard can take seconds before Flask renders its HTML. Each viewer repeats thousands of filesystem operations; a scan failure can return misleading empty totals.

**Verification** — Run scans in docs/audit/tests/performance.py and inspect the synchronous call in app.dashboard. File creation is outside the timed interval. Related cases or evidence: performance.py::scans.

**Repair** — Cache a dated last successful inventory snapshot per storage root and refresh outside the request, including a read-only rescan for external edits. Report inaccessible or stale inventory distinctly. Use a short-lived cached total as an interim fix. Derive verified counts from the durable archive index once it exists, with a separate last physical inventory timestamp.

**Implementation and regression gate** — Low to medium complexity. A cache can misrepresent an unmounted or changed root; preserve separate filesystem and archive-ledger semantics. Repeated dashboard reads perform no per-recording filesystem calls; rescans pick up manually added/removed files and expose the most recent successful inventory timestamp.

[docs.python.org · os.html#os.walk](https://docs.python.org/3.13/library/os.html#os.walk)

### PERF-02 · Optional attendance requests precede media processing on every repeated scan

**P2 · Performance · High confidence · Confirmed through testing.**

**Source** — scheduler.py:258-265,303-315,324-344 · stats_collector.py:27-48 · zoom_api.py:290-330.

Occurrence IDs are deduplicated only within the current account's candidate list. The worker fetches attendance again for every rediscovered occurrence before it checks whether the media was previously completed.

**Evidence** — On mock repeated scans with five already-indexed meetings per account, one account issued five participant calls. Twenty accounts issued 100 participant calls, 20 list requests, 20 token requests, zero media GETs and 16 seconds of requested inter-meeting waits.

**Conditions and effects** — Statistics are enabled and previous file identities reappear during a rerun or backfill. On the working-tree app the stats manager is supplied by default. A new recording waits behind optional work for its account and preceding accounts. Repeated attendance traffic consumes quota and worker time without changing archive completeness; list-token and participant-page retries can extend the delay.

**Verification** — Run account_scaling in docs/audit/tests/performance.py. It uses the real scheduled worker, JSON parser, ingestion and SQL completion checks with an in-process HTTP transport and intercepted sleep. Related cases or evidence: performance.py::account_scaling · test_partial_participant_page_read_as_complete.

**Repair** — Move optional participant collection behind archive eligibility and download processing. Persist an attendance collection state per occurrence with an explicit retry/refresh policy; prioritize outstanding recordings. For installations without attendance requirements, omit these calls entirely. Share the existing per-account HTTP session when requests are necessary.

**Implementation and regression gate** — Medium complexity. Treating a partial or empty response as complete could freeze bad attendance. Preserve a distinct pending/unavailable state and deliberate refresh. Reprocessing 100 already-archived meetings with verified attendance produces zero new participant reads unless a refresh is due. Unavailable attendance cannot delay publication of ready audio.

[developers.zoom.us · meetings](https://developers.zoom.us/docs/api/meetings/) · [developers.zoom.us · rate-limits](https://developers.zoom.us/docs/api/rate-limits/)

### PERF-03 · Log viewing and optional refresh rebuild the entire daily response

**P2 · Performance · High confidence · Confirmed through testing.**

**Source** — app.py:556-580 · templates/logs.html:49-77,94-103.

The handler reads the entire active log and serializes the complete selection to JSON. The errors filter first allocates every line, and each optional 30-second refresh repeats the work even if the log is unchanged.

**Evidence** — For an 8 MiB log, the actual Flask handler created an 8,515,741-byte JSON response and peaked at 28.31 MiB of traced allocations. Filtering to 133,026 response bytes still peaked at 22.08 MiB.

**Conditions and effects** — Large active log, especially with an administrator running optional auto-refresh or several viewers. The browser repeatedly receives and replaces a large log view; navigation can stall on slow links. Per-request work and process memory increase with the size of the active daily file even for a small filtered result.

**Verification** — Run log_view in docs/audit/tests/performance.py with synthetic 1 and 8 MiB daily files. Timing and memory are measured separately. Related cases or evidence: performance.py::log_view.

**Repair** — Serve a bounded initial tail with an accessible older-page control. Use a cursor and change detection for refresh; preserve full-file download and filtering. Reset the cursor when a file rotates. If operational logs are consistently tiny, defer this after custody fixes. An explicit manual refresh and capped row count can be an interim improvement.

**Implementation and regression gate** — Low to medium complexity. Paging and rotation must preserve line order and make older errors reachable; live updates should preserve keyboard position. Loading or refreshing an unchanged large log sends a bounded or empty response; older lines and the full download remain accessible, including across rotation.

[flask.palletsprojects.com · #flask.json.jsonify](https://flask.palletsprojects.com/en/stable/api/#flask.json.jsonify) · [docs.python.org · tracemalloc.html](https://docs.python.org/3.13/library/tracemalloc.html)

### QA-01 · The baseline has no executable regression suite or CI gate

**P2 · Engineering controls · High confidence · Confirmed through source inspection.**

**Source** — requirements.txt · repository root and .github/workflows at baseline · scheduler.py:167-478 · zoom_api.py:204-232.

The original checkout has no project tests or workflow. The long worker duplicates audio selection from an unused client helper, making independent behavior changes hard to verify.

**Evidence** — Repository inventory and pytest collection found zero baseline tests. The audit fixtures then reproduced regressions at module and process boundaries.

**Conditions and effects** — Any change to APIs, media publication, state migrations or package resolution. A release can again lose recordings without an automated failure signal. Manual verification alone cannot exercise timing, media corruption and rollback boundaries reliably.

**Verification** — Enumerate tracked and untracked source at the baseline and run the collection command in TEST-RESULTS.md.

**Repair** — Promote invariant-based offline regressions to CI. Extract pure eligibility and lifecycle transitions with injected clock, provider and storage. Keep audit observations of defects separate from desired passing behavior. Keep the Flask/UI structure; test the existing entry points as integration contracts.

**Implementation and regression gate** — Medium complexity. Copying characterization assertions verbatim would enshrine defects. A clean checkout runs regression tests on supported Python versions in CI; deliberately breaking collision/validation/catch-up guarantees fails CI.

[docs.pytest.org · goodpractices.html](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

### SEC-05 · The dashboard password verifier uses one fast hash

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — app.py:109-111,156-166,187-195 · config_manager.py:244-254.

Salted SHA-256 lacks the computational and memory cost expected of a password verifier.

**Evidence** — Review _hash_password and its verification call. Salt generation and constant-time comparison are present.

**Conditions and effects** — A third party obtains the stored verifier and the password is guessable. Offline guesses can be tested at low cost independently of the online rate limit. Backups contain the same verifier, and rotating the configured password has no supported UI.

**Verification** — Static verification only. Review _hash_password and its verification call. Salt generation and constant-time comparison are present. Related cases or evidence: SEC-05-REVIEW (executed source inspection) · SEC-05-REG (proposed acceptance regression).

**Repair** — Adopt a versioned memory-hard verifier, e.g. Werkzeug’s supported scrypt or Argon2id. Upgrade a verified legacy hash on successful login. Provide an owner-only password reset and invalidate prior sessions.

**Implementation and regression gate** — Low complexity. Avoid locking out existing administrators. Treat leading/trailing spaces consistently in setup and login. Both legacy migration and newly set password verification pass. Verifier parameters are stored, adjustable and independent salts are used.

[cheatsheetseries.owasp.org · Password_Storage_Cheat_Sheet.html](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

### SEC-06 · Editable account names are embedded in executable event-handler text

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — templates/accounts.html:45-57,320-333 · app.py:213-221,322-339,354-365.

The delete handler treats an account display name as JavaScript string content inside an HTML attribute. HTML autoescaping is insufficient for this second parsing context; CSP permits inline scripts.

**Evidence** — Inspect the delete button template, compare the static ID with the mutable custom_name argument, and check the script-src policy.

**Conditions and effects** — An account name contains punctuation such as an apostrophe, or untrusted names have entered the account configuration. Editing accounts already requires administrator access. Ordinary names can break deletion. Crafted stored text would be evaluated in the administrative page’s execution context if activated. Admin-only editing reduces impact in a single-owner installation. This input is not a public Zoom participant field.

**Verification** — Static verification only. Inspect the delete button template, compare the static ID with the mutable custom_name argument, and check the script-src policy. Related cases or evidence: SEC-06-REVIEW (executed source inspection) · SEC-06-REG (proposed acceptance regression).

**Repair** — Attach a static event listener and read a data attribute or use the account ID to look up the name; render confirmation with textContent. Remove inline event handlers across pages and adopt a nonce or external scripts before tightening CSP.

**Implementation and regression gate** — Low complexity. Verify bootstrap modal actions and keyboard activation after replacing the handler. Names with quotes, Unicode and punctuation appear literally. Browser source contains no executable interpolation of account names.

[flask.palletsprojects.com · web-security](https://flask.palletsprojects.com/en/stable/web-security/) · [cheatsheetseries.owasp.org · Cross_Site_Scripting_Prevention_Cheat_Sheet.html](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html)

### SEC-07 · Upstream errors and recording URLs can enter logs and job status

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — zoom_api.py:78-89,145-161,240-263 · scheduler.py:407-416,434-460,583-593 · app.py:409-421,640-643.

OAuth errors include raw response text. Download and API exceptions can carry full request URLs; the scheduler logs exceptions and places some exception messages into status.

**Evidence** — Follow authenticate and download_recording exceptions to the retry warning, outer exception handling and status serializer. The daily summary omits most detail, while root logging retains it.

**Conditions and effects** — A network, Zoom or download error contains sensitive text, signed query parameters, meeting identifiers or titles. Short-lived recording access information or private metadata can be copied into accessible logs or diagnostics. Service output, archived logs, API status, and log backups need different retention and access rules.

**Verification** — Static verification only. Follow authenticate and download_recording exceptions to the retry warning, outer exception handling and status serializer. The daily summary omits most detail, while root logging retains it. Related cases or evidence: SEC-07-REVIEW (executed source inspection) · SEC-07-REG (proposed acceptance regression).

**Repair** — Map exceptions to safe error codes, HTTP status and request references. Redact URL query data, bodies, credentials and control characters before any logger or status result. Provide opt-in redacted diagnostics with restricted permissions and expiry.

**Implementation and regression gate** — Medium complexity. Preserve enough account and file correlation to diagnose retention risks without exposing meeting details. Synthetic error sentinels are absent from every log/status sink and safe failure categories remain visible.

[cheatsheetseries.owasp.org · Logging_Cheat_Sheet.html](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

### SEC-08 · Spreadsheet exports treat imported meeting and participant text as cell content

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — stats_manager.py:347-365,399-419 · app.py:734-772.

CSV quoting preserves delimiters but does not give text cells a type. Spreadsheet software can interpret formula-like meeting or participant values when opening an export.

**Evidence** — Compare the imported text fields passed into csv.writer with the output contexts of meeting and attendance exports.

**Conditions and effects** — An administrator opens an export containing external names or topics in a formula-evaluating spreadsheet. The spreadsheet may interpret external data as commands or calculations under its own security settings. Exported files can be shared beyond the authenticated dashboard.

**Verification** — Static verification only. Compare the imported text fields passed into csv.writer with the output contexts of meeting and attendance exports. Related cases or evidence: SEC-08-REVIEW (executed source inspection) · SEC-08-REG (proposed acceptance regression).

**Repair** — Offer a spreadsheet-safe export with cells explicitly typed as strings or defined text encoding for all supported spreadsheet readers. Preserve exact data in JSON. Use XLSX with explicit text cell types for spreadsheet use; keep CSV for a documented machine interface.

**Implementation and regression gate** — Medium complexity. Test international data, legitimate punctuation, round trips and the supported Excel/LibreOffice readers. Imported text remains inert and legible in supported spreadsheet apps; JSON retains the original text.

[owasp.org · CSV_Injection](https://owasp.org/www-community/attacks/CSV_Injection)

### SEC-09 · Attendance data persists by default without retention or sidecar safeguards

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — scheduler.py:299-315 · stats_manager.py:13-49,69-75,187-207 · app.py:726-772 · .gitignore:1-8.

Participant names, emails and attendance times enter a long-lived SQLite database if Zoom allows the request. The service offers no independent opt-in or purge policy. Git rules exclude .db files but omit active WAL/SHM sidecars.

**Evidence** — Trace participant collection to SQLite, WAL configuration, statistics/export routes and git ignore checks for synthetic filenames.

**Conditions and effects** — The optional participant API is authorized and returns data. Git risk also requires operating in a checkout and adding the sidecars. Personally identifying attendance data may outlive the intended purpose or be included in backups or source-control staging. DB, WAL and backups require owner-level access control and coordinated retention. SHM is a coordination index; the WAL can contain actual row data.

**Verification** — Static verification only. Trace participant collection to SQLite, WAL configuration, statistics/export routes and git ignore checks for synthetic filenames. Related cases or evidence: SEC-09-REVIEW (executed source inspection) · SEC-09-REG (proposed acceptance regression).

**Repair** — Make attendance an explicit opt-in distinct from archive completeness, minimize fields, expose retention/purge settings, isolate the DB and its sidecars in a protected data directory and add ignore rules. Use a separate restricted reporting store when different operators need access.

**Implementation and regression gate** — Medium complexity. Define retention with the owner, preserve recording receipts and avoid using a live copy of a WAL-mode DB alone for restore. Archive works with attendance disabled. Purging removes eligible attendance from active storage and backup policy is explicit. All runtime database files are excluded from Git.

[sqlite.org · wal.html](https://sqlite.org/wal.html) · [owasp.org · www-project-application-security-verification-standard](https://owasp.org/www-project-application-security-verification-standard/)

### SEC-10 · CSRF rotation invalidates further actions on a long-lived page

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — app.py:57-104 · static/js/app.js:7-33 · templates/base.html:6,61-65.

The first mutation after the age threshold is accepted and changes the signed session token. The current page continues submitting its original token. Login and setup compare tokens without an age check.

**Evidence** — Compare the age branch with the JS getter and logout hidden input. No response supplies a new CSRF value to these clients.

**Conditions and effects** — An administrative page stays open longer than one hour and performs successive changes without a full reload. A second save, scheduler control or logout can fail with a generic 403. Initial mutation may succeed while retries fail. Several browser tabs share the affected signed session.

**Verification** — Static verification only. Compare the age branch with the JS getter and logout hidden input. No response supplies a new CSRF value to these clients. Related cases or evidence: SEC-10-REVIEW (executed source inspection) · SEC-10-REG (proposed acceptance regression).

**Repair** — Implement a single documented token lifetime. Refresh client tokens coherently or use a maintained CSRF implementation and explicitly handle expiration and reauthentication. Use per-session tokens with appropriate session expiry and regenerate at privilege changes.

**Implementation and regression gate** — Low complexity. Avoid retrying a non-idempotent mutation automatically. Handle simultaneous requests and multiple tabs. Time-controlled tests cover before/after expiry, login, setup, logout, two tabs and successive mutations with an accessible recovery message.

[flask.palletsprojects.com · web-security](https://flask.palletsprojects.com/en/stable/web-security/)

### SEC-11 · Bearer authorization is bound to HTTPS but not the initial download origin

**P2 · Security and privacy · High confidence · Confirmed through source inspection.**

**Source** — zoom_api.py:203-229,240-261,294-321 · scheduler.py:369-375.

Recording URLs are supplied by the authenticated Zoom API. The client checks only the HTTPS prefix before attaching its OAuth bearer. Redirect policy is the Requests default.

**Evidence** — Inspect the API-response field and the first network request in download_recording. Ordinary cross-host redirects in Requests generally strip Authorization; the initial URL is distinct.

**Conditions and effects** — The upstream response supplies a foreign, incorrect or compromised HTTPS destination. No route accepts arbitrary dashboard-provided download URLs. If the upstream trust boundary fails, the account’s short-lived token could reach an unintended origin, or the service could fetch an unintended resource. This is a confirmed missing origin control, with no demonstrated malicious upstream input or live credential disclosure.

**Verification** — Static verification only. Inspect the API-response field and the first network request in download_recording. Ordinary cross-host redirects in Requests generally strip Authorization; the initial URL is distinct. Related cases or evidence: SEC-11-REVIEW (executed source inspection) · SEC-11-REG (proposed acceptance regression).

**Repair** — Confirm documented regional and vanity origins with Zoom. Attach credentials only to a validated first-party origin; validate redirect destinations and TLS scheme, and omit bearer headers where a signed CDN URL suffices. Enforce complementary service egress controls without breaking legitimate Zoom redirect chains.

**Implementation and regression gate** — Medium complexity. A guessed host allowlist can silently block valid regions; verify representative authorized domains and fail visibly. Mocked legitimate regional/CDN flows transfer successfully. Unknown origins and disallowed redirects receive no bearer and produce an actionable error.

[requests.readthedocs.io · advanced](https://requests.readthedocs.io/en/latest/user/advanced/) · [cheatsheetseries.owasp.org · Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

### UI-04 · Account validation and secret requirements are difficult to identify from the form

**P2 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/accounts.html:103-128,225-246,251-266.

Invalid save reveals CSS feedback without alerting, focusing or associating it with each control. Editing sets the secret optional but keeps a visible required asterisk. Opening Add again leaves Edit’s placeholder and required state until Save.

**Evidence** — All four required fields have adjacent feedback and no error-description association. The novalidate/checkValidity path returns after toggling classes/tabs. Reset does not restore required or placeholder attributes changed by editAccount.

**Conditions and effects** — Validation fails, or a new account is opened in the same page after editing. Users can miss what to correct or believe a secret may be left blank for a new account. Account onboarding or correction can stall before the first capture.

**Verification** — Run test_credential_feedback_association and follow Edit → Cancel → Add. Try saving with blank required fields from either tab. Related cases or evidence: test_credential_feedback_association · AT-common-2.

**Repair** — Use native validation/focus or an error summary with field links. Associate individual errors and explicitly initialize required/optional state, visible label and help text on both modal entry paths. Use separate add/edit forms with explicit requirements.

**Implementation and regression gate** — Low complexity. Switch to Credentials before focusing an invalid field and never echo a secret in a validation message. A failed save identifies and focuses the first error. Edit and Add both communicate the correct secret requirement before input.

[w3.org · notifications](https://www.w3.org/WAI/tutorials/forms/notifications/) · [w3.org · error-identification](https://www.w3.org/TR/WCAG22/error-identification) · [w3.org · labels-or-instructions](https://www.w3.org/TR/WCAG22/labels-or-instructions)

### UI-05 · Several spoken control names differ from their visible labels

**P2 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/base.html:42-46 · templates/manual_run.html:33-38,60-63 · templates/stats.html:65-67,77-79,132-134,438-443.

ARIA overrides native labels. The two chart toggles have the same accessible name and retain the same visible label and accessibility state after activation.

**Evidence** — Rendered Manual Run date and master labels are absent from their accessible-name overrides. Both chart buttons show View as Table and have a different identical aria-label without a state. The toggle only switches CSS classes.

**Conditions and effects** — Speech input or a screen reader is used on the date, account master, filter, navigation or statistics buttons. Users cannot reliably activate controls by visible text or tell which chart is controlled or displayed. The tabular alternative is unnecessarily hard to discover and revisit.

**Verification** — Run test_visible_label_override, inspect the controls list and activate both chart/table switches twice. Related cases or evidence: test_visible_label_override · AT-common-5.

**Repair** — Prefer visible native labels. Give chart buttons section-specific action text, update name/state and associate the controlled regions. Use a native disclosure or labeled chart/table choice with an explicit selected state.

**Implementation and regression gate** — Low complexity. Retain names on genuinely icon-only actions and table data parity. Every tested accessible name contains its visible label; both display controls identify their chart, current state and next action.

[w3.org · label-in-name](https://www.w3.org/TR/WCAG22/label-in-name) · [w3.org · name-role-value](https://www.w3.org/TR/WCAG22/name-role-value)

### UI-06 · The statistics filters and exported result scopes disagree

**P2 · Accessibility and operational usability · High confidence · Confirmed through source inspection.**

**Source** — templates/stats.html:45-71,233-254,264-290,347-371,397-421,445-451 · app.py:676-735,738-768 · stats_manager.py:235-251.

Apply Filter reloads all sections, but summary, account, topics and types requests ignore range and account. Daily and participants server handlers ignore account. Participants and monthly export ignore selected account; JSON rollup returns daily rows unlike monthly CSV. Meeting export compares ISO timestamps with an inclusive bare end-date string.

**Evidence** — A selected account is encoded in buildParams, but those routes never pass it into the corresponding queries. Meeting export's recording_start <= YYYY-MM-DD excludes timestamps later on that end date.

**Conditions and effects** — The operator narrows a date range/account, exports a rollup, or requests a range ending on a meeting day. Screen reader and sighted users receive figures outside the requested scope. An export can contain other accounts' rows. An administrator could share a broader participant roster or misjudge how many records were archived.

**Verification** — Trace loadStats and exportStats for a two-account, two-date fixture. Compare routes and SQL for filters, both export formats and last-day records. Related cases or evidence: AT-common-5 · Proposed two-account end-date/export regression.

**Repair** — Apply a documented common filter to each intended section/export, label deliberate all-time panels, use half-open date ranges and return the same rollup granularity across formats. Explicit per-panel filters can replace a global filter if their scope is clearly labeled.

**Implementation and regression gate** — Medium complexity. Preserve existing unfiltered totals; test time zones, empty result sets and format consistency. Selected-account exports exclude the other fixture account. End-date timestamps are included; JSON and CSV rollups agree; labels identify any global totals.

[github.com · Zoom-Capture](https://github.com/payown/Zoom-Capture)

### UI-07 · Closing an account Edit or Delete dialog loses the app’s link to its triggering control

**P2 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/accounts.html:45-57,75-83,198-216,235-246,319-323.

Edit/Delete open a Bootstrap modal through show() and omit a focus-return handler. Add uses the library’s declarative data API and receives its restoration handler.

**Evidence** — Bootstrap 5.3.3 adds focus restoration for declarative triggers. In headless Chrome keyboard tests, Escape closed all three dialogs. After hidden.bs.modal fired, focus returned to the Add trigger but did not return to the Edit or Delete trigger.

**Conditions and effects** — The Edit or Delete dialog is dismissed while its row remains present. Keyboard and screen-reader users can lose their position in a long account list. Reviewing several accounts entails repeated navigation and greater risk of operating on a different row.

**Verification** — Compare Add vs Edit vs Delete cancellation by keyboard on the same fixture row, using Escape and Cancel; record activeElement before and after. Related cases or evidence: AT-common-2 · Proposed real-browser focus restoration regression · browser_probe.cjs: Add/Edit/Delete Escape and focus after hidden.bs.modal.

**Repair** — Remember the invoking element and restore focus after the dialog hides. After confirmed deletion focus the nearest remaining logical control and announce the outcome. Use Bootstrap’s declarative data API consistently with a safe asynchronous loading state.

**Implementation and regression gate** — Low complexity. A removed row cannot receive focus; cancellation and confirmed deletion need different destinations. Escape, Cancel and Close return to the invoking button; after removal focus reaches an appropriate surviving control.

[raw.githubusercontent.com · modal.js](https://raw.githubusercontent.com/twbs/bootstrap/v5.3.3/js/src/modal.js) · [w3.org · dialog-modal](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) · [w3.org · focus-order](https://www.w3.org/TR/WCAG22/focus-order)

### UI-09 · Low contrast affects chart/table controls, connection testing and log status

**P2 · Accessibility and operational usability · High confidence · Confirmed through testing.**

**Source** — templates/accounts.html:49-54 · templates/logs.html:39-40,63-73 · static/css/style.css:40-49,61-63 · templates/base.html:8-10 · templates/stats.html:73-151 (chart/table controls).

The icon-only Test Connection outline uses the pinned Bootstrap info color on a white table. Loading and empty-state log text uses muted gray on a dark background at a small font size.

**Evidence** — WCAG relative-luminance calculation gives #0dcaf0 / white 1.96:1 and #808080 / #1e1e1e 4.22:1. The table-heading color #6c757d / white is 4.69:1 as a control. These are source-color calculations; OS high-contrast modes and final pixels were not measured. A stabilized desktop axe 4.10.3 scan independently flagged the log paragraph and two chart/table toggle buttons in Statistics.

**Conditions and effects** — Default Bootstrap light palette and custom log styles are loaded. Low-vision users may miss an icon-only action or log state. Credential checks and log diagnosis become harder.

**Verification** — Run test_source_color_pairs; inspect the default light-theme Accounts and Logs pages in the manual sequence. Related cases or evidence: test_source_color_pairs · AT-common-6 · browser_probe.cjs: stats and logs WCAG color-contrast results.

**Repair** — Use an outline/icon color meeting 3:1 on its background and log status text meeting 4.5:1. Verify hover/focus/disabled and forced-color states. Pair the icon with visible action text that meets text contrast requirements.

**Implementation and regression gate** — Low complexity. Do not reduce focus visibility when changing button colors. Default non-text indicators meet 3:1, normal status text meets 4.5:1, and rendered checks cover the supported states.

[w3.org · contrast-minimum](https://www.w3.org/TR/WCAG22/contrast-minimum) · [w3.org · non-text-contrast](https://www.w3.org/TR/WCAG22/non-text-contrast) · [raw.githubusercontent.com · _variables.scss](https://raw.githubusercontent.com/twbs/bootstrap/v5.3.3/scss/_variables.scss)

## P3 · Low

No confirmed findings at this severity.

## Suspected issues

### IO-01 · Exceptional download cleanup may close a descriptor that another thread has acquired

**P2 · I/O ownership · Medium confidence · Suspected, requiring further verification.**

**Source** — zoom_api.py:253-288.

The stream transfers ownership of a descriptor into os.fdopen. After that context closes it, the outer exception handler can close the same numerical descriptor again.

**Evidence** — Source tracing confirmed two cleanup owners on exceptions after fdopen. A cross-thread reuse in the interval is possible; no unrelated descriptor loss was observed.

**Conditions and effects** — An exception after fdopen closes the descriptor, then another thread acquires the same descriptor number before the outer cleanup runs. A separate concurrent I/O operation could fail unexpectedly. An intermittent I/O failure would be difficult to attribute to the original transfer.

**Verification** — Review descriptor ownership across the stream context, size read and replace failures. The current offline interruption test covers temp cleanup only. Related cases or evidence: test_interrupted_stream_cleans_stage.

**Repair** — Give the open file one owner, use an explicit handoff and ensure outer cleanup unlinks only its own staging path. Manage the created file directly as a named temporary file and define its lifetime explicitly across platforms.

**Implementation and regression gate** — Low complexity. Windows may disallow replacing or deleting an open file; retain cleanup for failures before streaming starts. Instrument descriptor ownership during pre-open, mid-stream and post-close failures; each allocated descriptor is closed by its owner exactly once.

[docs.python.org · os.html#os.fdopen](https://docs.python.org/3.13/library/os.html#os.fdopen)

## Maintenance details from source inspection

The Flask module initializes dotenv, encryption, configuration migration and SQLite at import, which complicates WSGI and isolated tests. The worker mixes transport, filenames, database state, participant analytics, retries and reporting in a single routine. The recording API helper duplicates the worker’s M4A selection. Additional unused code includes the login_required decorator, strict file-size helper, unraised ZoomRateLimitError and unused daily_stats table. Preserve public callers and legacy JSON support while moving ownership into explicit operations. The dashboard suppresses archive-stat exceptions and can display zero totals on failed storage reads. The path picker launches Tk on the server and can tie up a request for 120 seconds; service/headless deployments should support direct text input with actionable errors. Stats exports and protected logs also need distinct privacy controls. See the specialist findings above and the [static check triage](TEST-RESULTS.md).

The synthetic benchmarks support bounded incremental reads and avoiding unnecessary attendance calls. They do not establish a need for a distributed worker system. [Performance review](PERFORMANCE-REVIEW.md)
