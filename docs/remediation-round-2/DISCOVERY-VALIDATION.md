# Discovery, dispatch and archive handoff

## Evidence and scope

The independent baseline is commit `892e82c`. Its 12 historical discovery characterization checks demonstrate the failure modes recorded in [the independent review](../independent-review/evidence/discovery_review.md). On that commit the first 12 assertions for corrected behavior in `tests/test_discovery_round2.py` yielded eight failures, two errors and two passing controls. The historical characterization retains its original assertions.

The current acceptance suite uses actual worker admission, threads, kernel locks, SQLite, HTTP response parsing, FFmpeg and filesystem publication in disposable directories. Its HTTP boundary supplies synthetic data and errors. A child worker exits abruptly while owning a scheduled job. Separate cases simulate elapsed calendar time, a long-running media page, and blocked attendance reads. Synthetic elapsed times are not throughput benchmarks.

## Finding coverage

| Finding | Local evidence and resulting behavior |
|---|---|
| DISC-01, ARC-01, ARC-08, ARC-10 | The recording count covers the mixed list and separate participant audio. Occurrence detail recovers an omitted M4A. A malformed collection leaves a gap while a valid sibling archives. An occurrence remains queued when a detail read fails even if later list results omit it. A duplicate ID cannot fulfill two expected file entries. A mismatched occurrence UUID is rejected during link renewal and pending-file retry. |
| DISC-02, DISC-07, ARC-02, ARC-07 | Fast continuation draining precedes media handling. The earlier advertised page count remains binding on subsequent responses. Ordinarily interrupted page processing persists stable IDs and sanitized metadata. A changed listing after restart still recovers an earlier observed file. Quiet historical intervals continue through subsequent dates. |
| DISC-03, DISC-04, DISC-05, ARC-02, OPS-03 | Durable account and host ranges survive provider failures, rate limits and restarts. A failed first roster followed by 21 days offline retains the intervening dates beyond a six-day history setting. A new track on a previously scanned occurrence is archived. Departed hosts and three independently complete detail reads omitting a known file stay actionable. Expired occurrence detail is distinguishable from temporary failure. Date-specific status tests put 102 unrelated older gaps ahead of a target file and still require a partial result. |
| DISC-06, OPS-01, OPS-03 | Contending manual jobs and a scheduled call leave the original owner intact. Busy 23:59 work is retained past midnight. Thread-start failure leaves a retryable occurrence. Abrupt child process death after consuming the schedule watermark requeues the abandoned occurrence on restart. |
| DISC-08, PERF-02 | Four blocked attendance readers cannot prevent the fifth account's audio from reaching the archive. The test asserts five verified database receipts before releasing the readers. Temporary-account sessions close at the end of the job. |
| ARC-11 | Independently observed meeting and segment instants survive UTC midnight. A later response that omits segment time keeps the observed segment day. Earlier receipts with only a day continue to work. Archive route and date-filter coverage resides in the separate preservation suite. |
| PRES-01, PRES-02, ARC-05 and ARC-06 handoff | Conflicting source sizes revoke stale receipt authority at both roots while preserving original bytes. Two host selectors resolving to the same object cannot conceal a conflicting size in one run. A completed staged recording recovers on a normal worker restart before failed authentication. A replacement source tested at a second root restores to the old root offline while the original bytes retain their digest. |

## Defects found while challenging the remediation

- The first gap view applied its 100-row cap before date filtering. The archive reviewer reproduced a target-date job reporting success with a departed pending file. The SQL now applies date and account predicates before counting or paginating.
- Replacing two conflicting positive source sizes with a missing size allowed an earlier receipt to supply stale authority. Conflicts now invalidate the receipt across every recorded root. A later observation through a second selector also invalidates the first run outcome and corrects its verified counters.
- Previously a worker authenticated before restoring a stage that was already complete, synchronized and decodable. A synthetic outage left zero verified files. The normal job now performs local recovery before provider access. The independent offline recovery command remains available.
- A response advertising three pages could be silently accepted after only two if the final response omitted the count. The worker retains the earlier count through termination. The suite also covers explicit nonterminal counts on recording and attendance pages.
- An incomplete occurrence was deleted from the discovery queue immediately after attempted expansion. After a one-time detail failure and a changed listing, the original run enumerated no separate M4A. The worker now retains unsettled occurrences until their inventory completes.
- A malformed separate-track collection suppressed the valid mixed track. The worker retains and verifies valid siblings, with an unresolved interval for the remaining collection.
- After an initial failed roster and prolonged downtime, the next fresh roster could omit intervening dates from its plan. The regular account observation and its requested range are now committed together before contacting the provider.
- An HTTP 410 on an occurrence detail left the historical interval retrying with a generic reason. A solely inaccessible detail is now an actionable unavailable range. A mixed range containing another retryable discovery fault remains eligible for retry.
- The original archive-worker regression exposed a stale in-memory waiting result when a retained occurrence without a saved locator preceded its fresh complete listing. Newer usable source evidence supersedes an earlier waiting outcome within that job. The original assertion requiring two verified skips is retained.

## Repeat the checks

From the repository root, use the revision's qualified Python environment and FFmpeg on PATH.

```text
python -I -B tests/test_discovery_round2.py
python -B -m unittest discover -s tests -p test_worker_discovery.py
python -B -m unittest discover -s tests -p test_worker_runtime.py
python -B -m unittest discover -s tests -p test_archive_worker.py
python -I -B tests/test_archive_integrity.py
```

The 27 round-two discovery regressions passed on Windows with Python 3.12.16 and FFmpeg 9.1 in 34.195 seconds. The older development environment also ran the 19 pre-existing discovery checks, eight scheduler checks and original archive-worker check successfully. The complete release environment and full-suite counts are in the [runtime requirements](RUNTIME-REQUIREMENTS.md) and [implementation summary](IMPLEMENTATION-SUMMARY.md).

## External acceptance

The official contract reviewed on November 30, 2026 documents the S2S account credentials grant, per-user recording lists, occurrence UUID encoding, recording file metadata, separate audio and continuation pagination. A recording list can only describe objects the tenant still exposes. The test fixtures cannot establish tenant grants, retention settings, remote content identity where the source gives contradictory evidence, or actual storage timing under a provider continuation deadline. [Zoom S2S OAuth](https://developers.zoom.us/docs/internal-apps/s2s-oauth/) · [Meetings and recordings](https://developers.zoom.us/docs/api/meetings/) · [Pagination](https://developers.zoom.us/docs/api/pagination/) · [Granular scopes](https://developers.zoom.us/docs/internal-apps/oauth-scopes-granular/)

For staging, compare independent expected host, occurrence and file identifiers against the archived inventory. Include at least two explicitly intended hosts, a renamed or deactivated host, provider retention and permission changes, a separate participant audio file, overlapping dates and a late recording. Retain evidence for files or intervals whose source is unavailable. Real Zoom tenants, target storage, native supervisors and assistive technologies require their respective acceptance procedures.
