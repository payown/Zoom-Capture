# Verification of original findings

At `0067367`, **23 of 48** confirmed findings meet their locally verifiable acceptance conditions, **16 remain unresolved**, and **9 await external acceptance**. IO-01, originally suspected, is resolved locally and counted separately. The original 48 comprise 5 P0, 20 P1 and 23 P2 findings. Four optional enhancements were excluded. The remediation tracker’s 39/9/0 is a baseline for comparison.

A local resolution applies to the original failure on the supported test topology. An unresolved finding has a counterexample or a material missing implementation. An external finding has relevant local controls but lacks the specified independent environment or user evidence. A related new defect can change broader readiness even when the original mechanism was removed. This distinction matters for ARC-03 and the physical restore defect, and for UI-06 and JSON download delivery.

[Original defect evidence and acceptance](../audit/FINDINGS.json) · [Remediation claims](../remediation/FINDINGS-STATUS.md) · [Independent test record](TEST-RESULTS.md) · [Independent failure mechanisms](NEW-FINDINGS.md)

## ARC-01 · Account archive discovery addresses one user and uses an unsupported S2S alias

**Pending external acceptance · P0.** The S2S request now names a host and can enumerate two fixture hosts, including continuity after an email rename. The connection test exercises list access. Tenant inventory and actual grants remain open. Separate-track coverage is an additional limitation.

**Original acceptance.** Two distinct hosts on one account both appear in the archive inventory and failures identify which discovery scope or host was unavailable.

- Explicit IDs or paginated active roster. Check recording permission per host and require canonical identity continuity. `zoom_api.py`, `scheduler.py`, `discovery_state.py`
- **Regression checked.** test_explicit_host_mismatch_fails_closed_and_email_rename_reuses_canonical_object. Related independent records include DISC-01, DISC-02.

## ARC-02 · Daily discovery advances past delayed, failed and offline dates

**Unresolved · P0.** The recent overlap finds a late sibling and the forward cursor catches up after an outage. In discovery_checks, a failed historical day fell below the moving floor, stayed invisible on eight later runs and downloaded immediately on a manual date run. Known pending files also strand when a host leaves the roster.

**Original acceptance.** A delayed file, late sibling, account outage and multi-day process outage all archive without a manual date selection while Zoom still retains the files.

- Maintain per-host contiguous forward checkpoints, overlap, retained pending identities and a rotating historic sweep. `discovery_state.py`, `scheduler.py`
- **Regression checked.** test_catchup_after_outage_and_reconcile_delayed_sibling. Related independent records include DISC-03, DISC-04.

## ARC-03 · Different recording IDs share one destination and can be skipped or overwritten

**Resolved locally · P0.** Equal-size segments, same-title collisions and repeated captures retain distinct destination paths and verified IDs. The original filename/size shortcut is resolved locally. PRES-04 is a different restore-only defect where two names share physical storage.

**Original acceptance.** Every distinct ID has a distinct verified archive object, repeat runs change no verified bytes, and all ambiguous legacy files remain intact.

- Scope identity to account, host, occurrence and file. Reserve readable identity-suffixed destinations without replacing prior bytes. `archive_store.py`, `file_manager.py`
- **Regression checked.** test_distinct_scoped_ids_and_segments_with_equal_size. Related independent records include PRES-04.

## ARC-04 · Failed downloads delete a pre-existing recording

**Resolved locally · P0.** The transfer and recovery tests compare actual predecessor bytes after failed writes and validation. The independent interruption sequence checked a separately published tone after every child exit. Loss of a completed private stage before its receipt is a distinct boundary under ARC-13.

**Original acceptance.** An existing verified file is byte-identical after HTTP, ENOSPC, permission and validation failures or competing writers.

- A failed attempt only cleans its private stage. Pre-existing files survive transfer, disk and validation failures. `archive_store.py`, `zoom_api.py`
- **Regression checked.** test_existing_recording_survives_transfer_and_disk_errors. Related independent records include PRES-01.

## ARC-05 · A recording with no decodable audio can be reported and indexed as complete

**Unresolved · P1.** The suite rejects zero-packet, empty, damaged, video-only and wrong-size inputs. With no source size, a playable first fragment still passed full decode to its own EOF and was published. The source fixture's independently measured duration exposes missing audio.

**Original acceptance.** A zero-packet, truncated, HTML, JSON, empty or known-size-mismatched candidate never increments successful downloads; a valid file passes and remains readable after restart.

- Reject truncated containers, invalid size and media without usable decoded audio before publishing. `file_manager.py`, `archive_store.py`
- **Regression checked.** test_video_without_audio_is_rejected; test_corrupt_empty_non_audio_and_misreported_size. Related independent records include PRES-02.

## ARC-06 · Download flags suppress recovery when the archive file is absent

**Unresolved · P1.** A same-root move with one matching hash and the first relocation with bytes present both work. An empty first scan at a replacement root followed by restoration of the exact known bytes left the object pending. A standalone refresh also reported a missing object as verified.

**Original acceptance.** Lost or inaccessible local content produces an actionable status; a moved, verified file can be re-associated without renaming it or downloading it again.

- Reconcile actual bytes and current source size against receipts. Repair missing files and account for a root change or an unambiguous move. `archive_store.py`, `scheduler.py`, `stats_manager.py`
- **Regression checked.** test_changed_source_size_survives_restart_relocation_and_retry; test_verified_counts_follow_ledger_and_configured_root. Related independent records include PRES-03, PRES-04, PRES-05.

## ARC-07 · Download All stops after two empty months even if older recordings remain

**Resolved locally · P1.** The bounded history run walks fixed windows through two empty months, retains dates and shows interval outcomes. The failed historic-window retry defect in ARC-02 limits automatic coverage between explicit history runs.

**Original acceptance.** A January recording is recovered through two empty months. The interface identifies the exact verified date span and incomplete intervals.

- Walk every interval to the configured inclusive horizon even across empty months. `discovery_state.py`, `scheduler.py`
- **Regression checked.** test_sparse_historical_scan_reaches_named_start. Related independent records include DISC-04.

## ARC-08 · Malformed or partial discovery responses can discard work or report an empty success

**Unresolved · P1.** Valid siblings survive malformed records and legitimate continuation pages are consumed. A contradictory page count with no total or continuation nevertheless committed an empty-success checkpoint in the independent fixture.

**Original acceptance.** No incomplete page marks an interval complete; a malformed file does not suppress a valid sibling; absent IDs cannot produce completed entries.

- Persist valid siblings and pages, detect malformed records, repeated pages and failed continuation. Incomplete windows remain eligible. `zoom_api.py`, `scheduler.py`
- **Regression checked.** test_malformed_file_does_not_hide_ready_sibling; test_page_failure_preserves_prior_items_and_exposes_incompleteness. Related independent records include DISC-02, DISC-07.

## ARC-09 · Media retries repeat stale URLs or credentials and disregard provider backoff

**Pending external acceptance · P1.** The HTTP fixture verifies one renewal, reacquisition of a changed locator, redacted failure and the offered delay. A tenant-signed URL and regional delivery still need verification. The separate pre-file discovery cooldown defect lacks a scheduled retry.

**Original acceptance.** A stale credential or locator can recover using fresh data, retry scheduling respects a 120-second server delay, and unrecoverable files are visible by identity.

- Renew authentication, refresh expired locators by stable file ID and persist provider cooldowns. `zoom_transport.py`, `zoom_api.py`, `scheduler.py`, `discovery_state.py`
- **Regression checked.** test_media_locator_refresh_and_scoped_stats; test_provider_cooldown_survives_restart_and_other_account_finishes. Related independent records include DISC-05.

## ARC-10 · Participant collection treats incomplete pages as complete and misaddresses some instances

**Unresolved · P2.** The encoded occurrence route and ordinary pagination are corrected, and the failure path preserves an earlier attendance snapshot. An inconsistent final-page signal returned a participant prefix as complete. Native grants also remain unqualified.

**Original acceptance.** Slash-containing instances use the documented encoding; a later page error leaves prior verified attendance intact and reports incomplete.

- Encode occurrence UUIDs per Zoom rules. Preserve complete attendance snapshots; incomplete pagination remains retryable. `zoom_api.py`, `stats_collector.py`, `scheduler.py`
- **Regression checked.** test_participant_encoding_and_atomic_failure; test_empty_complete_snapshot_cached_but_failed_fetch_retried. Related independent records include DISC-07.

## ARC-11 · Segment storage date silently uses meeting start rather than the file start

**Unresolved · P2.** The independent cross-midnight fixture landed in the correct segment-date directory. The provider table kept two dates, the reporting row kept meeting start, and a query for the segment day returned no meeting. The original requirement included access to both instants and lookup by segment date.

**Original acceptance.** Cross-midnight files expose both timestamps and are searchable under their actual segment day; storage and UI follow the documented date policy.

- Use segment start in UTC for archive placement with meeting-start fallback. Preserve the meeting day for source discovery. `scheduler.py`, `discovery_state.py`
- **Regression checked.** test_catchup_after_outage_and_reconcile_delayed_sibling; test_two_hosts_siblings_partial_second_page_and_repeat.

## ARC-12 · Filename character truncation can still exceed filesystem byte limits

**Resolved locally · P2.** The name builder truncates normalized UTF-8 by bytes before adding the identity suffix. The long-title test covers valid multibyte boundaries and reserved components. Qualification of total path length and mount-specific limits remains necessary.

**Original acceptance.** A multibyte title at or beyond component limits archives uniquely on supported filesystems and the full original title remains accessible.

- Normalize filenames, reserve byte budgets for identity suffixes, and protect reserved device names. `file_manager.py`, `archive_store.py`
- **Regression checked.** test_unknown_long_titles_and_directory_components.

## ARC-13 · Abrupt termination leaves stages and can bypass validation on restart

**Unresolved · P1.** Process death at committed writing, validated, published and verified boundaries was recoverable on local storage. Killing the worker just before the validated SQL transition, or aborting that transition, made cleanup retire a complete private copy. Recovery required a still-accessible upstream.

**Original acceptance.** Forced stops at write, validate, publish and commit converge to one verified object or a visible pending retry and never delete earlier verified bytes.

- Persist ownership, validation and publication transitions. Restart recovers or restages interrupted attempts under native locks. `archive_store.py`, `zoom_api.py`
- **Regression checked.** test_abrupt_child_exits_and_competing_processes; test_sql_failure_after_publication_recovers_without_retransfer. Related independent records include PRES-01, PRES-03.

## CFG-01 · Concurrent settings and account edits can erase each other

**Resolved locally · P1.** The process lock spans the read, mutation and replacement. Two spawned writers preserved independent settings in operator_rehearsal. The web tests also require field conflicts to return 409 and independent edits to merge. Legacy whole-snapshot imports retain their documented replacement semantics.

**Original acceptance.** Parallel writers in threads and processes preserve unrelated changes and generate visible conflicts for incompatible edits.

- Hold the cross-process lock across complete mutations, including normalized name conflicts and first-owner enrollment. `config_manager.py`
- **Regression checked.** test_threads_and_processes_preserve_mutations; test_duplicate_account_names_are_atomic_for_add_and_edit; test_conflicting_edits_return_409_but_nonoverlapping_updates_merge.

## CFG-02 · Invalid configuration can prevent startup or silently diverge from the active schedule

**Unresolved · P1.** Malformed JSON and rejected settings preserve the predecessor in the published tests. Removing config.json from populated synthetic state made check-config create an empty configuration and report success alongside the old recording history. An administrator cannot rely on this check during partial restore.

**Original acceptance.** Valid legacy and unknown fields round-trip. Invalid payloads return field errors and preserve both the old file and active schedule. Corrupt files are preserved for recovery.

- Validate schema, time and zone before saving. Preserve damaged originals, name recovery actions, and expose clock errors. `config_manager.py`, `app.py`, `service.py`, `worker_runtime.py`
- **Regression checked.** test_corrupt_file_preserved_and_invalid_settings_rejected; test_invalid_settings_preserve_active_schedule. Related independent records include OPS-R2, OPS-R3.

## DB-01 · Startup migration discards unmigrated entries and freezes incomplete metadata

**Unresolved · P1.** Interrupted DDL rolled back twice with the old row intact, and ordinary imports are repeatable. Competing path hints for one legacy identity produced no conflict warning, and an originally legal null file ID stopped every migration attempt. The existing happy-path restore checks do not cover either case.

**Original acceptance.** Originals survive failures and rollback. Seed conflicts, corrupt entries and repeated imports yield exact accepted, unresolved and verified counts.

- Use a repeatable SQLite transaction for schema upgrade and merge valid JSON history idempotently without discarding unaccepted entries. `stats_manager.py`
- **Regression checked.** test_repeatable_old_database_migration; test_legacy_rows_enriched_and_invalid_source_retained. Related independent records include PRES-06, OPS-R1.

## DB-02 · Statistics count file rows and attendance joins as independent meetings

**Resolved locally · P2.** Fixture totals group by account and occurrence before summing and joining. Tests verify 60 minutes for two equal-duration meetings, 60 attendance seconds, partial-download reporting and the last UTC day. A synthetic reused file ID remains outside the provider's stated uniqueness contract.

**Original acceptance.** The fixture yields 60 meeting-minutes and 60 attendance-seconds; filtered exports and UI agree on complete, partial and boundary-day rows.

- Aggregate by account and meeting before sum or join. Cache whole attendance snapshots; require all eligible M4A rows verified for a meeting. `stats_manager.py`, `stats_collector.py`
- **Regression checked.** test_account_scoped_identity_meeting_duration_and_csv; test_participant_snapshot_idempotent_filtered_and_expired.

## DB-03 · Web readers and background writers share one SQLite transaction context

**Resolved locally · P2.** Independent readers use separate connections, the uncommitted-delete test sees the original rows, and interrupted schema changes roll back as a unit. The native SQLite WAL version needs separate qualification even with correct application transaction ownership.

**Original acceptance.** A second reader cannot see an uncommitted batch. Concurrent claims, commit failures and rollbacks affect only their owner.

- Use short-lived connections and transactions scoped to each reader or writer. `stats_manager.py`, `worker_runtime.py`, `archive_store.py`
- **Regression checked.** test_readers_do_not_see_uncommitted_writes; test_process_ownership_and_abandoned_run. Related independent records include PRES-07.

## DEP-01 · Dependency ranges admit publicly affected builds and cannot reproduce a deployment

**Unresolved · P1.** A clean Windows install and dependency checks succeeded. All 33 exact Python pins and the npm lock had zero active registry matches. Python installs have no project-approved artifact hashes, the native SQLite build is in an affected range and the target decoder is unqualified. Version pinning alone falls short of the original acceptance criterion.

**Original acceptance.** A clean supported environment resolves to the approved inventory with verified hashes. Each actionable advisory is patched or has a named, time-bound exception and verified exposure analysis.

- Pin the runtime graph, upgrade affected distributions, review each historical advisory and check the clean environment. `requirements.txt`, `tools/check_dependencies.py`, `docs/remediation/DEPENDENCY-REVIEW.md`
- **Regression checked.** 33 official PyPI release lookups (31 runtime, 2 test-only), npm audit, pip check and corrected suite in isolated environment. Related independent records include PRES-07.

## OPS-01 · A restarted scheduler advertises future jobs that its executor rejects

**Unresolved · P1.** Start, stop and restart work in the ordinary clock test. A failed worker start consumed the scheduled date. A busy job crossing midnight left no scheduled occurrence to run. The next successful clock tick could clear health without dispatching it.

**Original acceptance.** Multiple stop/start cycles each dispatch exactly one due job. An injected executor failure marks scheduler unhealthy.

- Start, stop and re-enable the durable owner clock. Report actual owner/heartbeat and failed dispatch. `worker_runtime.py`
- **Regression checked.** test_scheduler_restart_and_single_dispatch_each_day; test_dispatch_failure_exposes_unhealthy_clock. Related independent records include DISC-06.

## OPS-02 · Manual and scheduled runs can write concurrently and mask active work

**Resolved locally · P1.** For the supported shared local state DB, two contenders and a scheduled tick could not release the current owner's run lock. Status stayed running until the owner finished. Independent databases are separate ownership domains and require operational isolation.

**Original acceptance.** Submit concurrently from two clients and a scheduled tick in two workers. Each identity has one owner, each accepted run a durable terminal state.

- Acquire the native run lock before dispatch, persist selected work and recover ownerless jobs. Workers use one configuration snapshot. `worker_runtime.py`, `scheduler.py`
- **Regression checked.** test_process_ownership_and_abandoned_run; test_busy_clock_dispatches_once_after_manual_completion. Related independent records include DISC-06.

## OPS-03 · Success timestamps and logs cannot reconstruct account coverage

**Unresolved · P1.** Run histories and IDs survived restart. When a host disappeared, a retained waiting file coexisted with two successful empty retries and an updated account-success indicator. The status did not tell the operator which item remained at risk.

**Original acceptance.** Zero-result success, partial, failed, skipped and unknown remain distinguishable across restart and can be traced from run to file.

- Persist attempted, active, fully successful, failed, waiting and partial results with per-host intervals and error categories. `worker_runtime.py`, `scheduler.py`, `discovery_state.py`
- **Regression checked.** test_no_roster_auth_failure_and_known_empty_are_distinct; test_undue_retry_and_missing_availability_never_become_empty_success. Related independent records include DISC-03, PRES-05.

## OPS-04 · Daily logger keeps an obsolete directory and can fail after success is published

**Resolved locally · P2.** Changing the log path affected the next job, and final status reflected a failed write. Tests exercise rotation and attachment checks. Loss of both log and SQLite storage necessarily limits what the process can persist.

**Original acceptance.** Old handlers close, the new path receives the next entry, rotation remains browsable and failure to persist a result is visible.

- Choose current log directory per job, rotate by size and record a log-write failure before publishing terminal status. `worker_runtime.py`, `log_storage.py`
- **Regression checked.** test_logging_reconfiguration_and_failure; test_unexpected_daily_or_rotated_log_attachment_is_preserved.

## OPS-05 · Web process ownership makes unattended deployment fragile

**Pending external acceptance · P1.** The temporary Waitress service started on loopback, stopped, and released its scheduler lock. The unit/plist tests parse configuration and mock shutdown. Native boot, TERM during active work, supervisor restart and target service ACLs still require observation.

**Original acceptance.** Native service boots, web restarts, multi-worker requests and TERM during staging leave exactly one owner; a stale heartbeat is visible.

- Remove import-time initialization. Run Waitress with a service-owned clock, OS locks, bounded requests and orderly shutdown. `service.py`, `app.py`, `worker_runtime.py`, `services/`
- **Regression checked.** test_server_loopback_shutdown; test_process_ownership_and_abandoned_run. Related independent records include OPS-R3.

## OPS-06 · Wall-clock schedule and archive dates lack an explicit timezone policy

**Resolved locally · P2.** The deadline tests cover both US zones, spring gaps, fall folds, leap day and year-end. An ordinary restart with the same local date deduplicates dispatch. A missed occurrence across midnight remains separately open under OPS-01.

**Original acceptance.** Both US zones, both DST transitions, leap day and year rollover produce a documented schedule and complete source interval.

- Configure an IANA zone for one dispatch per local date; use UTC provider and segment dates. `config_manager.py`, `worker_runtime.py`, `scheduler.py`
- **Regression checked.** test_gap_fold_leap_and_year_boundary; test_scheduler_restart_and_single_dispatch_each_day.

## PERF-01 · A dashboard request synchronously scans and stats the entire archive

**Unresolved · P2.** Patched filesystem-walk tests and endpoints show dashboard reads use the index. The physical scan removes a missing legacy path, but scanning after loss of a verified file still reports a new inventory timestamp and the old verified count. The full refresh acceptance condition fails.

**Original acceptance.** Repeated dashboard reads perform no per-recording filesystem calls; rescans pick up manually added/removed files and expose the most recent successful inventory timestamp.

- Dashboard summary and inventory pages query the index. Physical scans happen in archival work or the explicit scan command. `app.py`, `archive_store.py`
- **Regression checked.** test_summary_and_browsing_never_walk_physical_archive; test_unscanned_root_and_completed_scan_are_distinguishable. Related independent records include PRES-05.

## PERF-02 · Optional attendance requests precede media processing on every repeated scan

**Unresolved · P2.** Completed attendance snapshots are cached. The existing two-account test uses only half the available slots. In the five-account check, four blocked optional attendance calls delayed the fifth account's first media listing until released.

**Original acceptance.** Reprocessing 100 already-archived meetings with verified attendance produces zero new participant reads unless a refresh is due. Unavailable attendance cannot delay publication of ready audio.

- Move optional attendance after media, opt in explicitly and cache successful snapshots including empty ones. `stats_collector.py`, `scheduler.py`, `stats_manager.py`
- **Regression checked.** test_slow_account_isolated_and_participant_work_runs_after_media. Related independent records include DISC-08.

## PERF-03 · Log viewing and optional refresh rebuild the entire daily response

**Resolved locally · P2.** The API returns a bounded page or an unchanged version and exposes older and full content across rotation. Independent browser work found a recovery defect when an unchanged response follows a failed poll. The original unbounded-read defect is locally resolved.

**Original acceptance.** Loading or refreshing an unchanged large log sends a bounded or empty response; older lines and the full download remain accessible, including across rotation.

- Bound log reading by bytes, page older output and detect unchanged rotating logs on refresh. `app.py`, `static/js/`, `templates/logs.html`
- **Regression checked.** test_log_pages_rotate_and_bound_reads. Related independent records include AX-02.

## QA-01 · The baseline has no executable regression suite or CI gate

**Pending external acceptance · P2.** The permanent suite and a six-cell CI definition exist. The full test command actually ran on Windows. A remote matrix run and evidence that deliberately breaking the required invariants fails CI were unavailable at this local-only tip.

**Original acceptance.** A clean checkout runs regression tests on supported Python versions in CI; deliberately breaking collision/validation/catch-up guarantees fails CI.

- Add isolated regression, integration, fault injection, multi-process and browser checks plus credential-free CI configuration. `tests/`, `.github/workflows/`, `requirements-dev.txt`
- **Regression checked.** Complete suite and browser run in TEST-RESULTS.md.

## SEC-01 · Service templates accept a publicly known session signing key

**Resolved locally · P0.** Both native service templates omit the public literal. Random per-install keys persist and the original placeholders fail validation. Separate installations receive different keys. Previously provisioned external secrets still require operator rotation.

**Original acceptance.** Key validator rejects every shipped template and accepts a generated key. Existing sessions become invalid on rotation. No secret appears in service metadata or logs.

- Remove distributed public signing keys. Generate a durable owner-only per-install key or validate an administrator-provided secret. `runtime_secrets.py`, `service.py`, `services/`
- **Regression checked.** test_units_use_service_identity_and_no_public_keys.

## SEC-02 · First-run ownership and dashboard credentials cross a plaintext network boundary

**Pending external acceptance · P1.** The standalone WSGI service bound loopback. Flask route tests cover owner-code enrollment, HTTP rejection and secure-cookie behavior. Real TLS termination, the proxy's allowed hosts and header handling remain installation-specific.

**Original acceptance.** Fresh install permits owner enrollment only. Remote mode requires TLS, emits secure cookie/HSTS as appropriate and cannot be reached through an unmanaged plaintext listener.

- Require local owner code, CSRF and a password for enrollment. Bind loopback and enforce secure remote transport and protected cookies. `runtime_secrets.py`, `app.py`, `service.py`, `services/`
- **Regression checked.** test_owner_csrf_transport_and_secret_mask; test_secure_cookie_and_persistent_tab_tokens.

## SEC-03 · Missing or invalid encryption keys silently change credential handling

**Resolved locally · P1.** With the generated key removed or replaced by a different valid key, a fresh manager refused the protected data and preserved ciphertext. Restoring the exact key recovered the test account. The legacy-environment-key restore worked too. Losing every matching key requires reissuing provider credentials.

**Original acceptance.** Unset, invalid, wrong and rotated keys yield explicit safe outcomes. A backed-up configuration and matching key restore synthetic accounts without revealing a secret.

- Encrypt plaintext credentials on upgrade. Preserve original ciphertext and refuse incorrect or unavailable keys. `runtime_secrets.py`, `config_manager.py`
- **Regression checked.** test_keys_are_stable_and_fail_closed; test_secret_directory_is_synced_before_migrating_plaintext.

## SEC-04 · Archive directory components and the path write probe can affect unrelated files

**Pending external acceptance · P1.** Component/path checks, exclusive temporary probes and singly linked log opens address the original local defects. Regressions verify predecessor contents. POSIX, junction, ACL and target storage behavior across the intended deployment are still open.

**Original acceptance.** Names cannot escape the selected root on Windows/POSIX. Path testing preserves every pre-existing file, handles concurrent checks and respects the configured link policy.

- Constrain archive paths, refuse links/junctions and storage-boundary changes, sanitize path components and use a unique write probe. `file_manager.py`, `archive_store.py`, `app.py`, `log_storage.py`
- **Regression checked.** test_root_below_linked_parent_refused_even_if_leaf_is_regular; test_writable_probe_preserves_existing_file; test_unexpected_daily_or_rotated_log_attachment_is_preserved.

## SEC-05 · The dashboard password verifier uses one fast hash

**Resolved locally · P2.** The replacement uses Werkzeug's salted password verifier and compare-and-swap for a verified legacy hash. The independent restore actually logged in through both versions and checked that the new verifier differed. Rolling back requires the old config snapshot.

**Original acceptance.** Both legacy migration and newly set password verification pass. Verifier parameters are stored, adjustable and independent salts are used.

- Use a slow salted verifier, verify legacy hashes and upgrade under compare-and-swap after successful authentication. `app.py`, `config_manager.py`
- **Regression checked.** test_legacy_login_migrates_once_and_resets_session.

## SEC-06 · Editable account names are embedded in executable event-handler text

**Resolved locally · P2.** Account labels flow through escaped templates and textContent with static listeners. The browser fixture exercises a punctuation-bearing name and dialog behavior under the application's CSP. No active attack probing was needed to inspect the rendering change.

**Original acceptance.** Names with quotes, Unicode and punctuation appear literally. Browser source contains no executable interpolation of account names.

- Carry account data through escaped text/data and event listeners. Avoid interpolating editable names into executable handlers. `templates/accounts.html`, `static/js/`, `app.py`
- **Regression checked.** test_owner_csrf_transport_and_secret_mask; browser workflow.

## SEC-07 · Upstream errors and recording URLs can enter logs and job status

**Resolved locally · P2.** The token and requests failure tests assert that synthetic sensitive context is absent from exceptions. Transport and worker code use safe categories or fixed messages, while job reports retain operational identifiers. Proxy and host logs remain outside this result.

**Original acceptance.** Synthetic error sentinels are absent from every log/status sink and safe failure categories remain visible.

- Propagate safe categories and expected scope, omit upstream bodies, grant data and authenticated URLs. `zoom_transport.py`, `zoom_api.py`, `scheduler.py`, `worker_runtime.py`
- **Regression checked.** test_authentication_errors_exclude_upstream_body; test_request_exception_excludes_private_context.

## SEC-08 · Spreadsheet exports treat imported meeting and participant text as cell content

**Pending external acceptance · P2.** Text-cell protection is centralized and the CSV reader regression verifies the prefixed exported value. JSON returns the underlying text. The original acceptance criterion also calls for importing the output into supported spreadsheet applications, which was not exercised.

**Original acceptance.** Imported text remains inert and legible in supported spreadsheet apps; JSON retains the original text.

- Neutralize formula-prefixed string cells in CSV exports, preserving JSON data and numeric cells. `stats_manager.py`
- **Regression checked.** test_account_scoped_identity_meeting_duration_and_csv.

## SEC-09 · Attendance data persists by default without retention or sidecar safeguards

**Unresolved · P2.** Collection defaults off, old meetings are excluded at selection, and snapshot/purge checks remove eligible rows when invoked. The purge is tied to startup, a settings change or a job reaching usable storage. A continuously running, paused service can retain expired attendance. Backup disposal and target ACLs also remain open.

**Original acceptance.** Archive works with attendance disabled. Purging removes eligible attendance from active storage and backup policy is explicit. All runtime database files are excluded from Git.

- Attendance defaults off, has retention and account boundaries; exclude DB sidecars, logs and archives from Git and protect the state directory. `stats_manager.py`, `config_manager.py`, `scheduler.py`, `app.py`, `.gitignore`, `services/`
- **Regression checked.** test_participant_snapshot_idempotent_filtered_and_expired; ignored path checks. Related independent records include PRIV-01.

## SEC-10 · CSRF rotation invalidates further actions on a long-lived page

**Unresolved · P2.** Long-lived signed sessions and multiple tabs now pass the route checks without rotating a valid CSRF token. The original acceptance calls for accessible reauthentication after expiry. The real account dialog stranded its sign-in link outside the modal and lost entered fields on dismissal.

**Original acceptance.** Time-controlled tests cover before/after expiry, login, setup, logout, two tabs and successive mutations with an accessible recovery message.

- Keep valid-session CSRF tokens usable across long-lived tabs and rotate authentication context on sign-in. Reject invalid tokens before mutation. `app.py`, `static/js/`
- **Regression checked.** test_secure_cookie_and_persistent_tab_tokens; test_legacy_login_migrates_once_and_resets_session; test_session_lifetime_multiple_tabs_and_csrf_reauthentication. Related independent records include AX-01.

## SEC-11 · Bearer authorization is bound to HTTPS but not the initial download origin

**Pending external acceptance · P2.** The transport test checks actual headers on the mocked first and redirected request, boundary validation and the absence of an off-origin bearer. Legitimate regional and signed CDN delivery needs the intended tenant.

**Original acceptance.** Mocked legitimate regional/CDN flows transfer successfully. Unknown origins and disallowed redirects receive no bearer and produce an actionable error.

- Restrict initial media host and TLS scheme, validate each redirect and remove bearer authorization after an origin change. `zoom_api.py`, `zoom_transport.py`
- **Regression checked.** test_regional_and_signed_cdn; test_unauthorized_destinations_rejected_and_redacted.

## UI-01 · Manual completion, authentication errors and path-test results lack an announcement

**Pending external acceptance · P1.** Chrome exposed the persistent result and details region. Spoken success, failure and terminal announcements once per relevant job require human assistive-technology sessions.

**Original acceptance.** Blind testers hear relevant success or failure once and can navigate to the full details. A spinner alone cannot satisfy the test.

- Use persistent status and alert regions for completion, authentication, permission and path results. `app.py`, `templates/`, `static/js/`
- **Regression checked.** tests/test_web.py; browser workflow. Related independent records include AX-01, AX-02.

## UI-02 · Progress polling can stop reflecting work without telling the operator

**Resolved locally · P1.** Idle detection, stale feedback, reconnection and exact-job selection passed the browser fixture. The additional 61-minute simulated clock advance retained the right job through partial completion.

**Original acceptance.** An idle page discovers new work; the UI marks interrupted status stale; a long synthetic job remains trackable past an hour; reconnect shows the correct final result.

- Poll durable job identity through active, stale, reconnected and terminal states. Expose last update and leave focus with the user. `worker_runtime.py`, `static/js/`, `templates/`
- **Regression checked.** tests/test_web.py; browser workflow.

## UI-03 · Manual run silently disregards individual account exclusions

**Resolved locally · P1.** The browser checked mixed, full, empty and disabled selections. The route test verifies the actual worker submission IDs and rejects unavailable accounts. No live tenant was necessary to validate selection.

**Original acceptance.** Visual and accessible check states match the exact IDs received by the worker for full, partial, empty and disabled-account selections.

- Submit the exact selected IDs. Reject empty, unknown and disabled selections; display the accepted roster. `app.py`, `templates/manual_run.html`, `static/js/`, `worker_runtime.py`
- **Regression checked.** test_selected_accounts_reach_worker_and_disabled_rejected; browser workflow.

## UI-04 · Account validation and secret requirements are difficult to identify from the form

**Resolved locally · P2.** The first invalid field received focus and linked error text after a failed save. Edit-to-Add reset the secret requirement. The expired-session failure is recorded separately under SEC-10.

**Original acceptance.** A failed save identifies and focuses the first error. Edit and Add both communicate the correct secret requirement before input.

- Associate credential guidance with inputs, initialize edit/add requirements and focus invalid fields. `templates/accounts.html`, `static/js/`
- **Regression checked.** tests/test_web.py; browser workflow. Related independent records include AX-01.

## UI-05 · Several spoken control names differ from their visible labels

**Resolved locally · P2.** The reviewed controls use visible labels, and both chart toggles name their sections, actions and expanded states. Name checks and actual keyboard activation support the original scoped correction.

**Original acceptance.** Every tested accessible name contains its visible label; both display controls identify their chart, current state and next action.

- Use visible labels for controls and identify each chart/table toggle and its state. `templates/base.html`, `templates/manual_run.html`, `templates/stats.html`, `static/js/`
- **Regression checked.** browser workflow and rendered templates.

## UI-06 · The statistics filters and exported result scopes disagree

**Resolved locally · P2.** Account/date bounds, the final UTC day and matching monthly JSON/CSV rows passed. The JSON download link navigates away despite its label, a separate delivery issue.

**Original acceptance.** Selected-account exports exclude the other fixture account. End-date timestamps are included; JSON and CSV rollups agree; labels identify any global totals.

- Apply account and date bounds to scoped views and exports, label all-time panels, and align JSON/CSV monthly granularity. `stats_manager.py`, `app.py`, `templates/stats.html`, `static/js/`
- **Regression checked.** test_account_scoped_identity_meeting_duration_and_csv; stats route regressions; test_filters_match_monthly_and_meeting_exports_on_final_day. Related independent records include AX-03.

## UI-07 · Closing an account Edit or Delete dialog loses the app’s link to its triggering control

**Resolved locally · P2.** Cancel and Escape restored the invoking control. The additional deletion check actually removed a disposable account and focus went to the adjacent surviving action. Native screen-reader cursor placement remains a staging check.

**Original acceptance.** Escape, Cancel and Close return to the invoking button; after removal focus reaches an appropriate surviving control.

- Return focus to the invoking account control on dismissal or to a surviving logical control after deletion. `templates/accounts.html`, `static/js/`
- **Regression checked.** browser keyboard regression.

## UI-09 · Low contrast affects chart/table controls, connection testing and log status

**Resolved locally · P2.** The original chart, connection and log text targets have revised contrast and redundant text. The new browser run found no axe failures but left three different modal elements indeterminate. Their actual contrast and forced-colors behavior need measurement.

**Original acceptance.** Default non-text indicators meet 3:1, normal status text meets 4.5:1, and rendered checks cover the supported states.

- Correct action and log-state contrast and provide visible text indicators. `static/css/`, `templates/logs.html`, `templates/stats.html`, `templates/accounts.html`
- **Regression checked.** automated browser accessibility scans.

## IO-01 · Exceptional download cleanup may close a descriptor that another thread has acquired

**Resolved locally · P2 · originally suspected.** The transfer context now owns the descriptor. The stream-error regression asserts no raw os.close call on that path and can unlink the fixture afterward. Despite the tracker wording, it does not instrument a second descriptor. Historical collateral closure remains unobserved. The independent preservation probe retained a separate sentinel descriptor across pre-open, stream and post-close errors.

**Original acceptance.** Instrument descriptor ownership during pre-open, mid-stream and post-close failures; each allocated descriptor is closed by its owner exactly once.

- Remove the second raw descriptor close after ownership moves to a context manager. A fault test verifies an independent descriptor remains usable. `zoom_api.py`, `tests/test_archive_transfer.py`
- **Regression checked.** test_failures_leave_handle_reusable_no_double_close.
