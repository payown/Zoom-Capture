# Implementation log

## Baseline

Branch `codex/production-remediation` started clean at `892e82c`. The earlier full 74-file diff review, 29 audit files, 10 remediation documents and independent evidence were reviewed before changes. The fresh baseline ran all 95 regressions (socket smoke passed separately), 33 characterization cases (hard-link case passed separately), the 13-state browser suite and six browser observation groups. A 0.255-second prefix of 2.023 seconds still earned a receipt. Post-fsync interruption, failed historic intervals, departed-host empty retries, incorrect legacy restore paths and modal recovery defects were reproduced. No real tenant or production state was used.

Work is grouped into storage and integrity, provider discovery and scheduling, accessibility and maintenance, and migration and native runtime. Each group has positive regression tests and a separate challenge pass.

## Verified increments

- `a425dec` records the clean starting point, regression/characterization distinction and every inherited finding.
- `d085ad4` adds dated native qualification and a rollback-journal policy for affected SQLite builds. The clean CPython 3.13.18 environment installed 33 public distributions from SHA-256 wheel locks and reported a clean pip dependency graph.
- `7ed75d1` adds config/database pairing, repeated/crashed migration handling, preserved exception rows, conflict reports, a source-witnessed snapshot and corrected legacy rollback instructions. Independent checks exposed two pre-binding failures and confirmed the corrected behavior. A changing source left an unsealed copy.
- `3a6ada5` adds source-size evidence, private candidate recovery, physical ownership checks, dedicated archive enrollment, overdue restore reconciliation, scan accuracy and independent comparator controls. Testing two actual FFmpeg generations exposed the streamhash format change and verified the correction.

Independent challenges also reproduced a selected-date gap past the first status page, missing accounts' first historical coverage, delayed occurrence detail, conflicting file evidence and offline dispatch after another process changed the desired clock state. See the final [verification record](INDEPENDENT-VERIFICATION.md) and [per-finding tracker](FINDINGS.json).

- `8506dc1` completes durable provider discovery, metadata handoff and scheduling. Twenty-seven cross-component regressions include changed/overlapping observations, late evidence, first-roster outage and clock owner death.
- `328065b` integrates offline admission and maintenance with accessible dialogs, gap status and filtered exports. The real browser verified an explicit authenticated retry without replaying edits or deletions.
- `3ea6dcf` addresses the last complete-writer exception and a replaced staging-directory link. Both link-boundary controls passed on actual Windows storage.
- `23bb1ba` records qualified native builds and excludes release candidates from automatic version-floor approval. The Nov 24 OpenSSL advisory still requires target review.
