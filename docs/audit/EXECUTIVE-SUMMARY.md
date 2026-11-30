# Zoom Capture production readiness

**27/100. Do not rely on this build as the sole unattended archive.** A successful run can leave an eligible recording undiscovered, a previously archived recording gone, or a file marked complete with no decodable audio. Those conclusions come from the reviewed code, official Zoom contracts and synthetic failures. The audit did not examine anyone’s recordings or establish a production loss.

**Reviewed revision.** `main`, commit `06e75871020704d6efad4c58185082f2449f0a04`, plus the nine pre-existing local source changes listed in the [test baseline](TEST-RESULTS.md). The account scope, daily window, filename collisions, size warning and replacement-before-validation paths also exist at the committed revision. SQLite migration and statistics findings concern the working tree.

**Findings.** The audit confirmed 48 distinct defects and material issues: 5 critical, 20 high and 23 medium. There were no confirmed low-severity findings. One additional descriptor-cleanup race is suspected; no collateral descriptor loss was observed. Four optional enhancements are listed separately. [Full inventory](FINDINGS.json)

**Security and accessibility.** The service templates supply public signing-key placeholders the application accepts. An installation that retains either placeholder has an unsafe administrative session boundary. First-run ownership, all-interface HTTP and secret-encryption fallback also require attention. The audit did not inspect deployed key values. On the interface, changing a single account selection can submit a broader run, a status poll can silently go stale and a manual run can finish without a screen-reader announcement. [Security review](SECURITY-REVIEW.md) · [Accessibility review](ACCESSIBILITY-REVIEW.md)

## Decisions for the administrator

1. Keep an independently verified copy and preserve Zoom originals within their retention window. Treat successful dashboard counts as insufficient evidence for deleting a source recording. Review critical holdings against the source inventory. A broad rerun against the only archive can itself overwrite historical files.
2. Address file publication and recovery before widening discovery. Reserve a destination for each stable file identity, validate the stage before publishing, preserve prior verified bytes on every failure, and reconcile both file content and database state.
3. Prove host and date completeness. Enumerate the intended hosts with the necessary Zoom read permissions, persist source windows and unfinished attempts, and revisit already-scanned dates for delayed files. A profile-only connection test cannot certify account coverage. [Zoom user recording endpoint](https://developers.zoom.us/docs/api/meetings/#tag/cloud-recording) · [Zoom S2S request rules](https://developers.zoom.us/docs/api/using-zoom-apis/)
4. Gate deployment on protected configuration, one accountable worker and an accessible report of what needs action. Network access and first-run administration require particular care. Independently verify a clean install, backups and recovery in staging before supervising production writes.

## What works, and where trust breaks

- **Discovery.** OAuth token caching, ordinary continuation pages and isolation of ordinary account failures work in fixtures. The request targets a single user, and scheduling advances from one local “yesterday” to the next without reconciling late files, offline days or re-enabled accounts. Two empty recent months end even a manual full-history run.
- **Storage.** The client streams to a same-directory stage; an ordinary interruption can clean that stage. The final path is based on date, account name and topic. Two segment IDs can map to one path; equal lengths cause a skip and unequal lengths allow replacement. A failed incoming transfer removed an existing verified file. A parseable header with the entire audio payload removed was published and counted. A database completion flag then prevents repair even if the local file disappears.
- **Operations.** Initial scheduling, valid active reschedules and ordinary configuration updates work. On Stop/Start, the dashboard showed an active scheduler and a future execution after the executor stopped accepting work. Two valid settings/account mutations could both succeed while only one persisted. A failed download advanced the account’s success timestamp.
- **Engineering.** The application is small enough to retain. Its Flask views, provider adapter, JSON configuration and SQLite database are usable foundations. Durable discovery/transfer state, exclusive work ownership and safe file publication warrant substantial restructuring. The baseline contains no regression suite or CI workflow.

## Readiness scores

Each category below has four equally weighted controls, listed in the order scored. A **1** means available evidence meets the indicated control, **½** means partial protection, and **0** means it failed, is absent or lacks the release evidence the control requires. A zero for screen-reader verification or native deployment is an evidence gap, not a claim about all users or systems. Category score is the sum divided by four, multiplied by 100. Overall score is the weighted mean, rounded to a whole number. Recording completeness, integrity, recovery and security jointly carry 60% of the weight. This is an archive-specific engineering judgment, not a measured loss probability. Each unmet critical preservation invariant is independently a release blocker regardless of the numerical total.

| Category | Weight | Score /100 | Control credits | Controls and supporting evidence | Confidence and limits |
|---|---:|---:|---|---|---|
| Recording completeness | 19% | 12.5 | 0, 0, ½, 0 | Host coverage, late arrivals, page traversal, reconciliation. Ordinary pagination works. Missing pages, hosts and old intervals can escape. Real tenant inventory unavailable. | High for code and offline misses. |
| Download integrity | 16% | 37.5 | 1, ½, 0, 0 | Streaming stage, byte/media verification, safe publication, read-back reconciliation. Large staged writes and rejection of empty/HTML bodies work. A metadata-only file passed; valid predecessors disappeared. | High for reproduced failures. |
| Failure recovery | 12% | 12.5 | ½, 0, 0, 0 | Transient retry, durable retry state, crash recovery, missing-media repair. Bounded retry exists. Abrupt termination and missing files are not reconciled. | High for local fixtures; NAS unknown. |
| Zoom API integration | 8% | 50 | 1, ½, 0, ½ | Token lifecycle, REST pagination/error handling, host coverage, media retrieval. Per-client token caching and healthy pages work. S2S scope/addressing and expiring locators need correction. | Medium; no tenant calls. |
| Scheduling reliability | 8% | 37.5 | 1, ½, 0, 0 | Initial dispatch, time configuration, stop/start and health, exclusive execution. Initial tick and normal active reschedule worked. DST, stale status and overlaps undermine unattended use. | High on tested APScheduler versions. |
| Configuration reliability | 6% | 37.5 | 1, 0, ½, 0 | Atomic file replacement, transaction isolation, schema/backward compatibility, recovery. Failed replace preserved contents, defaults backfill missing keys; competing edits and partial migrations lost data. | High for test cases; power-loss semantics unknown. |
| Security | 13% | 25 | ½, ½, 0, 0 | Authentication/session boundary, CSRF/rendering/transport, key and storage protections, safe default deployment. Authentication, CSRF checks and TLS on Zoom calls exist. First-run and key provisioning carry serious deployment risks. | Medium; requirements and source reviewed, deployment not inspected. |
| Accessibility | 6% | 25 | ½, ½, 0, 0 | Names/structure, keyboard/focus, dynamic status, assistive-technology workflow verification. Named controls and native inputs provide a starting point. Dynamic results and focus require work. Human screen-reader acceptance is outstanding. | Limited for actual screen-reader use. |
| Operational visibility | 4% | 25 | ½, ½, 0, 0 | Current activity, recent counts, reliable per-account success, durable incident history. Last-run counts and a current operation exist. Partial failures updated the success date and restart cleared run state. | High for core status behavior. |
| Performance | 2% | 50 | 1, ½, 0, ½ | Bounded media memory, query cost, dashboard archive scans, multi-account/network efficiency. Streaming had bounded traced allocations; repeated archive scans and attendance requests grew with workload. | Medium; local measurements, no network SLA. |
| Maintainability | 2% | 50 | 1, ½, 0, ½ | Module boundaries, configuration/API separation, worker testability, dependency/deployment repeatability. Recognizable modules and working install. Global initialization, long worker and duplicated selection impede change. | Medium; source and fresh install. |
| Automated test coverage | 2% | 0 | 0, 0, 0, 0 | Baseline unit, integration, failure simulation, CI. Original project collected zero tests. Audit fixtures supply evidence and future test cases. | High for repository baseline. |
| Deployment reliability | 2% | 25 | ½, ½, 0, 0 | Supervisor setup, environment/install recipe, production web/worker ownership, graceful recovery. Native definitions exist and dependencies install. Native boot/restore and durable shutdown need staging. | Limited for native services. |

The weights sum to 100%. The unrounded weighted result is **27.375/100**. Coverage of synthetic failure modes is strongest for the archive and configuration paths. Specific Zoom tenant policies, assistive-technology use, native service installation, and production storage behavior require follow-up verification.

## Evidence and next release

Forty-seven distinct archive and operations characterization tests passed on both the installed and freshly resolved packages. Eight additional UI checks passed. A headless browser scan of eight pages and three dialogs flagged three contrast failures, and keyboard checks confirmed missing focus restoration for Edit and Delete. These tests deliberately assert the observed defects. Repeated real filesystem benchmarks, cross-process controls, independent media decoding, specialist UI/security review and advisory checks extend that evidence. See [exact runs and limitations](TEST-RESULTS.md).

The [remediation plan](REMEDIATION-PLAN.md) stages existing-archive protection and rollback first, safe publication and identity second, followed by security and credentials, complete discovery, single-worker scheduling, accessible outcomes, and measured performance work. Do not increase unattended production reliance until an authorized two-host staging tenant reconciles cleanly, seeded failures preserve prior bytes and a blind administrator can independently recognize and resolve a partial run.

## Audit documents

| Question | Report |
|---|---|
| What actually runs, and what changed locally? | [Architecture](ARCHITECTURE.md) |
| What was found and how should it be verified? | [Technical findings](CODE-REVIEW.md) · [Machine-readable inventory](FINDINGS.json) |
| Can eligible recordings be preserved reliably? | [Recording reliability](RECORDING-RELIABILITY.md) |
| What protects credentials, sessions and files? | [Security and dependencies](SECURITY-REVIEW.md) |
| Can an administrator operate independently with assistive technology? | [Accessibility and screen-reader test scripts](ACCESSIBILITY-REVIEW.md) |
| What slows down at scale? | [Measured performance](PERFORMANCE-REVIEW.md) |
| What ran, and what remains uncertain? | [Test results](TEST-RESULTS.md) · [Coverage checklist](COVERAGE-CHECKLIST.md) |
| What must change before release? | [Remediation phases](REMEDIATION-PLAN.md) · [Optional improvements](FUTURE-ENHANCEMENTS.md) |
