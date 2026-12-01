"""Single-host scheduler ownership and durable job reporting shared by web processes."""

import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from filelock import FileLock, Timeout
from tzlocal import get_localzone_name

from log_storage import DailyLogHandler, log_directory

logger = logging.getLogger(__name__)


def now_utc():
    return datetime.now(timezone.utc)


def safe_label(label):
    return " ".join(str(label).split())[:150]


def deadline(day: date, clock: str, zone: ZoneInfo):
    """Return the first occurrence of a wall time, advancing past a DST gap."""
    hour, minute = map(int, clock.split(":"))
    wall = datetime(day.year, day.month, day.day, hour, minute)
    while True:
        local = wall.replace(tzinfo=zone, fold=0)
        if local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == wall:
            return local
        wall += timedelta(minutes=1)


def empty_result(kind, accounts):
    return {
        "job_id": uuid.uuid4().hex,
        "kind": kind,
        "state": "running",
        "success": False,
        "start_time": now_utc().isoformat(),
        "end_time": None,
        "accounts_processed": 0,
        "recordings_discovered": 0,
        "recordings_downloaded": 0,
        "recordings_skipped": 0,
        "awaiting_availability": 0,
        "retry_required": 0,
        "action_required": 0,
        "current_account": None,
        "current_operation": "Starting",
        "accounts": [
            {
                "id": a["id"],
                "account": safe_label(a["custom_name"]),
                "host_mode": a.get("host_mode"),
                "state": "queued",
                "hosts": [],
            }
            for a in accounts
        ],
        "errors": [],
    }


class RunLedger:
    def __init__(self, path):
        self.path = Path(path).resolve()
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS worker_runs (
                    job_id TEXT PRIMARY KEY, started TEXT NOT NULL, state TEXT NOT NULL,
                    success INTEGER NOT NULL, result TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS worker_started ON worker_runs(started);
                CREATE TABLE IF NOT EXISTS worker_clock (
                    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 1,
                    heartbeat TEXT, last_day TEXT, next_run TEXT, fault TEXT);
                INSERT OR IGNORE INTO worker_clock(id,enabled) VALUES(1,0);
                CREATE TABLE IF NOT EXISTS worker_due(
                    id INTEGER PRIMARY KEY CHECK(id=1), first_day TEXT NOT NULL,
                    through_day TEXT NOT NULL,retry_at REAL NOT NULL DEFAULT 0,fault TEXT);
                CREATE TABLE IF NOT EXISTS attendance_maintenance (
                    id INTEGER PRIMARY KEY CHECK(id=1), last_success TEXT, fault TEXT);
                INSERT OR IGNORE INTO attendance_maintenance(id) VALUES(1);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def acquire(self, purpose):
        lock = FileLock(str(self.path) + "." + purpose + ".lock", thread_local=False, mode=0o600)
        lock.acquire(timeout=0)
        return lock

    def save(self, result, scheduled_day=None):
        with self.connection() as db:
            db.execute(
                "INSERT INTO worker_runs VALUES (?,?,?,?,?) ON CONFLICT(job_id) "
                "DO UPDATE SET state=excluded.state,success=excluded.success,result=excluded.result",
                (
                    result["job_id"],
                    result["start_time"],
                    result["state"],
                    int(result["success"]),
                    json.dumps(result),
                ),
            )
            if scheduled_day:
                db.execute("UPDATE worker_clock SET last_day=? WHERE id=1", (scheduled_day,))
                db.execute("DELETE FROM worker_due WHERE id=1 AND through_day<=?", (scheduled_day,))

    def pending_day(self, day=None, first_day=None):
        with self.connection() as db:
            if day:
                db.execute("""INSERT INTO worker_due(id,first_day,through_day)
                    SELECT 1,?,? FROM worker_clock WHERE id=1 AND (last_day IS NULL OR last_day<?)
                    ON CONFLICT(id) DO UPDATE SET through_day=MAX(through_day,excluded.through_day)""",
                           (first_day or day, day, day))
            row = db.execute("SELECT * FROM worker_due WHERE id=1").fetchone()
            return dict(row) if row else None

    def defer_day(self, until):
        with self.connection() as db:
            db.execute("""UPDATE worker_due SET retry_at=?,fault='Scheduled dispatch failed. Its occurrence is retained for retry.'
                        WHERE id=1""", (until,))

    def recover(self):
        # Caller holds the OS job lock. Its previous holder cannot still publish.
        with self.connection() as db:
            rows = db.execute("SELECT result FROM worker_runs WHERE state='running'").fetchall()
        for row in rows:
            result = json.loads(row[0])
            result.update(
                state="awaiting_retry",
                success=False,
                end_time=now_utc().isoformat(),
                current_account=None,
                current_operation=None,
            )
            result["errors"].append(
                {
                    "account": "System",
                    "type": "INTERRUPTED",
                    "error": "Worker stopped. The next run reconciles interrupted work.",
                }
            )
            # The job outcome and the renewed occurrence are committed together.
            with self.connection() as db:
                db.execute("UPDATE worker_runs SET state=?,success=0,result=? WHERE job_id=?",
                           (result["state"], json.dumps(result), result["job_id"]))
                if result["kind"] == "scheduled" and result.get("scheduled_through"):
                    db.execute("""INSERT INTO worker_due(id,first_day,through_day) VALUES(1,?,?)
                        ON CONFLICT(id) DO UPDATE SET first_day=MIN(first_day,excluded.first_day),
                            through_day=MAX(through_day,excluded.through_day)""",
                               (result.get("scheduled_from") or result["scheduled_through"], result["scheduled_through"]))

    def clock(self, **fields):
        if not set(fields) <= {"enabled", "heartbeat", "next_run", "fault"}:
            raise ValueError("Unknown scheduler field")
        with self.connection() as db:
            if fields:
                updates = ", ".join(key + "=?" for key in fields)
                db.execute(
                    "UPDATE worker_clock SET " + updates + " WHERE id=1", tuple(fields.values())
                )
            return dict(db.execute("SELECT * FROM worker_clock WHERE id=1").fetchone())

    def get_run(self, where="1", args=()):
        with self.connection() as db:
            row = db.execute(
                "SELECT result FROM worker_runs WHERE "
                + where
                + " ORDER BY started DESC,rowid DESC LIMIT 1",
                args,
            ).fetchone()
            return json.loads(row[0]) if row else None

    def attendance_maintenance(self, *, checked=None, fault=None):
        with self.connection() as db:
            if checked or fault:
                db.execute("UPDATE attendance_maintenance SET last_success=COALESCE(?,last_success),fault=? WHERE id=1",
                           (checked, fault))
            return dict(db.execute("SELECT last_success,fault FROM attendance_maintenance WHERE id=1").fetchone())


class WorkerRuntime:
    """The scheduler lock lives for the owner clock's lifetime. The run lock also covers manual jobs."""

    def __init__(self, config, db_path, maintenance=None, offline=False):
        self._config = config
        self.ledger = RunLedger(db_path)
        self._control = threading.RLock()
        self._clock_thread = None
        self._quit = threading.Event()
        self._wake = threading.Event()
        self._workers = set()
        self._workers_lock = threading.Lock()
        self._closing = False
        self._checked_retries = 0
        self._maintenance = maintenance
        self._offline = offline
        self._maintenance_day = None
        self._maintenance_retry = 0

    def start_service(self):
        """Start the owning clock if free; honor the persisted scheduler preference."""
        with self._control:
            if self._closing:
                raise RuntimeError("Worker is shutting down.")
            if self._clock_thread and self._clock_thread.is_alive():
                self._wake.set()
                return
            try:
                lock = self.ledger.acquire("scheduler")
            except Timeout:
                return
            self._quit.clear()
            ready = threading.Event()
            self._clock_thread = threading.Thread(
                target=self._clock_loop, args=(lock, ready), name="archive-clock", daemon=True
            )
            try:
                self._clock_thread.start()
            except BaseException:
                lock.release()
                raise
        if not ready.wait(10):
            raise RuntimeError("Scheduler did not report ready. Check state storage availability.")

    def start(self):
        if self._offline:
            raise RuntimeError("Restart without offline inspection before enabling scheduling.")
        self._validate_schedule(self._config.get_settings())
        self.ledger.clock(enabled=1, fault=None)
        self.start_service()
        self._wake.set()

    def stop(self):
        self.ledger.clock(enabled=0, next_run=None)
        self._wake.set()

    def shutdown(self):
        with self._control:
            self._closing = True
            self._quit.set()
            self._wake.set()
            clock = self._clock_thread
        if clock and clock is not threading.current_thread():
            clock.join()
        self.wait_for_jobs()

    def wait_for_jobs(self):
        while True:
            with self._workers_lock:
                workers = list(self._workers)
            if not workers:
                return
            for worker in workers:
                worker.join()

    @staticmethod
    def _validate_schedule(settings):
        clock = settings.get("run_time", "13:00")
        zone = ZoneInfo(settings.get("timezone") or get_localzone_name())
        deadline(now_utc().date(), clock, zone)
        return clock, zone

    def reschedule(self, new_time):
        settings = self._config.get_settings()
        self._validate_schedule({**settings, "run_time": new_time})
        self._wake.set()

    def _clock_loop(self, lock, ready):
        try:
            self._active_run()
            while not self._quit.is_set():
                try:
                    self._tick()
                except Exception as exc:
                    logger.error("Scheduler tick failed (%s)", type(exc).__name__)
                    self.ledger.clock(
                        heartbeat=now_utc().isoformat(),
                        next_run=None,
                        fault="Scheduler tick failed (" + type(exc).__name__ + ").",
                    )
                finally:
                    ready.set()
                self._wake.wait(1)
                self._wake.clear()
        finally:
            try:
                self.ledger.clock(heartbeat=None, next_run=None)
            finally:
                lock.release()
                ready.set()

    def _tick(self):
        state = self.ledger.clock()
        now = now_utc()
        self._check_maintenance(now)
        if self._offline or not state["enabled"]:
            fault = ("Offline inspection owns the scheduler. Restart it with serve to enable recording jobs."
                     if self._offline and state["enabled"] else None)
            self.ledger.clock(heartbeat=now.isoformat(), next_run=None, fault=fault)
            return
        clock, zone = self._validate_schedule(self._config.get_settings())
        day = now.astimezone(zone).date()
        due = deadline(day, clock, zone)
        elapsed = now >= due.astimezone(timezone.utc)
        latest_due = day if elapsed else day - timedelta(days=1)
        # A fresh clock begins with today's schedule. Existing watermarks also
        # account for days that elapsed while the service was unavailable.
        observed = latest_due.isoformat() if (elapsed or state["last_day"]) else None
        first = (date.fromisoformat(state["last_day"]) + timedelta(days=1)).isoformat() if state["last_day"] else None
        pending = self.ledger.pending_day(observed if observed and (state["last_day"] or "") < observed else None, first)
        fault = pending["fault"] if pending else None
        if pending and pending["retry_at"] <= now.timestamp():
            try:
                self._submit("scheduled", None, None, False, pending["through_day"])
            except Timeout:
                pass
            except Exception:
                self.ledger.defer_day(now.timestamp() + 60)
                raise
        elif now.timestamp() >= self._checked_retries:
            self._checked_retries = now.timestamp() + 60
            self._dispatch_retries(now)
        if due.astimezone(timezone.utc) <= now:
            due = deadline(day + timedelta(days=1), clock, zone)
        self.ledger.clock(heartbeat=now.isoformat(), next_run=due.isoformat(), fault=fault)

    def _dispatch_retries(self, instant):
        """Concrete workers can dispatch eligible archival retries between daily runs."""

    def _check_maintenance(self, now):
        if not self._maintenance:
            return
        if now.timestamp() < self._maintenance_retry and self._maintenance_day in (None, now.date()):
            return
        try:
            self._maintenance()
        except Exception as error:
            logger.error("Attendance maintenance failed (%s)", type(error).__name__)
            self._maintenance_day = now.date()
            self._maintenance_retry = now.timestamp() + 60
            self.ledger.attendance_maintenance(fault="Attendance expiration failed. Check state storage and service permissions.")
        else:
            self.ledger.attendance_maintenance(checked=now.isoformat())
            self._maintenance_day = now.date()
            self._maintenance_retry = now.timestamp() + 3600

    def run_now(self, target_date=None, account_ids=None, download_all=False):
        try:
            return self._submit("manual", target_date, account_ids, download_all)
        except Timeout:
            raise RuntimeError("An archival job is already running.") from None

    def _submit(self, kind, target_date, account_ids, history, scheduled_day=None):
        if self._offline:
            raise RuntimeError("Recording admission is disabled during offline inspection.")
        guard = self.ledger.acquire("run")
        job = None
        try:
            self.ledger.recover()
            if kind in ("scheduled", "retry") and (
                not self.ledger.clock()["enabled"] or self._quit.is_set()
            ):
                return None
            settings, accounts = self._config.worker_snapshot()
            enabled = [a for a in accounts if a.get("enabled")]
            if account_ids is not None:
                selected = set(account_ids)
                if not selected or selected - {a["id"] for a in enabled}:
                    raise ValueError("Choose one or more enabled accounts.")
                enabled = [a for a in enabled if a["id"] in selected]
            job = empty_result(kind, enabled)
            pending = self.ledger.pending_day() if scheduled_day else None
            if pending:
                job["scheduled_from"] = pending["first_day"]
                job["scheduled_through"] = scheduled_day
            with self._workers_lock:
                if self._closing:
                    raise RuntimeError("Worker is shutting down.")
                self.ledger.save(job)
                thread = threading.Thread(
                    target=self._run_owned,
                    args=(guard, job, enabled, settings, target_date, history, scheduled_day),
                    name="archive-job",
                    daemon=False,
                )
                self._workers.add(thread)
                try:
                    thread.start()
                except BaseException:
                    self._workers.remove(thread)
                    job.update(state="failed", end_time=now_utc().isoformat())
                    job["errors"].append(
                        {
                            "type": "WORKER_START",
                            "account": "System",
                            "error": "Worker did not start.",
                        }
                    )
                    self.ledger.save(job)
                    raise
            return job["job_id"]
        except BaseException:
            guard.release()
            raise
        finally:
            if job is None and guard.is_locked:
                guard.release()

    def _run_owned(self, guard, job, accounts, settings, target_date, history, scheduled_day=None):
        try:
            try:
                if scheduled_day:
                    self.ledger.save(job, scheduled_day)
                self._process(job, accounts, settings, target_date, history)
            except Exception as exc:
                job.update(state="failed", success=False)
                job["errors"].append(
                    {
                        "account": "System",
                        "type": "SYSTEM_ERROR",
                        "error": "Archival worker failed (" + type(exc).__name__ + ").",
                    }
                )
            job.update(end_time=now_utc().isoformat(), current_operation=None, current_account=None)
            try:
                self._write_log(job, settings.get("log_path"))
            except (ValueError, OSError):
                job["errors"].append(
                    {
                        "account": "System",
                        "type": "LOG_ERROR",
                        "error": "Unable to write run log. Check log directory permissions.",
                    }
                )
                if job["success"]:
                    job.update(state="partial", success=False)
            self.ledger.save(job)
        finally:
            guard.release()
            with self._workers_lock:
                self._workers.discard(threading.current_thread())

    @staticmethod
    def _write_log(job, folder):
        if not folder:
            return
        log_dir = log_directory(folder, create=True)
        path = log_dir / ("zoom_archival_" + now_utc().strftime("%Y%m%d") + ".log")
        handler = DailyLogHandler(
            path, maxBytes=10 * 1024 * 1024, backupCount=10, encoding="utf-8", delay=True
        )
        # logging.Handler.emit normally swallows disk-full errors via handleError.
        try:
            handler.check_rotation()
            lines = [
                f"{job['end_time']} job={job['job_id']} {job['state']} "
                f"downloaded={job['recordings_downloaded']} verified={job['recordings_skipped']}"
            ]
            for e in job["errors"]:
                lines.append(
                    f"ERROR job={job['job_id']} account={safe_label(e.get('account', 'System'))} "
                    f"{safe_label(e.get('type', 'UNKNOWN'))} {safe_label(e.get('error', ''))}"
                )
            for line in lines:
                record = logging.LogRecord(__name__, logging.INFO, "", 0, line, (), None)
                if handler.shouldRollover(record):
                    handler.doRollover()
                handler.stream.write(line + "\n")
            handler.flush()
        finally:
            handler.close()

    def _active_run(self):
        active = self.ledger.get_run("state='running'")
        if active:
            try:
                guard = self.ledger.acquire("run")
            except Timeout:
                pass
            else:
                try:
                    self.ledger.recover()
                    active = None
                finally:
                    guard.release()
        return active

    def get_status(self, job_id=None):
        active = self._active_run()
        clock = self.ledger.clock()
        beat = datetime.fromisoformat(clock["heartbeat"]) if clock["heartbeat"] else None
        healthy = bool(beat and (now_utc() - beat).total_seconds() < 15 and not clock["fault"])
        if healthy:
            try:
                owner = self.ledger.acquire("scheduler")
            except Timeout:
                pass
            else:
                owner.release()
                healthy = False
        enabled = bool(clock["enabled"] and healthy and not self._offline)
        if self._offline:
            scheduler_state = "Paused for offline inspection"
        elif not clock["enabled"]:
            scheduler_state = "Paused"
        elif enabled:
            scheduler_state = "Active"
        else:
            scheduler_state = "Unavailable"
        last = self.ledger.get_run("state!='running'")
        selected = self.ledger.get_run("job_id=?", (job_id,)) if job_id else active or last
        return {
            "is_running": bool(active),
            "attendance_maintenance": self.ledger.attendance_maintenance(),
            "scheduler_active": enabled,
            "scheduler_state": scheduler_state,
            "pending_schedule": self.ledger.pending_day(),
            "next_run_time": clock["next_run"] if enabled else None,
            "scheduler_error": clock["fault"]
            or ("Scheduler heartbeat expired." if beat and not healthy else None),
            "heartbeat": clock["heartbeat"],
            "last_run": last,
            "last_attempted_run": active or last,
            "last_successful_run": self.ledger.get_run("success=1"),
            "selected_run": selected,
            "job_id": (active or last or {}).get("job_id"),
            "accounts": (active or last or {}).get("accounts", []),
            "current_account": (active or {}).get("current_account"),
            "current_operation": (active or {}).get("current_operation"),
        }
