# Archive recovery validation

An interrupted transfer can leave the only remaining local copy in a private staging directory. Recovery preserves those bytes, repeats the available checks and records what remains uncertain. It can complete local publication while Zoom is unavailable.

## Ledger and filesystem boundaries

| Durable state | Recovery behavior |
|---|---|
| Attempt reserved, transfer in progress | Each attempt has an exclusively created private directory and a persisted directory identity before the download opens its file. A matching stage can be revalidated from the beginning. An incomplete stream stays private. An unexpected occupant or an old stage without sufficient attribution stays available for review. |
| Transfer complete, fsynced, decoded or hashed, validation transaction pending | Restart repeats the size check, sync, all-track decode and digest. A failed validation status write leaves the candidate in place. A previously observed digest is checked if present. |
| Validation committed, final name pending | The worker verifies the stage against its receipt and publishes on the same filesystem with exclusive destination semantics. An occupied name survives and a new name can be reserved. |
| Final name created, verification pending | Windows uses the persisted file identifier and hash to recover a completed rename. POSIX uses the stage and destination link relationship. A matching published readback, positive Zoom file size and exclusive physical identity precede the verified transaction. |
| Verified, cleanup pending | The worker releases an owned stage name only if it identifies the already committed public bytes. An unrelated private file is cataloged. A crash after releasing an empty attempt directory can safely repeat cleanup. |
| Root moved, copy returned late or restored stage | Known identities are revisited on subsequent reconciliations. Published bytes can be associated by a matching prior scoped receipt. A prior validated stage can be rechecked using its digest and provider byte count. An unvalidated copied stage needs the recorded private directory identity to establish its owner. A stage without that evidence remains a candidate. |

A short SQLite transaction reserves each verified physical identity. Another object cannot own the same filesystem file ID or reserved public path. A multiply linked file requires restoration as independent physical files for the affected recordings. A single permitted POSIX link pair consists of the private stage and its newly published destination during commit. The tests also cover different case spellings that resolve to one single-link file on the Windows fixture.

## Dedicated archive ownership

Give each installation a private local state directory and a dedicated archive. A worker, scan or reconciliation first enrolls its physical archive root using one small `.zoom-capture-owner-*` file. The marker contains a digest of a persistent installation ID and its normalized SQLite location. The suffix identifies the physical root. Exclusive creation prevents a second independent state database from enrolling the same root. Read-only inventory pages consult SQLite and leave the archive untouched. Before first enrollment of an older archive, stop every older worker and independently verify the intended state and archive pairing.

Keep the binding files with the archive. A separate state backup at a new path must use a separate physical archive copy. Copied binding files from the previous physical root stay in place, while the new physical directory receives its own binding. A missing-and-recreated volume at an already enrolled path, changed owner, empty or damaged binding requires investigation. Preserve the source and recover from a protected matching pair to new locations. Restrict write access to the service account. Multiple machines sharing the same backing storage, mount aliases that present unrelated IDs, and external changes during active verification require separate target-platform qualification.

## Offline recovery rehearsal

1. Stop all writers. Make a verified, private state backup with the supported backup command. Separately copy the **entire** matching archive, including hidden private attempt directories, orphan stages, binding files and relative paths. Preserve configuration, SQLite state and the credentials or process-key escrow described in the migration and rollback guides. Keep the original and backup intact.
2. Use a disposable recovery state and archive directory with the same access restrictions as the service. Configure that copy to use the physical archive copy and ensure its effective environment selects the copied state. Keep scheduling paused. Supply the approved native runtime and FFmpeg on the service account's path.
3. From the application checkout, run the following against the copied, configured state. `recover-archive` scans the filesystem, reconciles every known local account and host, rescans, then prints verified, pending and private counts. It uses the local ledger and archive without a Zoom request.

   ```powershell
   python service.py --state-dir "C:\Staging\zoom-recovery-state" recover-archive
   ```

4. Record counts and inspect the accessible Archive page. Check all expected scoped file IDs, positive source byte counts, SHA-256 hashes and physical file IDs against an independently retained reference. Repeat the command with provider access unavailable. If a missing matching file or validated stage arrives after the first reconciliation, repeat the command and compare the new result.
5. Keep unresolved candidates, unidentified files, changed archived bytes and the corresponding ledger. A delayed source can provide missing file size for an existing candidate. When a provider record has disappeared, preserve the local bytes and mark that recording unresolved until independent evidence is available. Recovery does not infer a provider identity from a title or import an unrelated file based only on its length.

## Local execution and remaining acceptance

The regression suite uses generated audio, disposable directories and fresh child processes. Fourteen real process exits interrupt one identity from transfer completion through private-file cleanup, including repeated exits at pre-validation, verification and stage release. The test removes the synthetic source after the first exit. Every subsequent process uses the persisted size and rejects any attempted download. A real SQLite trigger aborts the validated write in a separate case. The recovered file's bytes match its original and the previously verified file retains its digest. Earlier boundary tests cover an interrupted mid-stream write, competing processes and disk publication failure. Additional cases exercise a writer-close error after the final bytes, late restore, a copied validated stage, orphan retention, hard links, case aliases, concurrent state and a torn initial ownership binding.

From the repository root the checks run with the following commands. The qualified Windows environment uses CPython 3.13.18, SQLite 3.54.1 and FFmpeg 9.1. Compatibility fixtures also ran with CPython 3.13.3, SQLite 3.49.1 and FFmpeg 7.1.1. The older stack was used only for offline characterization.

```powershell
python -B -m unittest discover -s tests -p "test_archive*.py"
python -B -m unittest discover -s tests -p "test_inventory_view.py"
python -B -m unittest discover -s tests -p "test_discovery_round2.py"
python -B -m unittest discover -s tests -p "test_backup_witness.py"
python -I -B tests/test_archive_integrity.py IntegrityTests.test_hardlinked_restored_names_do_not_become_verified IntegrityTests.test_replaced_attempt_directory_keeps_its_unowned_link -v
```

Each Windows stack selected 44 archive regressions on the final storage implementation. The qualified stack completed in 34.554 seconds and the compatibility stack completed in 36.444 seconds. Each passed all 42 cases that the restricted temp directory permitted. The two real hard-link tests passed separately on the qualified Windows filesystem in 1.264 seconds, covering both a shared restored recording and a link inside a replaced private attempt directory. The two archive-page tests passed on the qualified stack. The independent backup command witness also passed, including refusal to seal a state copy changed during copying. Discovery and full-suite totals are recorded in [Testing results](TEST-RESULTS.md).

The Windows process-exit tests exercise application recovery after a process exit. The OS does not expose POSIX directory fsync through this implementation. Real power loss, service-account storage permissions, target filesystem mount continuity, native service restarts, full-capacity behavior and lifecycle of private candidates require staging on the proposed storage. Test no-replace rename/link behavior, physical identity stability and state/archive recovery under the actual backup tooling. See [Recording integrity](RECORDING-INTEGRITY.md) and [Testing results](TEST-RESULTS.md).
