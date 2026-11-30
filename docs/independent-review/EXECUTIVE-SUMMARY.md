# Independent post-remediation audit

**Hold production and controlled acceptance staging. Readiness is 63/100.** The remediation improved ordinary capture, signing-key provisioning, local job ownership and keyboard access. It still loses a complete private recording at a transaction boundary and can verify materially shortened audio. A staging run on an enabled copy can start before an operator reviews its credentials and paths. Disposable, offline engineering tests can continue immediately.

Reviewed on November 30, 2026. The subject was `codex/production-remediation` at `0067367c464cdb16479fdc059df1d424e613fe3e`. The 74-file patch starts at `39231d0190e09a9154e051b0c434dd652e4cf490`, which preserved the original audited working tree. Its parent was `06e75871020704d6efad4c58185082f2449f0a04`. The subject checkout started clean. There are 21 commits after the remediation baseline and 22 after the original commit, including baseline capture. [Full change and evidence review](evidence/change_review.md)

| Claim | Independent result |
|---|---|
| Readiness rose from 27 to 80 | The original weights reproduce 27.375 and the prior 80.375. Independent evidence earns 62.875, rounded to 63. |
| 48 confirmed findings, 39 locally resolved, 9 awaiting external tests, none unresolved | 48 confirmed. **23 resolved locally, 16 unresolved, 9 pending external acceptance.** IO-01 is resolved locally and outside the 48. |
| 95 Python tests | All 95 passed on Windows with Python 3.13.3 and an isolated loopback service. |
| 13 browser states, zero axe violations | Reproduced. Three contrast checks were indeterminate. Independent keyboard tests found an inaccessible reauthentication action inside an open account dialog. |
| Zero dependency advisories | True for the 33 pinned Python releases checked with PyPI and the npm test lock checked with the npm registry. The tested interpreter's native SQLite 3.49.1 predates a vendor fix for rare WAL corruption. The tested FFmpeg 7.1.1 also predates upstream security fixes. |
| Additional descriptor issue corrected | Independent tests retained a separate open descriptor through pre-open, stream and post-close errors. The original suspected issue stays outside the confirmed counts. |

The review records **23 findings** across the candidate and operating procedures, including 11 high, 11 medium and one low. No new critical finding was assigned. The prior report already required external validation. These results add software and restoration blockers before those acceptance runs.

## What would put recordings at risk

- **Loss of complete bytes.** A real process exit after full decode, hash and file sync but before the validated SQLite update left an intact private file. Restart removed it. A real SQLite abort at the same boundary caused the error handler to remove it. Recovery then depended on retrieving the recording again. The unrelated, already published control retained its SHA-256.
- **False completion.** The app published 3,194 bytes from a known 19,774-byte recording when the provider size was absent. The prefix contained a complete playable fragment of 0.255 seconds. The full source contained 2.023 seconds. The decoder correctly reached the end of the bytes it received.
- **Silent or persistent gaps.** A failed historical date aged out while its recording remained retrievable. The system repeatedly reported successful empty retries for a departed host with a known waiting file. Two slow simulated page cycles never reached the later page, and fixture separate-participant audio did not enter discovery. Live representation, scopes, retention and delivery still need independent tenant comparison. [Zoom and discovery evidence](evidence/discovery_review.md)
- **Misleading restoration evidence.** Matching bytes arriving after the first root reconciliation remained unidentified. An explicit scan counted zero physical files while its dashboard summary still counted one verified recording. Two state databases sharing one archive also did duplicate work. [Storage and database evidence](evidence/preservation-review.md) · [Ownership topology](evidence/change_review.md)

## Recovery, privacy and operator access

The schema migration preserved the original row through two interrupted transactions, and matching keys restored synthetic encrypted accounts. A missing or wrong key prevented decryption without changing the protected config. A config-only backup cannot recover a lost Fernet key. When a process override supplies that key it must be escrowed separately. The legacy application read state from beside its modules. The documented sibling-directory restore yielded zero accounts and history until the files were placed in that layout. Separately, candidate `check-config` initialized an empty config over a populated installation whose config was missing.

Attendance expiration can stop when scheduling is paused or storage remains unavailable. Deployment requires evidence for the proxy, runtime and backup ACLs, actual retention, a fixed SQLite build and a maintained decoder. No production compromise or corruption was established. [SQLite WAL advisory](https://sqlite.org/wal.html#the_wal_reset_bug) · [FFmpeg security releases](https://ffmpeg.org/security.html)

The browser positively verified form validation, account selection, focus restoration and tracking the right job across a simulated hour. It also showed that an expired session can make the sign-in link unreachable from the open account dialog, and that a recovered log poll can still display an outage. Native NVDA, JAWS and VoiceOver sessions must determine whether a blind administrator can identify partial work, retain a draft and recover independently. [Accessibility evidence](evidence/accessibility-review.md)

## Decision and next gates

Resolve the recording-preservation, discovery, restoration and first-start blockers before a tenant-backed acceptance run. Use the new observations as regression inputs, with assertions inverted to require the corrected outcome. Qualify the intended native service and storage with copies, compare the authorized tenant's independent file inventory and run the screen-reader workflows before approving production. No live Zoom account, installed service or production recording was used for this audit.

[Original finding verification](ORIGINAL-FINDINGS-VERIFICATION.md) · [New findings](NEW-FINDINGS.md) · [Test results and limitations](TEST-RESULTS.md) · [Staging checklist](STAGING-CHECKLIST.md) · [Release blockers](RELEASE-BLOCKERS.md) · [Scorecard](READINESS-SCORECARD.md) · [Machine-readable findings](FINDINGS.json)
