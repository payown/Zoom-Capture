# Remaining risks

| Risk | Consequence and required evidence |
|---|---|
| Missing independent byte reference | A valid decode can be a prefix. Unverified bytes require private disk space and attention. Independent source digests remain the strongest staging comparison. A byte count alone cannot detect a same-length, valid substitution. |
| Provider scope, lag, quota and retention | Files no longer in Zoom may be unrecoverable. Preserve discrepancy dates and host/file context. Compare gaps with independent inventory. Coverage before enrollment needs an external witness. |
| Private candidates and large backlogs | Retaining uncertainty consumes space. Monitor candidate counts, oldest gap and failures. Attributing an unowned candidate requires trusted additional evidence. |
| Storage semantics | Fixtures cover local locks and file identity. Target stable IDs, sync, mount changes, network storage and power-loss behavior need physical testing. Independent installations require distinct roots. |
| Backup provenance and keys | Sealing a manually assembled legacy set cannot prove all components came from one generation. Witness the stopped source, escrow the original manifest and effective keys separately and rehearse on copies. |
| Runtime and supply chain | The newer Windows fixture flags both OpenSSL libraries under the dated release policy. Target OS support and feature applicability require evidence. Intel macOS requires separate package qualification. |
| Accessibility and operations | Chromium keyboard, reflow and axe results cover part of the workflow. Speech, contrast and spreadsheet import require human acceptance. Someone must monitor unresolved coverage and operational faults. |

[Release blockers](RELEASE-BLOCKERS.md) · [Staging checklist](STAGING-CHECKLIST.md)
