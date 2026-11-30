# Release blockers

**Hold tenant-backed staging, migration of an existing installation and production.** Continue engineering regressions on disposable state with generated media and a mock provider. Each gate below has an observable exit condition. Severity ranks the consequence of a finding; it does not grant permission to run a copied service against its original archive.

## Before controlled acceptance staging

| Gate | Required correction and evidence | Findings |
|---|---|---|
| Retain complete local media | Protect validated or potentially recoverable private bytes across failed receipts and repeated restarts. Restore a known-good candidate with the source offline. A genuinely incomplete candidate stays private. | PRES-01, ARC-13 |
| Prove completeness | A decodable prefix must stay unverified until independently trusted source evidence establishes completeness. Test the complete reference and the shortened fragment with and without size. Keep full decoding. | PRES-02, ARC-05 |
| Preserve ownership through restore | Reconcile a replacement root repeatedly while bytes arrive in batches. Recover known private stages, flag shared physical owners and avoid asserting that missing bytes are present. Compare actual paths, identities and digests. | PRES-03, PRES-04, PRES-05, ARC-06, PERF-01 |
| Discover the intended audio and drain every page | State the track scope, verify source track counts, persist page metadata before expensive media work, and reject contradictory page signals. Pass separate-track, slow-first-page and inconsistent-final-page regressions. | DISC-01, DISC-02, DISC-07, ARC-08, ARC-10 |
| Carry gaps until resolved | Retain failed date ranges past the moving floor and surface departing-host pending files. An ended cooldown must dispatch discovery even if it has no file IDs. Record an actionable non-success state for incomplete coverage. | DISC-03, DISC-04, DISC-05, ARC-02, OPS-03 |
| Start staging deliberately | Provide a supported way to inspect a restore with admission and provider access disabled. Existing populated state missing its config must fail preflight. Rehearse the exact old code/state layout on a separate copy, both before and after upgrade. | OPS-R1, OPS-R2, OPS-R3, CFG-02 |
| Qualify native dependencies before using tenant files | Capture the SQLite build ID and vendor-fixed status, repeat database and restore tests, and verify the service's FFmpeg binary against vendor patch information. | PRES-07, DEP-01 |

## Before production

| Gate | Required correction and evidence | Findings |
|---|---|---|
| Bound transfer cost and protect queued media | Stop writing when a trusted source size would be exceeded. Show that four stalled optional attendance calls leave the fifth account's media able to proceed. | PRES-08, DISC-08, PERF-02 |
| Keep scheduled work accountable | Persist or explicitly coalesce a due occurrence through midnight and thread-start failure. Status must retain the failure until the work is accounted for. | DISC-06, OPS-01 |
| Account for migration exceptions | Supply per-item results for conflicting hints and incomplete legacy rows. Preserve pre-upgrade bytes and row counts across retries, with an operator path that can complete migration. | PRES-06, DB-01 |
| Complete segment-date reporting | Keep both meeting and segment instants and make an overnight segment discoverable by its segment date in the operator interface. | ARC-11 |
| Enforce attendance policy and protect secrets | Decouple expiration from active archive jobs, ensure in-flight work uses the effective policy at write time, and verify key escrow, restore and expiration of backup copies. | PRIV-01, SEC-09 |
| Provide operable incident recovery | Let a keyboard user reauthenticate inside an account dialog, preserve their draft, and restore log contents/controls on the first successful poll after an outage. | AX-01, AX-02, SEC-10 |
| Verify the software supply and platform matrix | Produce approved artifact hashes for supported platform installations, rerun package and native inventories on the exact release, and run the defined remote OS/Python matrix with the new acceptance tests. | DEP-01, QA-01 |

AX-03 is a low-severity JSON delivery defect. It does not independently block archive deployment if the operator explicitly accepts the limitation and the CSV path remains operable. The remaining findings above require correction for the reviewed unattended archival goal. The code fixes and staging exercises are separate deliverables from this audit.

## External acceptance evidence

- **Zoom tenant.** Compare every in-scope track for at least two hosts, two accounts and recurrent occurrences against an independently prepared manifest. Recheck grants, active versus departing hosts, signed transfers, token expiry, quotas, late arrivals and the maximum supported retention gap. ARC-01, ARC-09, SEC-11.
- **Storage and service.** Prove release/restart behavior on the intended native supervisor, filesystem/mount, disk-full and abrupt shutdown conditions. Validate independent backup restore, isolation of every archive writer, native binaries and actual HTTPS proxy and ACL behavior. OPS-05, SEC-02, SEC-04.
- **Administrator workflows.** Run native NVDA, JAWS and VoiceOver acceptance for partial success, failed paths and recovery. Measure the three undecided contrast elements, and import the synthetic CSV into the intended desktop spreadsheet readers. UI-01, SEC-08.
- **Build matrix.** Run CI on the actual release commit for Python 3.12 and 3.13 across Windows, macOS and Linux, and retain proof that corrected counterexamples would fail on the old behavior. QA-01.

The nine external-only original outcomes are ARC-01, ARC-09, OPS-05, QA-01, SEC-02, SEC-04, SEC-08, SEC-11 and UI-01. Additional external checks also apply to defects with a local counterexample. [Practical acceptance sequence](STAGING-CHECKLIST.md) · [Per-finding evidence](NEW-FINDINGS.md)
