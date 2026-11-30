# Round two finding tracker

At baseline 23 original findings were locally verified, 16 were unresolved and nine required external acceptance. The inventory below retains all 48 original IDs, IO-01, the 23 independent findings and the 20 additional cases found during this round. Several cases share an underlying defect. The machine-readable ledger includes a severity, observed failure, correction, verification result and remaining external requirements for each round-two case. See the [machine-readable record](FINDINGS.json) for the original problem, acceptance criterion, evidence, remediation, specific regressions and limitations for each ID.

## Original findings

| ID | Severity | Current disposition | Follow-on evidence |
|---|---|---|---|
| ARC-01 | P0 | External acceptance. Independent inventory across real hosts and accounts. | DISC-01, DISC-02, DISC-04 |
| ARC-02 | P0 | Locally resolved. | DISC-03, DISC-04 |
| ARC-03 | P0 | Locally resolved. | PRES-04 |
| ARC-04 | P0 | Locally resolved. | PRES-01 |
| ARC-05 | P1 | Locally resolved. | PRES-02 |
| ARC-06 | P1 | Locally resolved. | PRES-03, PRES-04, PRES-05 |
| ARC-07 | P1 | Locally resolved. | DISC-04 |
| ARC-08 | P1 | Locally resolved. | DISC-02, DISC-07 |
| ARC-09 | P1 | External acceptance. Real S2S grants and canonical host transitions. | DISC-05 |
| ARC-10 | P2 | Locally resolved. | DISC-07 |
| ARC-11 | P2 | Locally resolved. | PRES-03, DISC-01 |
| ARC-12 | P2 | Locally resolved. | Original regression retained |
| ARC-13 | P1 | Locally resolved. | PRES-01, PRES-03 |
| CFG-01 | P1 | Locally resolved. | Original regression retained |
| CFG-02 | P1 | Locally resolved. | OPS-R2, OPS-R3 |
| DB-01 | P1 | Locally resolved. | PRES-06, OPS-R1 |
| DB-02 | P2 | Locally resolved. | Original regression retained |
| DB-03 | P2 | Locally resolved. | PRES-07 |
| DEP-01 | P1 | External acceptance. Named deployment owner must qualify both TLS libraries or document a time-bound vendor-backed disposition before tenant access. | PRES-07 |
| OPS-01 | P1 | Locally resolved. | DISC-06 |
| OPS-02 | P1 | Locally resolved. | DISC-06 |
| OPS-03 | P1 | Locally resolved. | DISC-03, PRES-05 |
| OPS-04 | P2 | Locally resolved. | Original regression retained |
| OPS-05 | P1 | External acceptance. Native service supervisor, shutdown and restart on target. | OPS-R3 |
| OPS-06 | P2 | Locally resolved. | Original regression retained |
| PERF-01 | P2 | Locally resolved. | PRES-05 |
| PERF-02 | P2 | Locally resolved. | DISC-08 |
| PERF-03 | P2 | Locally resolved. | AX-02 |
| QA-01 | P2 | Resolved. All six hosted platform jobs, hosted Chromium and the three regression sensitivity controls passed. [CI evidence](https://github.com/payown/Zoom-Capture/actions/runs/46515169780). | PRES-01, PRES-02, DISC-04, DISC-06 |
| SEC-01 | P0 | Locally resolved. | Original regression retained |
| SEC-02 | P1 | External acceptance. Actual proxy, TLS and forwarded-header configuration. | Original regression retained |
| SEC-03 | P1 | Locally resolved. | Original regression retained |
| SEC-04 | P1 | External acceptance. Production service identity, archive ACLs, mount and backup treatment. | Original regression retained |
| SEC-05 | P2 | Locally resolved. | Original regression retained |
| SEC-06 | P2 | Locally resolved. | Original regression retained |
| SEC-07 | P2 | Locally resolved. | Original regression retained |
| SEC-08 | P2 | External acceptance. Spreadsheet-reader behavior on the intended desktop. | Original regression retained |
| SEC-09 | P2 | Locally resolved. | PRIV-01 |
| SEC-10 | P2 | Locally resolved. | AX-01 |
| SEC-11 | P2 | External acceptance. Actual signed Zoom/CDN delivery and trusted domains. | Original regression retained |
| UI-01 | P1 | External acceptance. Human NVDA, JAWS and VoiceOver workflows and measured contrast. | AX-01, AX-02 |
| UI-02 | P1 | Locally resolved. | Original regression retained |
| UI-03 | P1 | Locally resolved. | Original regression retained |
| UI-04 | P2 | Locally resolved. | AX-01 |
| UI-05 | P2 | Locally resolved. | Original regression retained |
| UI-06 | P2 | Locally resolved. | AX-03 |
| UI-07 | P2 | Locally resolved. | Original regression retained |
| UI-09 | P2 | Locally resolved. | Original regression retained |

**IO-01** remains separately verified by transfer/error-path and descriptor regressions. It was a suspected original issue outside the 48 confirmed findings.

## Independent findings

| ID | Severity | Local correction and verification | Regression source |
|---|---|---|---|
| PRES-01 | P1 | Independent source-offline SHA-256 and repeated OS exits; a failed validation transaction preserves the candidate. | [test_archive_integrity.py](../../tests/test_archive_integrity.py) |
| PRES-02 | P1 | Fragmented prefix and unknown-size original stay unverified; a genuinely short file with corroboration completes. | [test_archive_integrity.py](../../tests/test_archive_integrity.py), [test_staging_manifest.py](../../tests/test_staging_manifest.py) |
| PRES-03 | P1 | Batched archive restore, repeated reconciliation and source-offline checks preserve the reference digests. | [test_archive_integrity.py](../../tests/test_archive_integrity.py) |
| PRES-04 | P2 | Independent hard-link, case-alias and paired-copy fixtures and comparator controls. | [test_archive_integrity.py](../../tests/test_archive_integrity.py), [test_staging_manifest.py](../../tests/test_staging_manifest.py) |
| PRES-05 | P2 | Missing, altered, unowned and restored files have distinct operator-visible counts and statuses. | [test_archive_integrity.py](../../tests/test_archive_integrity.py), [test_inventory_view.py](../../tests/test_inventory_view.py) |
| PRES-06 | P2 | Repeated migration and process death before table drop preserve state and original data. | [test_state_recovery.py](../../tests/test_state_recovery.py), [test_upgrade.py](../../tests/test_upgrade.py) |
| PRES-07 | P1 | 3.49.1 changed to DELETE without losing rows; 3.54.1 used WAL during complete archive and restore runs. | [test_restore_challenge.py](../../tests/test_restore_challenge.py), [test_native_runtime.py](../../tests/test_native_runtime.py) |
| PRES-08 | P2 | Oversized chunk and contradictory header rejected; prior destination remains intact. | [test_archive_transfer.py](../../tests/test_archive_transfer.py) |
| DISC-01 | P1 | Separate tracks archived, uncertain collection produces a visible incomplete interval. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| DISC-02 | P1 | Slow first-page media, changed listings, restart and disappearing detail controls. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| DISC-03 | P1 | Departing and returning host, repeated empty lookup and paged coverage fixtures. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| DISC-04 | P1 | Failed old sweep date and failed initial roster followed by extended downtime recover older coverage. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| DISC-05 | P2 | Expired account cooldown restarts listing and unaffected accounts continue. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| DISC-06 | P2 | Busy midnight, worker start failure and subprocess death preserve due work. | [test_discovery_round2.py](../../tests/test_discovery_round2.py), [test_worker_runtime.py](../../tests/test_worker_runtime.py) |
| DISC-07 | P2 | Missing terminal continuation, contradictory counts, changed detail and repeated identities checked. | [test_discovery_round2.py](../../tests/test_discovery_round2.py), [test_worker_discovery.py](../../tests/test_worker_discovery.py) |
| DISC-08 | P2 | Fifth account receives audio before four optional attendance calls block; consent still checked before commit. | [test_discovery_round2.py](../../tests/test_discovery_round2.py) |
| AX-01 | P2 | Real expired Add/Edit/Delete sessions, focus containment, cancel and return; no destructive replay. | [round2.cjs](../../tests/browser/round2.cjs), [test_web.py](../../tests/test_web.py) |
| AX-02 | P2 | Interrupted polling restored text, pagination, download and focus on an unchanged log. | [round2.cjs](../../tests/browser/round2.cjs) |
| AX-03 | P3 | Real JSON and CSV downloads with scoped records and stable page/focus. | [round2.cjs](../../tests/browser/round2.cjs) |
| OPS-R1 | P1 | Isolated 39231d0 reproduced zero accounts in wrong layout and authenticated correctly at the documented location. | [operator_rehearsal.py](../../docs/independent-review/evidence/operator_rehearsal.py), [test_upgrade.py](../../tests/test_upgrade.py) |
| OPS-R2 | P1 | Two differently bound installs, missing unbound DB, interrupted binding, altered snapshot and source changes tested. | [test_state_recovery.py](../../tests/test_state_recovery.py), [test_restore_challenge.py](../../tests/test_restore_challenge.py), [test_backup_witness.py](../../tests/test_backup_witness.py) |
| OPS-R3 | P1 | Due-time and authenticated route tests including another process enabling the shared clock. | [test_restore_challenge.py](../../tests/test_restore_challenge.py), [test_state_recovery.py](../../tests/test_state_recovery.py) |
| PRIV-01 | P2 | Paused UTC date change, failing storage, retry after failure and actual cross-process settings changes. | [test_attendance_policy.py](../../tests/test_attendance_policy.py) |

## Additional round-two challenge cases

| ID | Related finding | Observed failure | Verified correction |
|---|---|---|---|
| R2-01 | OPS-R2 | Unbound populated configuration accepted a missing database. | Reject before generating a new DB or changing config. |
| R2-02 | OPS-R2 | An empty or unrelated legacy database could first be sealed as healthy. | Require the recognized recording-history schema and SQLite integrity. |
| R2-03 | OPS-R3 | Another process could reactivate an inspection owner through the shared clock; provider route admission also needed guarding. | Enforce offline mode in HTTP admission and the local worker, while retaining administrative maintenance. |
| R2-04 | DISC-03, DISC-04 | More than 100 older gaps could hide a selected-date failure from job success. | Apply the date/scope filter in SQL before pagination and count. |
| R2-05 | PRES-02, ARC-05 | Conflicting source sizes could leave cross-root or alternate-selector receipts verified. | Revoke prior evidence across roots and compare duplicate selector observations. |
| R2-06 | PRES-01, ARC-13 | Failed authentication could prevent ordinary job restart from recovering a complete local stage. | Reconcile known local attempts before provider authentication. |
| R2-07 | DISC-07 | An earlier page count could cease to constrain a truncated last response. | Keep previously declared pagination obligations throughout iteration. |
| R2-08 | DISC-02, DISC-07 | Unsettled occurrence detail could disappear from fresh lists before it was resolved. | Persist occurrence observations until their file inventory is sufficiently determined. |
| R2-09 | DISC-01, DISC-07 | A malformed separate-track field suppressed a valid mixed track. | Preserve valid sibling work and retain an incomplete interval. |
| R2-10 | DISC-04, DISC-05 | Failure of the first roster followed by extended downtime lost an intervening date. | Persist account-level coverage intent before making the roster request. |
| R2-11 | DISC-03, DISC-04 | An explicit provider-unavailable occurrence detail could be retried without an actionable state. | Retain unavailable disposition for occurrence-specific detail. |
| R2-12 | DISC-02, ARC-08 | Scrubbed old observations masked fresh locators and made verified siblings appear to be waiting. | Allow stronger current evidence to supersede stale observations and count each identity once. |
| R2-13 | ARC-11 | A later omission of the segment timestamp could assign a day inconsistent with the retained timestamp. | Keep the date consistent with the last actual source timestamp. |
| R2-14 | PRES-02, PRES-04, PRES-05 | Staging comparator could pass missing source evidence, a damaged second audio stream, an extra hard link, or a replaced physical root. | Require independent evidence, independently decode all streams, and verify identity, link count and root binding. |
| R2-15 | PRES-02, DEP-01 | FFmpeg 9.1's new streamhash format could cause good multi-track audio to fail validation. | Read both supported formats, test both decoders and keep comparator validation independent. |
| R2-16 | PRES-01 | A final writer-close error could strand an otherwise complete owned attempt. | Keep a known-size, fully written owned candidate eligible for offline revalidation. |
| R2-17 | PRES-01, PRES-04 | A same-file link in a replaced staging directory could masquerade as the service’s publication link during cleanup. | Require the recorded stage-directory identity and file inode before link cleanup or ownership credit. |
| R2-18 | AX-01, UI-01 | A queued native dialog close event discarded the next Edit response after focus returned to the account list. | Clear secrets, invalidate pending responses and restore focus synchronously on dismissal before accepting the next account action. |
| R2-19 | PRES-02, ARC-05, DEP-01 | FFmpeg 6.1.1 logged a damaged second AAC track at error level yet returned success and a nonempty PCM digest. | Require a clean error-level diagnostic stream in production and in the independent per-track comparator, with bounded consumption and private byte preservation. |
| R2-20 | R2-19, ARC-05, PRES-01, PRES-02 | A schema-3 installation kept older decoder receipts trusted through reopen and published a damaged validated stage during offline recovery. | On opening a schema-3 ledger, withdraw prior trust. Recheck public and private receipts offline, including publication interrupted before cleanup. Independent six-file and eight-case checks preserved the bytes and counted only intact files. |

Each challenge has a permanent synthetic regression in the machine-readable ledger. The first audit's unsupported shared-root topology also gained a dedicated archive-binding control and a positive paired-restore test. It was previously demonstrated, so it is excluded from the 20 additional cases. Intel macOS packaging and TLS version observations are release qualifications. [Independent verification](INDEPENDENT-VERIFICATION.md) · [Release blockers](RELEASE-BLOCKERS.md)
