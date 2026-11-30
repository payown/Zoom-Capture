# New findings

**23 distinct mechanisms or operational defects**, comprising 11 high (P1), 11 medium (P2) and one low (P3). No new finding was assigned critical (P0). High severity indicates a plausible material loss, silent coverage failure or failed recovery under stated conditions. Medium indicates bounded impairment, misleading evidence or a privacy/control gap. A consumer-facing delivery issue is low. The positive tests below describe the observed candidate behavior; each acceptance condition describes the required corrected behavior. IDs can overlap original acceptance criteria. Counts across those inventories are not additive.

PRES-07 is a measured native runtime exposure with a vendor-described failure mode. PRIV-01 rests on static control flow. The other records use disposable fixtures, with provider behavior and wall-clock time simulated where indicated. None establishes loss from a production tenant. [Executed tests](TEST-RESULTS.md) · [Storage evidence](evidence/preservation-review.md) · [Zoom and scheduler evidence](evidence/discovery_review.md) · [Browser evidence](evidence/accessibility-review.md)

## PRES-01 · A completed private copy is discarded at the SQLite validation boundary

**P1 · high confidence.** Losing the last recoverable local copy requires fresh provider access. Expiry or deletion between attempts can make this permanent. The retry is visible.

- **Source.** `archive_store.py:172,183,280,291,298`
- **Verification.** Stop the synthetic child immediately before the validated state commit, after decode, file sync and SHA-256. In a second case reject just that state update with a SQLite trigger. The restart removed the independently matched stage and the error path removed an equivalent complete stage. The unrelated previously verified recording kept its original digest. When the source was unavailable the pending identity could not complete.
- **Evidence locator.** test_synced_complete_stage_retired_on_restart_without_provider; test_real_sql_abort_after_sync_retires_completed_bytes
- **Correction.** Retain exclusively owned completed stages through state failures. On restart, establish ownership and fresh independent completeness evidence, repeat full validation and publish only when proven. Preserve ambiguous stages privately for operator recovery.
- **Acceptance.** Lose the process and the SQLite write at each side of validation, disable the source, restart repeatedly and recover the exact validated bytes with a single public file. Ambiguous or incomplete content must remain unpublished.

## PRES-02 · Decodable fragment prefixes become verified audio when provider size is absent

**P1 · high confidence.** The archive can label materially shortened audio complete. Actual tenant body framing and size availability remain external.

- **Source.** `file_manager.py:104,129,132,143`, `archive_store.py:283,286,303`
- **Verification.** Generate two seconds of fragmented AAC. Submit the first complete fragment with no expected byte size, then repeat with the known full size. A 3,194-byte prefix of a 19,774-byte reference passed full decoding and got a verified receipt. FFprobe measured 0.255 seconds versus 2.023 seconds. Supplying the expected size rejected the same prefix.
- **Evidence locator.** test_decodable_prefix_accepted_without_provider_size
- **Correction.** Keep decoding to EOF and require independent completeness evidence for an unknown-size fragmented stream. Refresh authoritative source metadata or expose unresolved integrity and retain a private candidate. A length reported by the same shortened response cannot prove the upstream original.
- **Acceptance.** A short, independently decodable prefix never receives a verified receipt. The independently attested complete object verifies, including when recovered after a restart.

## PRES-03 · Archive relocation can strand available media and validated stages

**P1 · high confidence.** Recovery may depend unnecessarily on the source, consume space for duplicates or leave the only known complete candidate outside operator inventory.

- **Source.** `archive_store.py:185,215,261,309,316,330,360`
- **Verification.** Select an empty destination root, reconcile once, then restore the verified copy there and reconcile twice. Separately terminate after validated commit, relocate the tree and reconcile twice. The restored matching public file stayed unidentified and an offline retry failed. The validated stage remained intact on the new root, with no new-root tracked entry for it and no unidentified-file listing. Independently verified prior items associated when present during the first pass.
- **Evidence locator.** test_late_restored_copy_never_adopted; test_verified_copy_pending_publish_in_relocated_root
- **Correction.** Make root reconciliation repeatable for retry rows and previously recorded pre-publication stages. Rebind moved stages only after root identity, path, ownership and checksum checks and expose unresolved cases.
- **Acceptance.** Partial copy, interrupted reconciliation and late stage restoration converge across repeated starts with source unavailable. The original and restored digests remain intact.

## PRES-04 · A restored pair of hard links can satisfy two verified ownership receipts

**P2 · high confidence.** The two receipts share the same damage and in-place edit fate. The staging comparator flags this state when both identities are in its manifest. No byte corruption was observed.

- **Source.** `archive_store.py:215,222,309,330`, `tools/compare_staging_manifest.py:121`
- **Verification.** Archive two synthetic IDs with identical audio into separate original files. Simulate a deduplicating backup restore to a new root using two hard-linked names, then scan and reconcile. Both objects became verified at different destination strings; samefile confirmed one physical file. The baseline originals had separate identities and equal digests.
- **Evidence locator.** test_restore_hardlinked_equal_content_can_verify_two_receipts
- **Correction.** Check physical ownership across qualifying receipts when adopting copied or moved files. Report the conflict or make distinct verified copies through the normal publication path.
- **Acceptance.** Repeat with hardlinked and physically distinct pairs of equal bytes. Reject or resolve the shared physical object, preserve the originals and pass independent identity/physical-file comparison.

## PRES-05 · Explicit scan publishes a fresh inventory alongside a missing verified file

**P2 · high confidence.** An administrator checking a manual restore can trust a fresh scan timestamp while a previously verified object is missing. Disabled or excluded hosts can remain stale.

- **Source.** `service.py:77`, `archive_store.py:360,398,401`, `templates/dashboard.html:13`, `templates/archive.html:5`
- **Verification.** Archive one tone, scan, move it out of the archive, invoke the scan-archive command for that state directory, then read inventory and receipts. CLI reported zero indexed files. The verified object still showed verified and the summary still counted one file. Separate host reconciliation corrected the count to zero.
- **Evidence locator.** test_scan_after_deletion_and_before_reconciliation
- **Correction.** Expose physical scan time/count separately from verified receipt coverage, and invalidate or clearly flag missing tracked files during a successful scan under appropriate ownership coordination.
- **Acceptance.** Removing a known file changes or qualifies its verified status on rescan. The CLI, inventory and dashboard distinguish physical count, last content check and current unknown/missing state.

## PRES-06 · Migration silently ignores competing history hints and lacks an invalid-row recovery report

**P2 · high confidence.** Administrators lack an exact accepted/unresolved count. A legal but incomplete legacy SQLite row prevents startup until manually triaged.

- **Source.** `stats_manager.py:88,96,149,176,184`, `docs/remediation/MIGRATION-GUIDE.md:8`
- **Verification.** Import two valid legacy JSON entries naming different paths for the same account and file. In a separate valid old schema seed a NULL text primary key, then initialize twice. The first path was stored and migration returned one, then zero. Both JSON entries survived, but no warning identified the competing path. The nullable old primary key caused both schema upgrade attempts to abort and preserved the old row. The old application normally filtered missing IDs.
- **Evidence locator.** test_late_legacy_hint_conflict_unreported; test_incomplete_nullable_legacy_identity_rolls_back
- **Correction.** Preflight old data, preserve and enumerate conflicts and unrepresentable entries in a private migration report, and supply a safe operator decision for each. Require a verified backup before changing original history.
- **Acceptance.** Disagreeing hints, malformed entries, repeated imports and nullable old rows yield stable per-item dispositions and counts. Interrupted/repeated migration and rollback retain originals.

## PRES-07 · The tested SQLite runtime predates the vendor correction for rare WAL corruption

**P1 · high confidence.** An affected runtime can corrupt archival metadata during rare concurrent WAL activity. PyPI and npm scans omit the SQLite library bundled with the interpreter.

- **Source.** `stats_manager.py:76,87`, `scheduler.py:168`, `README.md:7`, `tools/check_dependencies.py:1`
- **Verification.** Read sqlite3.sqlite_version under the candidate interpreter and compare the vendor revision. Inspect WAL initialization and concurrent connections. CPython 3.13.3 loaded SQLite 3.49.1. SQLite lists this version family as likely affected by the rare WAL-reset bug and names patched releases/backports. This is a native-runtime deployment finding; actual corruption was not observed. [SQLite vendor advisory](https://sqlite.org/wal.html#the_wal_reset_bug)
- **Evidence locator.** Runtime version inventory and SQLite vendor advisory, no corruption reproduction
- **Correction.** Require a vendor-fixed SQLite build or documented equivalent backport, capture the SQLite build identity and exercise the candidate worker and backup/restore with that build.
- **Acceptance.** Service interpreter reports SQLite 3.51.3 or newer or a documented fixed backport. Audit evidence ties the exact binary/build to vendor guidance and regression and restore runs pass.

## PRES-08 · Media writes exceed a known expected length until the transfer finishes

**P2 · high confidence.** An incorrect upstream object can fill the staging volume despite a known expected size. Read inactivity timeouts do not cap total transfer time while progress continues.

- **Source.** `zoom_api.py:232,273,290,295`, `archive_store.py:280,284`
- **Verification.** Supply a fabricated successful 192-byte response in three chunks for an object whose known expected size is 32 bytes. All 192 bytes were written. ArchiveStore correctly rejected the completed transfer and preserved the previous archived audio. No network requests or disk exhaustion were involved.
- **Evidence locator.** test_transfer_consumes_all_chunks_despite_known_size
- **Correction.** For identity encoding compare compatible advertised lengths early and enforce an incremental byte ceiling whenever authoritative size is known. Keep final exact-size validation and complete decode.
- **Acceptance.** An oversized response is stopped before the excess is written. Unknown-length and valid exact-size transfers still work, prior digests survive and the operator sees an actionable retry.

## DISC-01 · Separate participant M4As fall outside discovery

**P1 · high confidence.** A tenant enabling separate audio can lose its only opportunity to preserve individual tracks when upstream retention expires. The dashboard does not identify their exclusion.

- **Source.** `scheduler.py:398,421,489`, `zoom_api.py:147`, `README.md:3`
- **Verification.** List one mixed track with recording_count=2. Make the second M4A available in the meeting detail response’s participant_audio_files array. Run a single-date job. Job succeeded, counted one file and made no detail request. Only the mixed track acquired a provider_files row. The mock models the field contract, and live representation still requires tenant validation.
- **Evidence locator.** test_participant_audio_omitted_even_when_detail_has_it
- **Correction.** Reconcile both audio collections by stable ID, including detail expansion when the listing lacks the full file set. If the product deliberately restricts capture to mixed audio, surface that limit and require explicit operator acceptance before making completeness claims.
- **Acceptance.** With separate audio enabled, the independent tenant manifest and job agree by track ID. An unaccounted source count yields incomplete coverage. Repeated runs preserve verified bytes.

## DISC-02 · Media work can use up a Zoom continuation token’s lifetime

**P1 · high confidence.** Later pages can remain undiscovered until cloud deletion while busy hosts consume each token. Identical control flow processes hosts before requesting subsequent roster pages. Roster timing was inferred from the call graph.

- **Source.** `zoom_api.py:44,89,90`, `scheduler.py:240,252,316,453`
- **Verification.** Use two pages and a provider clock that expires continuation after 900 seconds. Model 901 seconds of aggregate capture or readback before requesting page two, then repeat. Allow a fast third run as control. Both slow runs reported partial with only the first ID in SQLite. The second ID was archived when the time cost fell. Real filesystem capture and verification ran, with elapsed provider time simulated.
- **Evidence locator.** test_later_page_starves_when_page_work_exceeds_continuation_lifetime
- **Correction.** Page roster and metadata into durable work before transfers, decoding, full-archive verification or attendance. Resume incomplete inventory and bound queue growth.
- **Acceptance.** A fake 15-minute token and first-page media that takes 16 minutes still yield complete later-page file and roster inventories. Interrupt at page boundaries and replay without losing prior identities.

## DISC-03 · An active-roster change strands a file while retries repeatedly report success

**P1 · high confidence.** An operator can read repeated successful jobs while a known outstanding file needs a roster/transfer/retention decision. Repeated scheduling consumes quota and may hide the last meaningful event.

- **Source.** `discovery_state.py:126,147`, `scheduler.py:74,240,266,291`, `worker_runtime.py:444`
- **Verification.** Discover a processing file on active host A. Return only host B on the next roster, wait past the due time and invoke two automatic retry dispatches 16 minutes apart. The ordinary job updated account success and two retry jobs reported no recordings with zero awaiting. SQLite continued to hold A’s waiting row. No call attempted the former host.
- **Evidence locator.** test_removed_active_host_creates_successful_empty_retries_for_pending_file
- **Correction.** Persist coverage changes and give departed-host files an explicit unresolved or excluded state with a reason. Require an administrator decision for their disposition and do not rerun ineligible work every quarter-hour.
- **Acceptance.** A host removed with a pending file yields an accessible account/host/file action with its old scope, leaves the bytes and history intact, and avoids repeated empty retries until configuration or disposition changes.

## DISC-04 · Failed historical dates age out of the retry plan

**P1 · high confidence.** The moving floor can discard an interval known to have failed. A complete forward checkpoint does not mean earlier gaps were resolved. With source expiration this can be permanent.

- **Source.** `discovery_state.py:31,50,55,59`, `scheduler.py:310,324`
- **Verification.** Use a six-day horizon, two-day overlap and one transient failure on the oldest historical sweep day. Keep its recording available. Run eight daily reconciliations, then request the original day explicitly. First run partial. Eight later runs reported no recordings with zero discovered file rows. A manual request for the omitted day downloaded the retained file.
- **Evidence locator.** test_failed_oldest_sweep_day_falls_out_even_with_continued_provider_retention
- **Correction.** Persist incomplete intervals independently of the moving window and retry them until success or an explicit terminal decision. Show the oldest unresolved date alongside the forward watermark.
- **Acceptance.** Once an in-horizon date has failed, advance the clock beyond the horizon and retain the recording upstream. Ordinary scheduled work recovers the file or keeps a specific actionable gap visible.

## DISC-05 · Expiry of a discovery cooldown leaves no due work if file IDs were never listed

**P2 · high confidence.** The next daily run or operator request can recover. The gap can approach a day despite a short cooldown, reducing retention margin and leaving the operator without a visible scheduled discovery retry.

- **Source.** `scheduler.py:74,270`, `discovery_state.py:126,171`, `worker_runtime.py:280`
- **Verification.** Return a one-hour provider rate limit on the first list operation, before discovering any file. After two hours make the provider healthy and invoke the background retry dispatcher. The job reported awaiting retry, but no retry job or provider request followed expiry. The outstanding-file query was empty. A subsequent ordinary manual reconciliation archived the file.
- **Evidence locator.** test_cooldown_without_file_has_no_automatic_retry_at_expiry
- **Correction.** Store roster and interval retries independently from per-file retries. Schedule no earlier than the provider deadline and make the next eligible check visible.
- **Acceptance.** A throttle on authentication, roster enumeration or first-page listing creates durable due work. Restart the worker and verify one retry after expiry without waiting for the next daily run.

## DISC-06 · Missed schedule occurrences can disappear before the worker executes

**P2 · high confidence.** A day can pass with no actual scheduled discovery. Forward catch-up helps on a later run if the data is still retained. The worker history cannot explain every missing dispatch.

- **Source.** `worker_runtime.py:101,114,265,274,316,325`
- **Verification.** Inject a thread-start failure after a scheduled job row is created, restore thread startup and tick again the same day. Separately hold the run lock through 23:59 and release just after midnight. The failed row consumed last_day, the next tick cleared the fault, and no job retried that date. In the busy case there was no scheduled row or misfire record at all.
- **Evidence locator.** test_worker_start_failure_consumes_scheduled_day; test_busy_schedule_at_day_boundary_loses_pending_dispatch
- **Correction.** Persist due occurrences until dispatch actually starts or an explicit misfire policy coalesces them. Record the missed interval, retry failed starts with backoff, and retain actionable health until recovery.
- **Acceptance.** A busy job spanning midnight and one failed thread start both leave a visible durable occurrence and trigger exactly one catch-up after the obstruction clears. A restarted process reaches the same result.

## DISC-07 · Contradictory pagination metadata can mark partial inventories complete

**P2 · high confidence.** A degraded response can create an empty-success checkpoint or cache partial attendance. Existing tests cover missing lists, total-count mismatch and repeated tokens.

- **Source.** `zoom_api.py:64,90,93,101`, `scheduler.py:316,325`, `stats_collector.py:41`
- **Verification.** Supply page_number=1, page_count=2, no next_page_token and no total_records for recordings and participants. Include one participant on the first page. The recording response produced no_recordings and advanced the host checkpoint. The participant API returned the prefix as a complete list. No tenant was observed emitting this inconsistent response.
- **Evidence locator.** test_page_count_incomplete_without_total_or_continuation_is_treated_as_complete
- **Correction.** Validate all available pagination signals before declaring success. Keep partial pages and prior complete attendance snapshots if a continuation is missing.
- **Acceptance.** For recordings, users and attendance, contradictory page metadata always yields incomplete coverage without checkpoint advance or replacing a complete attendance snapshot.

## DISC-08 · Optional attendance can occupy every account worker while eligible media waits

**P2 · high confidence.** A long optional API wait can delay ready recordings for queued accounts. The older two-account regression exercises two of four slots and cannot detect this case.

- **Source.** `scheduler.py:168,240,267,596`, `stats_collector.py:41`
- **Verification.** Run five enabled accounts with one ready file each. Block the first four optional attendance calls at a barrier. Inspect archived rows before releasing them. Four archived rows existed, and the fifth account had not issued its first listing request. Releasing attendance let the fifth file publish; the final count was five.
- **Evidence locator.** test_four_optional_attendance_calls_delay_fifth_accounts_audio
- **Correction.** Move optional attendance to a separate phase or queue with independent limits. Prioritize ready archival work across all selected accounts.
- **Acceptance.** With more accounts than worker slots and all optional calls stalled, the remaining accounts’ media can still be discovered and archived. Completed attendance snapshots remain cached.

## AX-01 · Session-expired account dialog strands sign-in outside its interaction boundary

**P2 · high confidence.** Keyboard and assistive-technology users cannot use the advertised recovery action while retaining the draft.

- **Source.** `templates/base.html:24`, `templates/accounts.html:25`, `static/js/app.js:26`, `static/js/accounts.js:19`, `static/js/accounts.js:43`
- **Verification.** Enter a disposable Add Account draft. Deliver a normal expired-session response to Save. Inspect Chrome accessibility tree and attempt focusing the revealed recovery link; dismiss and reopen. The outside link was excluded from Chrome AX tree, focus remained in the modal and all fields were blank after reopening.
- **Evidence locator.** accessibility-workflows.cjs
- **Correction.** Expose an operable sign-in action in the current modal and keep the draft in memory until the user explicitly cancels or saves.
- **Acceptance.** From Add and Edit follow the link by keyboard, reauthenticate in another tab, return and save exactly once without re-entry. Verify native AT and explicit-cancel secret clearing.

## AX-02 · Unchanged log cannot recover automatically after a single failed poll

**P2 · high confidence.** Operators see an ongoing outage for a healthy, quiet log until explicit refresh or file modification.

- **Source.** `static/js/logs.js:15`, `static/js/logs.js:18`, `static/js/logs.js:31`, `app.py:733`
- **Verification.** Load a populated fixture log, enable auto-refresh, interrupt one poll, restore the connection and keep the file unchanged through the next poll. Real HTTP 200 unchanged followed the interruption; error, blanked content and unavailable download remained. Manual Latest entries restored the text.
- **Evidence locator.** accessibility-workflows.cjs
- **Correction.** Retain stale contents or invalidate the cached file version on fetch failure, and correctly announce recovery.
- **Acceptance.** First good poll restores usable text, download and older-page controls without manual input, lost focus or repeated announcements.

## AX-03 · JSON Download export navigates away from Statistics

**P3 · high confidence.** The operator must recover their position or save the document separately.

- **Source.** `templates/stats.html:22`, `static/js/stats.js:52`, `app.py:964`
- **Verification.** Apply a fixture account filter. Activate Download export first as CSV and then as JSON using Enter. CSV generated a browser download and retained the page. JSON replaced it with an inline application/json response and no attachment header.
- **Evidence locator.** accessibility-workflows.cjs
- **Correction.** Make the JSON export a file download with a descriptive filename.
- **Acceptance.** Both formats produce matching-scope downloads, and the filtered Statistics page and keyboard focus remain in place.

## OPS-R1 · Rollback instructions point the old application at the wrong state directory

**P1 · high confidence.** Restoring to the layout in the guide can make an intact backup appear empty. The old executable also starts its scheduler and public listener when launched normally, making a mistaken fallback particularly consequential.

- **Source.** `docs/remediation/ROLLBACK-GUIDE.md:5`, `39231d0:app.py (module initialization and __main__)`, `39231d0:config_manager.py (CONFIG_PATH)`, `39231d0:stats_manager.py (DEFAULT_DB_PATH)`
- **Verification.** Restore known pre-upgrade config and database to a private sibling state directory. Import the actual baseline code in a fresh process with this as its working directory. Repeat with a copied state beside the isolated legacy modules. The first legacy process saw zero accounts and zero recordings. With the matching files beside its modules, login returned HTTP 200, a synthetic encrypted credential decrypted, and the old database returned its one recording.
- **Evidence locator.** test_legacy_code_restores_only_from_its_actual_state_location
- **Correction.** Document and rehearse the exact layout expected by each old release. Give operators a verified isolated entry path with dispatch disabled and check known account and history counts before starting a listener.
- **Acceptance.** A fresh administrator following the revised guide can authenticate against the restored old state and see the expected counts and hashes with no provider calls or unapproved writes.

## OPS-R2 · A missing configuration in populated state passes the readiness check

**P1 · high confidence.** After a partial restore, unattended capture can stop for every account while the documented preflight reports success. The witness preserved the original file and recording history.

- **Source.** `config_manager.py:156`, `service.py:70`, `app.py:81`
- **Verification.** Create a populated disposable state, remove only its config from its usual path while keeping a backup, and run check-config. The command printed its success message, created an empty configuration, and reported no accounts. The existing recording history still contained one record.
- **Evidence locator.** test_missing_config_is_reported_healthy_on_existing_state
- **Correction.** Distinguish explicit initialization from recovery. Detect existing ledger, database or key material without matching config, preserve the directory and supply a restore instruction.
- **Acceptance.** An intentional fresh install can initialize. A partial restore must produce a nonzero exit and preserve the state until the intended configuration is restored.

## OPS-R3 · First service start can dispatch migrated settings before staging signoff

**P1 · high confidence.** Starting a copied installation can act on inherited paths and credentials before an administrator verifies them. The scope check comes after authentication. A populated migrated state can become active as soon as the time is due.

- **Source.** `worker_runtime.py:81`, `worker_runtime.py:274`, `service.py:32`, `docs/remediation/MIGRATION-GUIDE.md:10`, `README.md:11`
- **Verification.** Start the actual service clock on a disposable populated config after its local scheduled time. Use a mock provider and temporary paths. Do not issue a Start action in the dashboard. The fresh clock created a scheduled job and attempted provider authentication before the operator had opened the dashboard, including for a legacy account awaiting a host-mode decision.
- **Evidence locator.** test_first_service_start_dispatches_copied_enabled_accounts
- **Correction.** Provide an explicit offline restore/preflight mode or supported start-paused procedure. Make initial scheduler preference and the migration instructions agree, and surface when admission actually opens.
- **Acceptance.** A staged copy can be opened for inspection with zero scheduler, provider, archive or attendance work until the operator explicitly enables it. Exercise a due time and an enabled copied account.

## PRIV-01 · Attendance retention depends on a successful path to the job's purge step

**P2 · high confidence.** Expired personal data can outlive the selected retention period indefinitely while the service remains up. A job using the previous setting can repopulate data after a shorter period was applied.

- **Source.** `app.py:87`, `app.py:649`, `scheduler.py:99`, `scheduler.py:124`, `scheduler.py:454`, `scheduler.py:596`, `stats_manager.py:273`, `stats_manager.py:303`
- **Verification.** Trace the expiration paths with a continuously running service, unchanged retention, and paused scheduling or persistently unavailable archive storage. Also compare a job's cached settings with the setting used after an administrator saves a shorter period. All purge calls are tied to startup, a shorter setting, or archival execution after storage checks. There is no independent expiry task. Attendance writes use the starting policy without rechecking at commit. The concurrent timing consequence is inferred from source.
- **Evidence locator.** Source inspection of purge callers and worker snapshots
- **Correction.** Run retention maintenance independently of archive availability and scheduling. Check the effective collection and retention policy before committing a snapshot, and expose last successful cleanup.
- **Acceptance.** Use a fake clock to cross expiry with scheduling paused and with storage unavailable. A job begun before the setting changes must preserve the current retention setting at commit. Verify the separately administered backup lifecycle.
