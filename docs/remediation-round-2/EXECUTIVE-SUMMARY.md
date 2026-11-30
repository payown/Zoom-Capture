# Zoom Capture second remediation assessment

**Production stays on hold. The independently challenged engineering score is 80/100 (79.625).** The original audit scored 27, the first remediation self-assessment 80 and the independent follow-up 63. The branch can advance to a separately authorized, isolated staging exercise once the target runtime, service identity and storage prerequisites are qualified. The review used disposable synthetic recordings and no real tenant.

| Inventory | Locally resolved | External acceptance | Locally unresolved |
|---|---:|---:|---:|
| 48 original confirmed findings | 39 | 9 | 0 |
| IO-01, tracked separately | 1 | 0 | 0 |
| 23 post-remediation findings | 23 | 0 as sole disposition | 0 |
| 20 additional challenge cases in this round | 20 | 0 as sole disposition | 0 |

Fifteen of the 16 previously unresolved original findings now meet their local correction criteria. The remaining original, DEP-01, has hash-locked clean installations and a fixed SQLite test runtime, but needs a target decision on both TLS libraries. Hosted tests and sensitivity controls closed QA-01. Eight previously external findings remain open alongside DEP-01. Linked inventory IDs and challenge cases overlap. Real tenant, storage, supervisor and human acceptance remain open even for related local fixes. [Status by ID](FINDINGS-STATUS.md) · [Machine-readable evidence](FINDINGS.json) · [Scoring](READINESS-SCORECARD.md)

- **Recording integrity and recovery.** A 0.255-second playable prefix of a 2.023-second file stays unverified. Positive source size, verified ownership, full all-track decode and checksum readback are required for ordinary publication. Fourteen forced process exits recovered the independently hashed bytes with the source removed after first transfer. Incomplete or unattributable candidates stay private. No tested predecessor was replaced. [Integrity](RECORDING-INTEGRITY.md) · [Recovery](RECOVERY-VALIDATION.md)
- **Discovery and operation.** Durable account and host gaps cover failed rosters, old windows, delayed processing and departed hosts. Earlier pages are drained and persisted before media work. A fifth account's recording proceeds ahead of optional attendance. Operators can see a selected-date gap even after more than 100 older entries. [Discovery and dispatch](DISCOVERY-VALIDATION.md)
- **Upgrade and rollback.** An interrupted schema migration retained the original row and a restarted binding kept the matched installation. Partial/mixed state fails inspection. The real old app signed in and read its original account, credentials and history when restored beside its modules. Source-witnessed backups reject changed or mismatched components. [Migration](MIGRATION-VALIDATION.md) · [Rollback](ROLLBACK-VALIDATION.md)
- **Runtime and accessibility.** The newer fixture uses SQLite 3.54.1 WAL and FFmpeg 9.1. An older SQLite used the DELETE journal. Tests cover actual reauthentication, focus, secret reentry, unchanged log recovery and filtered downloads. Seventeen browser states had zero automated axe violations. Human AT and three indeterminate contrast targets still require acceptance. [Runtime](RUNTIME-REQUIREMENTS.md) · [Accessibility](ACCESSIBILITY-VALIDATION.md)
- **Verification and next gate.** Each of four Windows configurations passed 164/164, spanning CPython 3.12.16, 3.13.18 and 3.13.3 and FFmpeg 6.1.1, 7.1.1 and 9.1. All-track validation rejects a decoder that logs damage and exits successfully. All six hosted platform jobs and hosted Chromium passed on the receipt-upgrade candidate `407b7e8`. Three reviewers challenged each other's changes, including independent media evidence and root identity. [Full results](TEST-RESULTS.md) · [Cross-review](INDEPENDENT-VERIFICATION.md) · [Staging protocol](STAGING-CHECKLIST.md)

[Implementation history](IMPLEMENTATION-SUMMARY.md) · [Release blockers](RELEASE-BLOCKERS.md) · [Remaining risks](REMAINING-RISKS.md) · [Release notes](RELEASE-NOTES.md)
