# Optional improvements

Preserving every eligible file, detecting and reporting gaps, safe migration, authentication, accurate operational status and accessible workflows are release requirements. The options below can be decided after those requirements pass. [Release gates](REMEDIATION-PLAN.md)

## ENH-01 · Search a read-only archive inventory

Administrators could locate a meeting by date, account or topic and distinguish verified media from a discovery row. Worth pursuing after indexing, reconciliation and access controls. Start with metadata; make media access a separate decision.

**Effort** — Medium. Search could disclose sensitive topics across roles. Archive files and paths must remain read-only.

**Acceptance** — A keyboard-only user can find a synthetic occurrence by date and account; ambiguous legacy matches are explicitly labeled. The README already claims browsing. Correcting the documentation is required even if this feature is deferred.

## ENH-02 · Send opt-in failure and retention-deadline notifications

An administrator can learn about a failed host or expiring source without polling the dashboard. Worth pursuing after durable run and retry state exists. Begin with one configured delivery target and deduplication per incident.

**Effort** — Medium. Retries can spam recipients or disclose meeting information. Use counts and private dashboard links.

**Acceptance** — An unresolved incident sends one redacted notification, recovery clears it, and opt-out is respected. A local health endpoint or service monitor can consume the same ledger without an outbound integration.

## ENH-03 · Forecast storage runway

Operators with a growing archive could estimate days of available space across configured roots. Defer forecasting until actual free-space reporting, mount identification and safe handling of a full disk work.

**Effort** — Low to medium. Growth is bursty and NAS quotas may differ from filesystem free space.

**Acceptance** — A labeled estimate shows its interval and unknown values for unavailable mounts without presenting a guarantee. A simple available-space threshold may meet small installations’ needs.

## ENH-04 · Allow bounded parallel transfers

High-volume installations could reduce time-to-archive for independently leased files and accounts. Defer until measurements on representative links show missed deadlines after removing redundant requests. The 20-account benchmark alone does not justify a worker pool.

**Effort** — High. New concurrency can increase Zoom throttling and expose collisions or shared database state.

**Acceptance** — With a stated concurrency/quota limit, completion improves against a serial control while every file remains verified exactly once. Retain serial transfers with fair per-account scheduling and independent retry eligibility.
