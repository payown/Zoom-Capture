# Production readiness scorecard

The prior reviewed baseline was **79.625/100**, reported as **80/100**. This assessment keeps the original weights and four ordered controls in each category. Each control earns 0, ½ or 1. Multiply their sum by 25 and weight each category by the percentage below. Site acceptance and the new Dropbox-specific gates are tracked separately. [Original scored controls](../remediation-round-2/READINESS-SCORECARD.md)

| Category | Weight | Credits | Score | Evidence and reason for retained partial credit |
|---|---:|---|---:|---|
| Recording completeness | 19% | ½, ½, 1, 1 | 75 | Multi-account fixtures cover traversal and durable gaps. Actual host scope and delayed files need an inventory. |
| Download integrity | 16% | 1, 1, 1, ½ | 87.5 | Local validation, same-filesystem publication and independent remote hash/size checks are implemented. Independent tenant bytes are pending. |
| Failure recovery | 12% | 1, 1, 1, ½ | 87.5 | Journal, crash and retry fixtures exercise recovery. Target storage and real missing media remain open. |
| Zoom API integration | 8% | 1, 1, ½, ½ | 75 | Offline token and pagination tests remain in place. Tenant grants and media endpoints need live checks. |
| Scheduling reliability | 8% | 1, 1, ½, 1 | 87.5 | Persistent pause and exclusive ownership are tested. Reboot and real host clock acceptance remain. |
| Configuration reliability | 6% | 1, 1, 1, ½ | 87.5 | Backup witnessing now includes physical archive evidence and provider receipts. Target restoration and escrow remain. |
| Security | 13% | 1, ½, ½, ½ | 62.5 | Authentication, CSRF and trusted proxy tests have offline evidence. Site HTTPS, native advisories, ACLs and escrow remain. |
| Accessibility | 6% | 1, 1, 1, 0 | 75 | Keyboard and status regressions include Dropbox. Native assistive-technology acceptance remains open. |
| Operational visibility | 4% | 1, 1, ½, 1 | 87.5 | Local coverage, backlog, failed verification and dated receipts are distinct. Real account completeness needs a source comparison. |
| Performance | 2% | 1, ½, 1, ½ | 75 | Transfers and hashing use bounded blocks. Production backlog size and disk throughput are unmeasured. |
| Maintainability | 2% | 1, 1, 1, ½ | 87.5 | Pinned inputs and CI qualify the candidate. Continued patch intake and a site update rehearsal remain. |
| Automated test coverage | 2% | 1, 1, 1, 1 | 100 | The suite exercises units, actual application routes, interrupted workers and CI across supported platforms. See the revision-specific job record. |
| Deployment reliability | 2% | ½, ½, 1, ½ | 62.5 | Compose and runtime checks provide a reproducible staging path. Site supervisor, storage, target reboot and restoration remain. |

**Revised score: 79.625/100 (80/100 rounded).** The numeric credits retain the previous partial scores until the corresponding external controls are accepted. An outstanding preservation, security or accessible-recovery defect blocks release regardless of the score. [Release blockers](RELEASE-BLOCKERS.md) · [Container test results](CONTAINER-TEST-RESULTS.md)
