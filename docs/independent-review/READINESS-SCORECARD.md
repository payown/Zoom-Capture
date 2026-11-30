# Independent readiness scorecard

**63/100**, from an unrounded **62.875**. The remediation report gives 80.375 and the original gives 27.375. The same 13 weights, the same ordered four controls per category and the same 0, ½ or 1 credit per control were applied. One control contributes one quarter of its category. Each category contributes its score multiplied by its percentage weight. The score measures demonstrated engineering readiness, not the probability of losing a recording. [Original rubric](../audit/EXECUTIVE-SUMMARY.md) · [Prior scoring](../remediation/TEST-RESULTS.md)

| Category | Weight | Original | Prior revision | Independent | Four credits in order |
|---|---:|---:|---:|---:|---|
| Recording completeness | 19% | 12.5 | 75 | 50 | ½, ½, ½, ½ |
| Download integrity | 16% | 37.5 | 87.5 | 75 | 1, ½, 1, ½ |
| Failure recovery | 12% | 12.5 | 87.5 | 50 | ½, ½, ½, ½ |
| Zoom API integration | 8% | 50 | 75 | 62.5 | 1, ½, ½, ½ |
| Scheduling reliability | 8% | 37.5 | 100 | 75 | ½, 1, ½, 1 |
| Configuration reliability | 6% | 37.5 | 87.5 | 75 | 1, 1, ½, ½ |
| Security | 13% | 25 | 62.5 | 62.5 | 1, ½, ½, ½ |
| Accessibility | 6% | 25 | 62.5 | 50 | 1, ½, ½, 0 |
| Operational visibility | 4% | 25 | 100 | 75 | 1, ½, ½, 1 |
| Performance | 2% | 50 | 75 | 75 | 1, ½, 1, ½ |
| Maintainability | 2% | 50 | 87.5 | 87.5 | 1, 1, 1, ½ |
| Automated test coverage | 2% | 0 | 87.5 | 75 | 1, 1, ½, ½ |
| Deployment reliability | 2% | 25 | 75 | 50 | ½, ½, ½, ½ |

The largest reductions reflect source files missed by discovery, loss of complete unpublished bytes, and jobs that signal success or healthy scheduling while expected work is missing. The evidence supports substantial improvement over the original build. Every critical preservation invariant still gates release independently of its weight.

- **Recording completeness.** The controls are host scope, late files, page traversal, reconciliation. Ordinary multi-host fixtures work. Individual tracks, the aging history gap and expired cursors each left a retained identity undiscovered.
- **Download integrity.** The controls are streaming stage, byte/media verification, safe publication, read-back. Exclusive local publication protected predecessors. A playable prefix earned a receipt, and late restored copies were missed.
- **Failure recovery.** The controls are transient retry, durable retry state, crash recovery, missing-media repair. Fresh locators and post-commit recovery work. A pre-commit exit lost complete bytes, and pre-file rate limits and roster changes left work outstanding.
- **Zoom API integration.** The controls are token lifecycle, rest pages/errors, host coverage, media retrieval. S2S/token renewal match the documented model and fixtures. Actual grants/CDNs remain open. Cursor timing and overlooked audio types can defeat ordinary retrieval.
- **Scheduling reliability.** The controls are initial dispatch, time configuration, stop/start and health, exclusive execution. Due work dispatches and the shared local DB excludes competing jobs. Both a start fault and a day boundary lost an occurrence.
- **Configuration reliability.** The controls are atomic replacement, transaction isolation, schema/backward compatibility, recovery. Concurrent disjoint writes and failed replacement passed. Partial-state initialization and the legacy path assumption impair recovery.
- **Security.** The controls are authentication/session, csrf/rendering/transport, keys/storage, safe default deployment. Owner enrollment and key restore work locally. Retention has an unenforced interval. Native dependencies, ACLs, encrypted backups and proxy trust need deployment evidence.
- **Accessibility.** The controls are names/structure, keyboard/focus, status changes, human assistive-technology workflow. Dialog and table basics work. The expired-session modal traps recovery, returning log state can be stale, and human speech was untested.
- **Operational visibility.** The controls are current activity, recent counts, account outcome, durable incident history. Exact-job progress and durable job rows work. An empty successful retry can hide a pending file and a fresh scan can coexist with a missing verified file.
- **Performance.** The controls are media memory, query cost, dashboard scans, multi-account/network efficiency. Network writes are chunked and indexed reads avoid directory walks. Oversized streams consume disk and optional attendance can block queued media. Target-scale evidence remains open.
- **Maintainability.** The controls are module boundaries, config/api separation, worker testability, repeatable deployment. Distinct layers and injectable clocks/clients support independent tests. Native-library qualification and artifact hashes still need to be specified.
- **Automated test coverage.** The controls are unit, integration, failure simulation, ci. 95 tests and browser checks ran. Named crash hooks and two-account tests missed important production boundaries. Six remote matrix cells were unobserved.
- **Deployment reliability.** The controls are supervisor, environment/install, web/worker ownership, graceful recovery. Windows loopback startup and clean install passed. First boot may start work immediately. Legacy restore paths, patched native binaries and target supervisor recovery need qualification.
