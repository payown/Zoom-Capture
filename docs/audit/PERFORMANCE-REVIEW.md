# Performance review

**Opening the dashboard spent a median of 2.60 seconds counting 20,000 local files before HTML rendering could begin.** A repeat run against 20 synthetic accounts with five previously captured meetings each issued 100 attendance requests before or between archive checks. Both costs are avoidable without changing the media transfer architecture. The streaming writer used about 0.02 MiB of traced Python allocations at both 8 MiB and 128 MiB transfer sizes in this fixture.

## Methods and interpretation

Measurements used the current working tree copied into a new temporary directory on the Windows audit host. The harness blocked external HTTP, supplied generated in-process Zoom responses, and used a real temporary SQLite database and filesystem. Three timed samples followed one warm-up for scans, log handlers and read queries. The numbers describe this machine’s warm local cache. Concurrent load on the host was uncontrolled. One-byte surrogate files model the metadata walk because the scanner reads their directory entries and lengths, never their contents. Original recordings and configurations were not opened.

Memory values are peak allocations traced by Python for the isolated operation. They exclude most native allocations, kernel file cache, remote transport, browser memory and other processes. Local disk-write timings do not predict remote transfer throughput. No installed production service or live account was measured. [Python allocation tracing](https://docs.python.org/3.13/library/tracemalloc.html)

## Dashboard archive inventory

| M4A files | Date directories | Warm scan times, milliseconds | Median |
|---:|---:|---|---:|
| 1,000 | 10 | 104.90, 115.82, 125.55 | 115.82 ms |
| 10,000 | 100 | 1,255.72, 1,223.29, 1,165.97 | 1,223.29 ms |
| 20,000 | 200 | 2,595.65, 2,770.64, 2,296.85 | 2,595.65 ms |

The benchmark used five account directories per date and asserted that the file count and total bytes matched the fixture at each size. A 20-fold increase in files increased the median scan time about 22-fold. The synchronous Flask dashboard calls this helper on each page request. Status polling uses a smaller endpoint and does not scan the archive on every poll. The dashboard can reload the page once a running job finishes. Server-rendered latency also includes configuration reads, decryption and template rendering, which were outside this scan measurement. See `file_manager.py:125–157`, `app.py:249–270` and `templates/dashboard.html:149–167`. **PERF-01.**

Make the last physical scan and its freshness visible and refresh it outside the interactive request. A stored count of downloaded IDs has different semantics from a physical inventory. The distinction matters when externally moved files or unavailable storage are possible. A read-only periodic walk is suitable for reconciling large legacy collections. Remote/NAS metadata latency depends on its protocol, mount options, caching and concurrent workload and was not projected from these samples. [Python directory traversal](https://docs.python.org/3.13/library/os.html#os.walk)

## Serial accounts and attendance requests

The real account loop, OAuth client and SQLite statistics manager processed one mock page and five distinct meeting occurrences per account. All file IDs had an existing completion timestamp. Each attendance request had one empty page. The clock’s deliberate sleeps were intercepted and counted. Simulated network latency was zero.

| Accounts | Token POSTs | Recording-list GETs | Participant GETs | Media GETs | Skips | Requested sleep |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 1 | 5 | 0 | 5 | 0.8 s |
| 5 | 5 | 5 | 25 | 0 | 25 | 4.0 s |
| 10 | 10 | 10 | 50 | 0 | 50 | 8.0 s |
| 20 | 20 | 20 | 100 | 0 | 100 | 16.0 s |

These are counted mock calls and recorded sleep **requests**. The 20-account fixture made 140 requests. For illustration only, 100 ms per request would add about 14 seconds to the explicit 16 seconds of delays before database and filesystem work. Retries, pagination, actual token expiry and disk I/O alter that estimate. An authentication or other ordinary account failure usually allows the next account to proceed. One slow account delays all accounts behind it in that job. The per-account requests session allows connection reuse, and short-lived tokens are cached within the account client. Creating one client per account/run explains the token counts. See `scheduler.py:222–265,303–344`, `stats_collector.py:27–48`, and `zoom_api.py:41–49,63–95`. **PERF-02.** [Requests sessions](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects) · [Zoom rate limits](https://developers.zoom.us/docs/api/rate-limits/)

After stable archive identity and job claims exist, prioritize ready downloads and give optional attendance collection its own completion, refresh and retry state. Measure account backlog against the required retention margin before adding parallel workers. More concurrent transfers would currently amplify filename/ledger races, contend for storage and consume upstream quota.

## Recording pages and streamed media

| Meetings returned | HTTP pages | Peak traced allocations during listing |
|---:|---:|---:|
| 300 | 1 | 0.36 MiB |
| 3,000 | 10 | 2.43 MiB |
| 10,000 | 34 | 7.73 MiB |

The mock transport generated JSON responses on demand, each with one small M4A entry per meeting. `ZoomClient.list_recordings` retained all decoded meetings for the requested interval. This peak includes the fixture’s JSON creation/decoding overhead. The scheduler also accumulates flattened file metadata for every requested month before transferring anything; that additional memory was outside this page benchmark. Queueing validated pages incrementally would improve failure recovery as well as peak memory. No evidence here calls for replacing the requests library. See `zoom_api.py:168–202` and `scheduler.py:243–305`. [Zoom pagination](https://developers.zoom.us/docs/api/pagination/)

| Synthetic body staged locally | Single elapsed measurement | Peak traced allocations |
|---:|---:|---:|
| 8 MiB | 38.09 ms | 0.02 MiB |
| 128 MiB | 306.62 ms | 0.02 MiB |

The actual download writer iterated a reusable 8 KiB zero-filled test chunk, wrote it to a temporary sibling and promoted the result; the resulting on-disk sizes matched. These timings include instrumentation and fixture overhead, memory buffering, and filesystem calls. They exclude TLS, real networking, ffmpeg, Mutagen and durability after physical power loss. Chunking keeps the working set of the writer small in this workload. A 300-second Requests timeout applies to periods of inactivity during the read and cannot bound the wall time of a long but progressing stream. A multi-hour recording, a live redirect, a slow share, and multiple simultaneous media transfers were not benchmarked. See `zoom_api.py:249–276`. [Requests streaming](https://requests.readthedocs.io/en/latest/user/advanced/#body-content-workflow)

## Statistics reads and log browsing

SQLite was populated in a temporary database with one M4A per synthetic occurrence, spread across 20 accounts and 28 dates. Inserts used a batch for fixture setup. The timings describe reads only.

| Recording rows | Whole-store summary, median | One-day daily summary, median |
|---:|---:|---:|
| 1,000 | 0.62 ms | 0.22 ms |
| 20,000 | 21.98 ms | 3.99 ms |

The summary scans and groups records. The daily query applies `DATE(recording_start)` in its predicate. The existing raw timestamp index cannot supply a direct narrow date-range lookup for that expression in the same way as a range predicate on the indexed column. Current local response times do not justify a general caching layer for SQL reads. If growth causes material query latency, inspect the actual statement and query plan on representative data and consider half-open, timezone-defined range predicates first. The statistics page issues separate calls for its summary, daily chart, accounts, meeting types, topics and participants. The measured queries are only two of those. Arithmetic and repeated-participant correctness are covered in the code review. See `stats_manager.py:55–58,211–274` and `templates/stats.html:277–419`. [SQLite query plans](https://sqlite.org/eqp.html)

| Log size | View | Median handler time | Actual JSON bytes | Peak traced allocations |
|---:|---|---:|---:|---:|
| 1 MiB | All lines | 9.92 ms | 1,064,496 | 3.54 MiB |
| 1 MiB | Errors only | 7.61 ms | 16,647 | 2.76 MiB |
| 8 MiB | All lines | 54.85 ms | 8,515,741 | 28.31 MiB |
| 8 MiB | Errors only | 45.39 ms | 133,026 | 22.08 MiB |

The actual Flask log handler ran in a request context using generated UTF-8 text with approximately one error per 64 lines. The unfiltered response to an 8 MiB file occupied about 8.12 MiB of JSON. Optional 30-second refresh on a static log that size projects to about 975 MiB per hour per tab before transport compression. This is an estimate from observed response size, not a measured network trace. Even the filtered request first read the whole file and then split it into lines. The route reads the active file for the selected date and does not concatenate the rotated siblings. The separate download route uses `send_file`. Use a bounded initial tail and incremental refresh with cursor reset on rotation. Keep full file retrieval and accessible access to earlier log lines. See `app.py:556–604` and `templates/logs.html:49–103`. **PERF-03.** [Flask response APIs](https://flask.palletsprojects.com/en/stable/api/#flask.json.jsonify)

## Independent reliability controls

Two tests challenged the earlier operations observations with different entry paths and controls. Both ran solely against copied modules and disposable state.

- **Scheduler restart.** Instead of adding an independent one-shot marker, the harness moved the production job registration’s next run to the present. It observed the actual execution event on the first start. After stopping and restarting the same service object, its scheduled submission raised a RuntimeError indicating the executor was shut down while the service still reported active. A fresh service object successfully dispatched its registered job immediately. This separates the failure from the job function, cron time, system load, Flask, and Zoom availability. See `scheduler.py:93–119`. [APScheduler 3.x background scheduler](https://apscheduler.readthedocs.io/en/3.x/modules/schedulers/background.html) · [Python executor shutdown](https://docs.python.org/3.13/library/concurrent.futures.html#concurrent.futures.Executor.shutdown)
- **Configuration locking.** A separately launched Python process successfully updated the time after the parent’s public add-account method read the prior configuration and before it saved its new account. A second read confirmed the new time existed on disk before the parent saved. The parent completed normally and restored the old time. Running the same two public operations serially preserved both fields. This reproduces the lost update across processes with the real FileLock and atomic replacement. The hook chooses a legal interleaving; it measures reachability, not natural frequency. See `config_manager.py:123–145,166–183,233–241`.

## Reproduction and limits

Run from the repository root in a single PowerShell session. The benchmark creates and cleans its temporary files, never starts an HTTP listener, and never calls a production endpoint.

```powershell
$auditEnv = Join-Path ([IO.Path]::GetTempPath()) 'zoom-performance-audit'
python -m venv --without-pip --system-site-packages $auditEnv
$auditPy = Join-Path $auditEnv 'Scripts/python.exe'
& $auditPy -I -B docs/audit/tests/performance.py
```

The first full run produced the scan, request-count, list-memory, SQL, log and independent-control results above. The streaming fixture was added afterward and executed with `--media-only`. A second run of the delivered script executed all of these operations together. Both independent controls, request counts, list/log peak allocations and streaming peak allocations agreed. Repeat archive scan medians were **385.66 ms, 4,656.23 ms and 8,087.38 ms** for the same three sizes; the 20,000-file scan still took seconds on every trial. With host load uncontrolled, the two series show the risk of quoting a single timing as a service-level guarantee. All three measurement runs exited successfully. An initial harness run stopped at context-manager construction before any measurements; a corrected harness produced the reported data. No test count is inferred from benchmark rows. [Benchmark and controls](tests/performance.py)

Full browser paint, live CPU utilization, time spent on DNS/TLS, lossy network conditions, specific disk models, read caches, compression and production concurrency were outside these measurements. CPU/process RSS profiling and a cold NAS benchmark need representative deployment infrastructure. The immediate changes with measured payoffs are removing filesystem scans from dashboard requests, moving redundant attendance reads out of archive execution, and bounding large log responses.
