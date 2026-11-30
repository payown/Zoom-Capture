# Staging and production acceptance

**External acceptance is pending.** Record the revision, UTC date, operating system, filesystem, Python and FFmpeg versions, test account aliases and tester role. Mark each check Pass, Fail or Pending and attach a sanitized discrepancy summary. An open preservation, coverage, security, accessibility or restore failure holds production approval.

## Prepare two independent inventories

1. Obtain staging tenant and storage-owner approval. Create a separate Zoom app, state directory, archive, log location and protected evidence folder. Use synthetic meetings and pre-created service-owned directories. Keep the database and its lock files on private local storage. Rehearse the [upgrade](MIGRATION-GUIDE.md) and [rollback](ROLLBACK-GUIDE.md) using disposable copies.
2. Configure at least two intended recording hosts in account A, one host deliberately outside the selection, and an independent account B. Include a host/window with zero recordings. Test both selected-host and all-active coverage. Verify the staging grants for list, enumeration and meeting-file recovery, then test an insufficient grant. Record token success, roster success, and actual per-host recording-list results separately. [Zoom setup](../../ZOOM_SETUP.md)
3. Use two same-title occurrences, a meeting with two distinct M4A segments, a repeated series, a segment that crosses midnight UTC, and a recording still processing at the cutoff. Have the tenant administrator verify that Zoom actually produced the expected file IDs. Persist independent initial checksums for every existing archive fixture.
4. **Sign off the roster and intervals independently.** Before each run, obtain the intended canonical user IDs from the staging administrator or independently page through the Zoom user roster for all-active mode. Record the configured local account mapping, date boundaries, time of observation and expected hosts, including empty hosts. Independently page through each host's cloud recording list for the same UTC interval, and cross-check meetings and segment counts in the Zoom portal. Inspect the application's per-host interval results after the run. For every intended host require matching account, canonical host or documented selector-to-host mapping, full interval coverage and successful completion of every page. Confirm deliberately excluded hosts stayed outside the run. A missing host or incomplete interval fails this gate **even when both file counts are zero or the file comparator passes**. [Zoom Users API](https://developers.zoom.us/docs/api/users/) · [Meetings API](https://developers.zoom.us/docs/api/meetings/)
5. Build the independent file manifest locally. Use the canonical Zoom host ID, occurrence UUID and file ID exactly as returned, mapping a test alias to the application's local configuration account ID (the `id` field). Confirm the corresponding Zoom OAuth account with the administrator. Include the known source size and availability. Independently download the source M4A for each host, both same-title files and both segments. Compute SHA-256 from these original bytes. Obtain references for every item when asserting full-cohort byte equivalence.

### Local file comparison

Pause ordinary scheduling for a date-specific comparison. Save an independent manifest for exactly the selected accounts, UTC meeting dates and cutoff. The protected JSON file has this shape. The optional `sha256` field takes a 64-character reference digest. Unknown sizes may be null.

```json
{
  "accounts": {"A": "local-staging-account-id"},
  "files": [
    {"account": "A", "host": "canonical-host-id", "meeting": "occurrence-UUID",
     "file": "recording-file-id", "ready": true, "size": 1234}
  ]
}
```

Create a new private comparison key in the restricted evidence directory. Keep it for repeated comparisons of this cohort.

```console
python -c "import os,secrets; f=open('comparison.key','xb',opener=lambda p,o:os.open(p,o,0o600)); f.write(secrets.token_bytes(32)); f.close()"
```

Once the job finishes, record its job ID, confirm the worker is idle and quiesce the staging service. Keep the archive at its configured absolute path during the comparison. Take a standalone, consistent SQLite backup that includes committed WAL records. The following Python creates a new backup using paths chosen by the administrator.

```python
from contextlib import closing
from pathlib import Path
import sqlite3

source = Path("staging/state/zoom_capture.db").resolve(strict=True)
backup = Path("protected/evidence/run-snapshot.db").absolute()
with backup.open("xb"):
    pass
with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
    with closing(sqlite3.connect(backup)) as dst:
        src.backup(dst)
        assert dst.execute("PRAGMA integrity_check").fetchone() == ("ok",)
```

From the project directory, substitute the absolute protected paths and completed staging job ID.

```console
python tools/compare_staging_manifest.py --inventory EXPECTED_JSON --database SNAPSHOT_DB --root ABSOLUTE_ARCHIVE_ROOT --job JOB_ID --key COMPARISON_KEY_FILE
```

The tool compares both sets of four-part identities with the selected job's actual file outcomes and receipts for the configured root. It checks independent on-disk SHA-256, expected byte size, duplicate physical files, any supplied reference checksum and successful decoding of nonempty PCM through EOF. Its discrepancy labels use HMAC-SHA256 of a compact ASCII-encoded JSON array of account alias, canonical host ID, occurrence UUID and file ID. The same key and aliases yield comparable labels across repeated runs. Only aggregate counts, status and HMAC labels belong in shared signoff. Restrict raw input, database, checksums and key to the authorized staging administrators. Keep OAuth credentials, download locators and recordings out of issue reports.

Exit 0 passes the selected run's file checks. Exit 1 identifies run or file discrepancies. Exit 2 requires correcting the inputs. Check the count of independent source hashes against the planned sample size. Mark an expected processing file pending, then repeat with a second source cutoff after availability. The separate roster/interval signoff remains required. Independently play representative synthetic recordings in another player to confirm audible content. [FFmpeg documentation](https://ffmpeg.org/ffmpeg.html)

## Exercise recovery and reporting

- **Repeat and selection.** Run the same date twice and compare both manifests. Expect stable hashes, separate paths for both segments and same-title occurrences, and already verified results on repeat. Exclude B on a manual run, confirm its checkpoint stayed unchanged, then enable it and verify both accounts.
- **Delay and missed execution.** Start with one sibling processing. Repeat discovery on a later UTC date after Zoom lists the completed sibling under its original meeting date. Stop the staging worker across a scheduled occurrence during which new recordings become eligible. Restore the worker and compare all missed dates. Include an older recording beyond an intervening empty month in a bounded history run.
- **Failure isolation and preservation.** Checksum a valid predecessor and same-title legacy file. On a new file, interrupt connectivity or deny staging-file creation on a disposable volume. Separately make one account's grant insufficient. Check for an actionable partial or failed outcome, continued progress for the working account, unchanged predecessor checksums and absence of incomplete public M4As. Restore the grant and storage, trigger retry and verify the recovered identity and bytes.
- **Interruption.** Terminate the disposable service midstream during a sufficiently large synthetic transfer. Restart it, verify that ownership recovers, the interrupted job is visible, and the next attempt converges to one verified object. Confirm unrelated stages and pre-existing media survive. The offline archive tests inject interruptions at validation, publication and database commit; repeat native crash recovery on the intended staging filesystem.
- **Reconciliation.** On a copy, move a known file, remove another, replace a third with same-size invalid bytes, and add ambiguous legacy audio. Scan and run normal archival. Verify confident re-association, detection and repair, preservation of ambiguous or damaged originals, and correct root-scoped counts. Select a second existing archive root and repeat. Compare with independent source identities again.
- **Schedule and accessibility.** Start, stop and restart scheduling. Observe an actual dispatch, overlap a manual request, restart the native supervisor and inspect persisted completion, active ownership and next scheduled time. Check errors and retry details in the dashboard and rotated logs. A blind administrator signs off selected account participation, progress, focus continuity, persistent errors and completion announcements on the agreed NVDA, JAWS and VoiceOver pairings. [Manual accessibility acceptance](ACCESSIBILITY-VALIDATION.md)
- **Security and privacy.** Test local enrollment, a legacy password upgrade and HTTPS on the actual trusted proxy. Verify secure cookie attributes and permitted origins. Review restricted logs locally for credential material or media locators. Verify attendance retention and disposal of expired backups on a disposable fixture. Check runtime and backup access under the service identity and an unrelated unprivileged account.

## Qualify service, storage and restore

1. Use the actual target systemd or launchd unit in isolation. Verify boot, loopback bind, service identity, FFmpeg availability, persistent keys and schedule, shutdown with active work, restart and a real scheduled result. For macOS use canonical directory paths when /var links through /private/var, create private launchd log/state directories and check Homebrew's service PATH. For Windows inspect inherited DACLs under the deployed account and qualify non-replacing rename and volume/file identities. The Windows synthetic suite and a native supervisor signoff provide separate evidence.
2. On POSIX verify same-volume hard links, file and directory fsync, private permissions and lock exclusivity. On every target test quota or disk-full failure, long Unicode names, the largest intended media, volume unavailability and an unexpected mount replacement. Confirm checksums after interruption and a correct retry after storage returns. A NAS requires validation on the intended class of storage using disposable fixtures. Power-loss durability requires disposable hardware or a VM and the storage vendor's documented guarantees.
3. Restore the protected pre-upgrade state, keys, archive and environment into a separate private installation. Run SQLite integrity checks, compare the baseline file digests, confirm configured account/host/schedule choices and show that the legacy owner can sign in. Retain the upgraded receipts and post-upgrade recordings together. [Rollback procedure](ROLLBACK-GUIDE.md)
4. Record the signer, UTC time, environment, roster and interval coverage, file counts, independent checksum count, decode results, service/storage tests, restore result and actual screen-reader/browser versions. Record every discrepancy with its next owner. Production promotion requires separate approval. For an approved canary, verify the actual mounted storage and restore, compare a bounded authorized cohort privately, and observe a real scheduled run and restart before expanding coverage.
