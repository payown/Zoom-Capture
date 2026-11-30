# Zoom Capture architecture at the audit baseline

The deployed concept is a Flask administrator interface and a daily, in-process recording worker. The local checkout adds SQLite metadata and participant statistics to the same process. The decision to count a download as complete spans HTTP, a filesystem replacement, media parsing and a database update. None of those four actions alone proves that a recoverable recording exists.

The baseline is the November 30, 2026 working tree on `main`, based on `06e75871020704d6efad4c58185082f2449f0a04`. Its six modified tracked files and three extra source files matter. A checkout of that commit alone runs a different archive-state implementation. [Baseline and tools](TEST-RESULTS.md)

## Components and entry points

| Component | Responsibility and storage | Entry points |
|---|---|---|
| Flask application | Serves eight rendered pages (including setup/login), JSON APIs, log attachments, attendance and meeting exports. Shared password and signed browser session gate access. | `app.py:29–52,59–227,248–303,308–773` |
| Configuration | JSON beside the module. Reads backfill absent top-level keys; account mutations use generated internal UUIDs. A separate file lock protects each load/save. Same-directory temporary file plus replacement protects against many failed writes. | `config_manager.py:17–37,98–155,166–284` |
| Zoom provider adapter | Holds a Requests session and cached S2S token per account/client instance, lists paginated user recordings, streams returned URLs and optionally queries attendance. Profile test has a different scope and purpose from listing. | `zoom_api.py:35–99,99–202,235–345` |
| Worker | One in-memory APScheduler background scheduler, one daily cron job. Manual work uses a new daemon thread. Both call the same worker; accounts and recordings are serial inside that worker. | `scheduler.py:75–181,200–243,317–473` |
| Archive filesystem | FileManager builds date/account/topic paths; provides filename sanitization, size checks, Mutagen inspection, cleanup and archive statistics. ZoomClient owns the actual stage and replace operation. | `file_manager.py:21–158`, `zoom_api.py:235–288` |
| SQLite and analytics | Database alongside source; WAL plus indexes. A row per reported recording file, global ID primary key; attendance rows per collection. The daily_stats table has no ingestion/query caller. Runtime shares one connection. | `stats_manager.py:14–89,91–207,211–419`, `stats_collector.py:13–53` |
| Presentation | Jinja templates, JS fetch helper and toasts, CSS; Bootstrap, icons and Chart.js fetched from a CDN. Dashboard status, archive counts, account management, manual runs, daily logs and statistics. No recording contents browser or media retrieval route. | `templates/`, `static/js/app.js`, `static/css/style.css`, Flask route inventory |
| Service managers | Two examples start the Python script. systemd sets a service user and restarts the process; launchd requests RunAtLoad, KeepAlive and separate console files. | `services/zoom-archival.service`, `services/zoom-archival.plist` |

## Recording lifecycle

```mermaid
flowchart TD
  Schedule[Host-local daily cron] --> Worker[Shared download routine]
  Manual[Manual web request] --> Worker
  Worker --> Settings[Read settings and eligible account snapshots]
  Settings --> Auth[Per-account Zoom OAuth grant]
  Auth --> Pages[List pages for one user and date range]
  Pages --> Index[Insert discovered file metadata in SQLite]
  Index --> Audio[Select M4A candidates]
  Audio --> People[Fetch and store participant metadata]
  People --> Identity{Session or database says downloaded?}
  Identity -->|Yes| Skip[Count as skipped]
  Identity -->|No| Path[Build date/account/topic path]
  Path --> Size{Existing path matches size?}
  Size -->|Yes| Skip
  Size -->|No| Stage[Stream into temporary file]
  Stage --> Publish[Replace destination]
  Publish --> Check[Parse MP4 container]
  Check -->|Accepted| Done[Update database and download count]
  Check -->|Rejected| Delete[Remove destination and record error]
  Done --> Result[In-memory status and optional daily log]
  Skip --> Result
  Delete --> Result
```

1. Script startup loads the environment, creates the Flask application, initializes SQLite and attempts to migrate legacy JSON download history at import. The script entry point also initializes logging, ensures the configuration and starts cron before serving HTTP. Importing as WSGI performs the data initialization but does not start cron. [Entry point](../../app.py)
2. A normal daily job asks for **yesterday on the server**. Manual execution accepts a date or “all,” optionally with selected internal account IDs. Without explicit IDs the worker selects enabled accounts. With explicit IDs it matches the IDs regardless of the enabled flag. It reads account credentials and archive settings once near job start. Renaming, disabling or deleting an account does not recall data or an in-flight client. Path changes ordinarily take effect on the next job.
3. Each account authenticates, collects all returned pages for the range, ingests file metadata from those meetings and accumulates audio candidates. “All” scans calendar months newest-first, with a two-consecutive-empty-month stop and a 120-month cap. A failed discovery request can abandon the account’s candidates before transfer. A failing account normally records an error and yields to the next; a slow one delays them all.
4. For a new eligible file, the worker uses meeting start date and account display name to form the destination. File IDs govern session and database skips; a separate matching-size filename shortcut can skip a different identity. The optional statistics work runs ahead of those checks. Multiple instances, segments and hosts therefore exercise different identity assumptions at different stages.
5. The downloader stages in the target directory, checks HTTP status, streams chunks, logs an expected-size mismatch and replaces the destination. Only then does the worker inspect the container and mark the ID downloaded or remove a failed destination. A successful index update is separate from publication. A restart can observe either side of that gap. [Recording evidence and provider contract](RECORDING-RELIABILITY.md)
6. Completion writes a process-local result, then optional daily text. System console and summaries are different channels. The dated summary is named for the machine’s current day; its prose may describe an older target date. An administrator cannot reconstruct all discovered/skipped/pending files from it. HTTP log reads expose the current dated file, including an optional error/warning substring filter.

## Configuration, startup and recovery boundaries

The config file carries paths, time, accounts, dashboard password hash and, for older versions, download history. Only the client secret has optional Fernet protection. Backfilling defaults preserves unrecognized top-level keys on an ordinary round-trip. There is no schema version, validated backup, or application restore operation. Atomic replacement reduces the risk of torn JSON under ordinary write failures. It cannot protect concurrent independent mutations of stale snapshots. Exact data on disk after power loss depends on the storage and flush guarantees. [File locking](https://py-filelock.readthedocs.io/en/latest/) · [Config probes](tests/operations.py)

The database is outside the configurable archive root. Moving the root changes subsequent destinations, and existing completion flags can continue suppressing downloads. Moving the code directory without its config, signing/encryption keys, database or service permissions can change behavior even if every existing recording remains intact. Back up configuration/keys through restricted channels and take a consistent SQLite backup using its backup API or a properly quiesced snapshot. Copying only the database file while WAL is active can omit committed state. Keep the worker database local even when the media root is network storage. [SQLite WAL](https://www.sqlite.org/wal.html) · [Python SQLite backup](https://docs.python.org/3.13/library/sqlite3.html#sqlite3.Connection.backup)

The scheduler has a volatile memory job store. Under the tested 3.x resolution, the registered job coalesces due executions, permits one scheduler instance of that job and has one second of misfire grace. This does not govern manual threads or other processes. On restart only a new future job is scheduled; missed dates are not recovered. The code uses a status flag set on Start and Stop. The service stop method uses non-waiting shutdown, and the script's finally block is not a durable interruption protocol. A clean supervisor restart restores process liveness without establishing archive coverage. [APScheduler 3.x](https://apscheduler.readthedocs.io/en/3.x/userguide.html) · [Flask deployment](https://flask.palletsprojects.com/en/stable/deploying/)

## Repository history and documentation discrepancies

| Evidence | Implication |
|---|---|
| Initial application, February 14 (`459b550`), followed by ignore-rule cleanup (`6daf35f`); authentication/encryption/rate limiting (`c5449ed`), dotenv loading (`d57d04d`) and manual credential decryption (`06e7587`) followed February 15. | The tracked file `fixed` is historical review material, not executable proof. Current behaviors were traced independently. |
| README advertises archived-recording browsing and lists five installed libraries. | There is no archive browser or recording download route. Eight Python packages are declared. SQLite, attendance statistics, chart assets and their data lifecycle are absent from the structure guide. |
| README begins with Settings and describes localhost. | First use also requires password setup; the script listens on all interfaces. Remote exposure depends on deployment. Scope/profile instructions do not establish whole-account recording access. |
| Two service templates set installation paths, environment placeholders and restart policies. | No installer provisions the service account, ownership, writable data/log directories, reverse proxy or backups. No Windows service definition, CI workflow, release dependency lock, tested upgrade procedure or deployment script was present at baseline. |
| UI says “all” and suggests using manual runs to re-download. | Sparse history can stop discovery early. Existing IDs are skipped even when their files are missing. The app can reprocess a date without repairing its contents. |

## Architecture decision

Reviewing the committed sources separately established that the critical discovery and publication paths predate the local statistics work. At HEAD, scheduler lines 197, 267, 316, 335–352 and 367 already implement yesterday-only selection, the sparse-month stop, the path/size shortcut, validation after publication and deletion of a final path on failure. The committed Zoom client lines 189, 268–274 and 298 already select one user, warn on a size mismatch and replace the destination. The completed SQLite migration, attendance, shared-connection and aggregate findings apply specifically to the local additions. Reverting just the statistics changes would leave the critical archive risks in place.

Retain the Flask dashboard, JSON configuration, Requests provider adapter, existing archive layout and usable SQLite foundations. Give one supervised worker ownership of discovery, leases and publication; give the web app read/command access to durable run state. A separate distributed queue or a different web framework is unnecessary for the measured scale. Add explicit state transitions, migration and read-only legacy reconciliation before changing how new archive paths are allocated. [Implementation phases](REMEDIATION-PLAN.md)
