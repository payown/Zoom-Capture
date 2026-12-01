"""Per-host UTC discovery and recoverable delivery of Zoom cloud recording audio."""

import copy
import logging
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

from filelock import Timeout
from archive_store import ArchiveStore
from discovery_state import DiscoveryState
from dropbox_archive import DropboxArchive
from file_manager import FileValidationError
from stats_collector import StatsCollector
from worker_runtime import WorkerRuntime, now_utc
from zoom_api import ZoomClient, ZoomAPIError, ZoomAuthError, ZoomRateLimitError, identifier

COUNTERS = (
    "recordings_discovered",
    "recordings_downloaded",
    "recordings_skipped",
    "awaiting_availability",
    "retry_required",
    "action_required",
)
DONE = {"success", "no_recordings"}


class SourceSizeConflict(FileValidationError):
    """Provider responses disagree on the same file's authoritative byte count."""


def counters():
    return dict.fromkeys(COUNTERS, 0)


def utc_instant(stamp):
    if not isinstance(stamp, str):
        raise ValueError("Recording timestamp is missing.")
    instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Recording timestamp has no time zone.")
    return instant.astimezone(timezone.utc)


def safe_reason(exc):
    if isinstance(exc, (ZoomAPIError, ZoomAuthError, FileValidationError)):
        return str(exc)
    if isinstance(exc, OSError):
        return "Archive storage operation failed. Check storage availability, capacity and permissions."
    return f"Operation failed ({type(exc).__name__}). Check configuration and service logs."


def combined(states):
    if not states or all(s == "no_recordings" for s in states):
        return "no_recordings"
    if all(s in DONE for s in states):
        return "success"
    if len(set(states)) == 1:
        return states[0]
    if set(states) <= {"unknown", "failed"}:
        return "failed" if "failed" in states else "unknown"
    return "partial"


class SchedulerService(WorkerRuntime):
    def __init__(self, config_manager, stats_manager=None, offline=False):
        self._stats = stats_manager
        db = (
            stats_manager.db_path
            if stats_manager
            else Path(config_manager.config_path).with_name("zoom_capture.db")
        )
        maintenance = (lambda: stats_manager.apply_attendance_retention(config_manager)) if stats_manager else None
        super().__init__(config_manager, db, maintenance=maintenance, offline=offline)
        self.discovery = DiscoveryState(self.ledger)
        self.archive = ArchiveStore(db)
        self.dropbox = DropboxArchive(config_manager, self.ledger, self.archive, stopping=self._quit.is_set)
        self._dropbox_worker = None
        self._dropbox_next = 0

    def _tick(self):
        super()._tick()
        if self._offline or time.monotonic() < self._dropbox_next:
            return
        self._dropbox_next = time.monotonic() + 5
        options = getattr(self._config, "get_dropbox", None)
        if options is None or not self.ledger.clock()["enabled"] or not options()["enabled"]:
            return
        with self._workers_lock:
            if self._closing or (self._dropbox_worker and self._dropbox_worker.is_alive()):
                return
            thread = threading.Thread(target=self._dropbox_pass, name="dropbox-archive", daemon=False)
            self._dropbox_worker = thread
            self._workers.add(thread)
            try:
                thread.start()
            except BaseException:
                self._workers.discard(thread)
                raise

    def _dropbox_pass(self):
        try:
            self.dropbox.run_once()
        except Exception as exc:
            # Provider messages, paths, request bodies and credentials are private.
            logging.getLogger(__name__).error("Dropbox archive pass failed (%s)", type(exc).__name__)
        finally:
            with self._workers_lock:
                self._workers.discard(threading.current_thread())

    def get_status(self, job_id=None, coverage_offset=0):
        result = super().get_status(job_id)
        result["coverage_gaps"], result["coverage_gap_count"] = self.discovery.coverage(offset=coverage_offset)
        return result

    def _dispatch_retries(self, instant):
        pending = self.discovery.retry_accounts(instant.timestamp())
        if not pending:
            return
        _, accounts = self._config.worker_snapshot()
        selected = set()
        for a in accounts:
            if not a.get("enabled") or a.get("host_mode") not in ("selected", "all_active"):
                continue
            eligible_hosts = {h for acct, h in pending if acct == a["id"]}
            if a["host_mode"] == "selected" and "" not in eligible_hosts:
                intended = set()
                for host in a["host_ids"]:
                    intended.update(self.discovery.known_hosts(a["id"], host))
                eligible_hosts &= intended
            if eligible_hosts:
                selected.add(a["id"])
        if selected:
            try:
                job = self._submit("retry", None, selected, False)
            except (Timeout, ValueError):
                return
            if job:
                self.discovery.dispatched(selected, instant.timestamp())

    def _process(self, job, accounts, settings, target_date, history):
        root = settings.get("base_archive_path")
        if not root or not Path(root).is_absolute():
            job.update(state="failed")
            job["errors"].append(
                {
                    "account": "System",
                    "type": "PATH_ERROR",
                    "error": "Configure an absolute archive directory.",
                }
            )
            return
        try:
            if job["kind"] != "retry":
                self.archive.scan(root)
                self.archive.recover_known(root)
        except Exception as exc:
            job.update(state="failed")
            job["errors"].append(
                {"account": "System", "type": "STORAGE_ERROR", "error": safe_reason(exc)}
            )
            return

        retention_error = None
        if self._stats:
            try:
                self._stats.apply_attendance_retention(self._config)
            except Exception:
                retention_error = {
                    "account": "System",
                    "type": "RETENTION_ERROR",
                    "error": "Unable to apply attendance retention. Check database permissions.",
                }
                settings = {**settings, "collect_participants": False}
        lock = threading.Lock()
        job["scope"] = (
            "pending_retries"
            if job["kind"] == "retry"
            else "single_utc_day"
            if target_date
            else ("historical" if history else "reconciliation")
        )
        job["target_date"] = str(target_date) if target_date else None

        def update(index, report):
            with lock:
                job["accounts"][index] = copy.deepcopy(report)
                for key in COUNTERS:
                    job[key] = sum(a.get(key, 0) for a in job["accounts"])
                job["accounts_processed"] = sum(
                    a["state"] not in ("queued", "running") for a in job["accounts"]
                )
                job["errors"] = [e for a in job["accounts"] for e in a.get("errors", [])]
                job["current_account"] = ", ".join(
                    a["account"] for a in job["accounts"] if a["state"] == "running"
                )
                job["current_operation"] = " · ".join(
                    a.get("operation", "") for a in job["accounts"] if a["state"] == "running"
                )
                self.ledger.save(job)

        def prepare(index, account):
            report = copy.deepcopy(job["accounts"][index])
            task = AccountRun(
                self, account, report, job["job_id"], settings, lambda: update(index, report)
            )
            return task

        try:
            with ExitStack() as sessions, ThreadPoolExecutor(max_workers=4, thread_name_prefix="zoom-account") as pool:
                tasks = []
                for index, account in enumerate(accounts):
                    task = prepare(index, account)
                    sessions.callback(task.remote.close)
                    tasks.append(task)
                futures = [pool.submit(task.run, target_date, history, job["kind"] == "retry") for task in tasks]
                for f in futures:
                    f.result()
                # All selected accounts finish their media phase before optional attendance
                # can occupy any worker slot.
                optional = [pool.submit(task.finish) for task in tasks]
                for f in optional:
                    f.result()
        finally:
            if self._stats:
                self._stats.sync_archive_status(root)
        job["state"] = (
            combined([a["state"] for a in job["accounts"]]) if accounts else "no_accounts"
        )
        job["success"] = job["state"] in DONE
        if retention_error:
            job["errors"].append(retention_error)
            job.update(success=False, state="partial")
        if not accounts:
            job["errors"].append(
                {
                    "account": "System",
                    "type": "NO_ACCOUNTS",
                    "error": "No enabled accounts were selected.",
                }
            )


class AccountRun:
    """One immutable account configuration, one client and a private mutable progress report."""

    def __init__(self, service, account, report, job_id, settings, notify):
        self.service, self.account, self.report = service, account, report
        self.job_id, self.settings, self.notify = job_id, settings, notify
        self.account_id = account["id"]
        self.root = settings["base_archive_path"]
        self.today = now_utc().date()
        self.seen = {}
        self.conflicts = set()
        self.listed_hosts = {}
        self.reported_missing = set()
        self.attendance = set()
        self.locators = OrderedDict()
        self.mark_success = False
        self.remote = ZoomClient(
            account["account_id"], account["client_id"], account["client_secret"], report["account"]
        )
        self.store = service.discovery
        self.host = None
        report.update(
            counters(), state="running", errors=[], operation="Authenticating", authenticated=False
        )

    def operation(self, message):
        self.report["operation"] = message
        self.notify()

    def problem(self, code, message, **identity):
        error = {"type": code, "account": self.report["account"], "error": message, **identity}
        if self.host:
            error["host"] = self.host["host"]
            self.host["errors"].append(message)
        self.report["errors"].append(error)

    def increment(self, key):
        self.report[key] += 1
        if self.host:
            self.host[key] += 1

    def run(self, target, history, retry_only):
        error = None
        roster_complete = False
        blocked_until = None
        first = target or self.today - timedelta(days=self.settings.get(
            "history_days" if history else "reconciliation_days", 365 if history else 7) - 1)
        last = target or self.today
        self.store.account_name(self.account_id, self.report["account"])
        try:
            if not retry_only:
                first = self.store.begin_roster(self.account_id, first, last, target is None and not history)
            cooldown = self.store.cooldown(self.account_id)
            if cooldown > now_utc().timestamp():
                blocked_until = cooldown
                raise ZoomRateLimitError(max(1, int(cooldown - now_utc().timestamp()) + 1))
            self.operation("Authenticating")
            self.remote.authenticate()
            self.report["authenticated"] = True
            self.operation("Identifying intended recording hosts")
            selectors = []
            roster_error = None
            roster_ranges = self.store.gap_ranges(self.account_id, "")
            try:
                for selector in self.remote.iter_hosts(self.account.get("host_mode"), self.account.get("host_ids", [])):
                    self.store.note_selector(self.account_id, selector, roster_ranges)
                    selectors.append(selector)
                roster_complete = True
                self.store.roster_complete(self.account_id)
                self.refresh_roster(selectors)
            except ZoomRateLimitError:
                raise
            except (ZoomAPIError, ZoomAuthError) as exc:
                roster_error = exc
            for selector in selectors:
                self.host = {
                    "host": selector,
                    "state": "running",
                    "intervals": [],
                    "errors": [],
                    **counters(),
                }
                self.report["hosts"].append(self.host)
                try:
                    self.run_host(selector, target, history, retry_only)
                except ZoomRateLimitError:
                    self.host["state"] = "awaiting_retry"
                    raise
                except Exception as exc:
                    self.problem("HOST_ERROR", safe_reason(exc))
                    self.host["state"] = (
                        "partial" if self.host["recordings_discovered"] else "unknown"
                    )
                self.host = None
            if roster_error:
                raise roster_error
            self.refresh_roster(selectors)
            if not self.report["hosts"]:
                self.report["coverage_note"] = (
                    "No active recording hosts matched the configured coverage."
                )
            self.report["state"] = combined([h["state"] for h in self.report["hosts"]])
            gaps, total = self.store.coverage(self.account_id, day=str(target) if target else None)
            for g in gaps:
                self.problem("COVERAGE_GAP", g["reason"], host=g["host"], file=g["file"], meeting=g["meeting"],
                             first_day=g["first_day"], last_day=g["last_day"])
            if total:
                self.report["coverage_gap_count"] = total
                if self.report["state"] in DONE:
                    self.report["state"] = "partial"
            self.mark_success = target is None and not history and not retry_only
        except ZoomRateLimitError as exc:
            until = blocked_until or now_utc().timestamp() + exc.retry_after
            if blocked_until is None:
                self.store.defer(self.account_id, until)
            self.problem("RATE_LIMIT", safe_reason(exc))
            error = "awaiting_retry"
            if not roster_complete:
                self.store.gap(self.account_id, "", first, last, "retry", safe_reason(exc),
                               until)
        except Exception as exc:
            if not roster_complete:
                status = "unavailable" if isinstance(exc, ZoomAuthError) or getattr(exc, "status_code", 0) in (401,403,404,410) else "retry"
                self.store.gap(self.account_id, "", first, last, status, safe_reason(exc),
                               now_utc().timestamp() + 900)
            self.problem(
                "AUTH_FAILURE" if isinstance(exc, ZoomAuthError) else "DISCOVERY_ERROR",
                safe_reason(exc),
            )
            error = "failed" if isinstance(exc, ZoomAuthError) else "unknown"
        if error:
            completed = self.report["recordings_downloaded"] or self.report["recordings_skipped"]
            self.report["state"] = (
                "partial"
                if completed or any(h["state"] in DONE for h in self.report["hosts"])
                else error
            )
        self.report["operation"] = self.report["state"]
        self.notify()

    def refresh_roster(self, selectors):
        active = set(selectors)
        for selector in selectors:
            if "@" in selector:
                active.update(self.store.known_hosts(self.account_id, selector))
        self.store.roster(self.account_id, active)

    def finish(self):
        try:
            self.collect_attendance()
            if self.mark_success and self.report["state"] in DONE:
                self.service._config.update_account_last_run(self.account_id)
        except ZoomRateLimitError as exc:
            self.store.defer(self.account_id, now_utc().timestamp() + exc.retry_after)
            self.problem("ATTENDANCE_INCOMPLETE", safe_reason(exc))
            self.report["state"] = "partial"
        finally:
            self.report["operation"] = self.report["state"]
            self.notify()

    def run_host(self, selector, target, history, retry_only):
        for canonical in self.store.known_hosts(self.account_id, selector):
            if not retry_only:
                self.store.outstanding(self.account_id, canonical, self.root_name(), None)
        ranges = (
            []
            if retry_only
            else self.store.plan(
                self.account_id,
                selector,
                self.today,
                self.settings.get("reconciliation_days", 7),
                self.settings.get("history_days", 365),
                target,
                history,
            )
        )
        planned = {(a, b) for a, b, _ in ranges}
        for a, b in self.store.gap_ranges(self.account_id, selector, now_utc().timestamp() if retry_only else None):
            if (a, b) not in planned and (target is None or a == b == target):
                ranges.append((a, b, "gap"))
        continuing = True
        for first, last, kind in ranges:
            interval = {"from": str(first), "to": str(last), "complete": False}
            self.host["intervals"].append(interval)
            self.operation(f"Discovering {selector}, {first} through {last}")
            malformed = False
            failure = None
            prior_failures = {}
            denied = []
            self.store.gap(self.account_id, selector, first, last, "checking", "Inventory was interrupted before completion.", 0)
            try:
                # Drain a prior interrupted page before it can be replaced by a changed listing.
                for row_id, meeting in self.store.drain(self.account_id, selector, first, last):
                    if self.process_listed(selector, meeting):
                        self.store.finish_listed(row_id)
                    else:
                        prior_failures[row_id] = self.detail_denial
                for meeting in self.remote.iter_recordings(selector, first, last):
                    if not self.queue_meeting(selector, first, last, meeting):
                        malformed = True
            except Exception as exc:
                failure = exc
                self.problem("DISCOVERY_ERROR", safe_reason(exc))
            try:
                if not isinstance(failure, ZoomRateLimitError):
                    for row_id, meeting in self.store.drain(self.account_id, selector, first, last):
                        if row_id in prior_failures:
                            denial = prior_failures[row_id]
                        elif self.process_listed(selector, meeting):
                            self.store.finish_listed(row_id)
                            continue
                        else:
                            denial = self.detail_denial
                        if denial:
                            denied.append(denial)
                        else:
                            malformed = True
            except ZoomRateLimitError as exc:
                failure = exc
            interval["complete"] = failure is None and not malformed and not denied
            if interval["complete"]:
                if continuing or kind != "forward":
                    self.store.checkpoint(self.account_id, selector, kind, last)
                self.store.clear_interval(self.account_id, selector, first, last)
                canonical = self.listed_hosts.get(selector)
                if canonical and canonical != selector:
                    self.store.clear_interval(self.account_id, canonical, first, last)
            else:
                reason = safe_reason(failure) if failure else "Recording inventory is incomplete. Recheck provider metadata."
                status = "unavailable" if getattr(failure, "status_code", None) in (401,403,404,410) else "retry"
                if denied and not failure:
                    reason = denied[0]
                    if not malformed:
                        status = "unavailable"
                self.store.gap(self.account_id, selector, first, last, status, reason,
                               now_utc().timestamp() + getattr(failure, "retry_after", 900))
            if isinstance(failure, ZoomRateLimitError):
                raise failure
            if not interval["complete"] and kind == "forward":
                continuing = False
        # A date-specific manual run limits retries to the date selected.
        if target is None:
            self.retry_due(selector)
        for canonical in self.store.known_hosts(self.account_id, selector):
            for mid, fid, status in self.store.outstanding(
                self.account_id, canonical, self.root_name(), str(target) if target else None
            ):
                identity = (self.account_id, canonical, mid, fid)
                if identity not in self.seen and identity not in self.reported_missing:
                    counter = {"waiting": "awaiting_availability", "action": "action_required"}.get(
                        status, "retry_required"
                    )
                    self.increment(counter)
                    if status == "action":
                        self.problem(
                            "ACTION_REQUIRED",
                            "Check Zoom permissions or retention, then retry.",
                            meeting=mid,
                            file=fid,
                        )
                    self.reported_missing.add(identity)
        self.finish_host(self.host)

    @staticmethod
    def finish_host(host):
        has_output = host["recordings_downloaded"] or host["recordings_skipped"]
        incomplete = any(not i["complete"] for i in host["intervals"])
        trouble = (
            host["action_required"]
            or host["retry_required"]
            or host["awaiting_availability"]
            or host["errors"]
        )
        if incomplete:
            host["state"] = (
                "partial"
                if has_output or any(i["complete"] for i in host["intervals"])
                else "unknown"
            )
        elif trouble:
            host["state"] = (
                "partial"
                if has_output
                else ("failed" if host["action_required"] else "awaiting_retry")
            )
        else:
            host["state"] = "success" if has_output else "no_recordings"

    def recording_host(self, selector, meeting, expected=None):
        tenant = meeting.get("account_id")
        if tenant is not None and tenant != self.account["account_id"]:
            raise ZoomAPIError("Recording account differs from the configured Zoom account.")
        email_selector = "@" in selector
        canonical = identifier(meeting.get("host_id") or (None if email_selector else selector))
        if expected is not None and canonical != expected:
            raise ZoomAPIError("Recording host differs from the retained file identity.")
        if not email_selector:
            if canonical != selector:
                raise ZoomAPIError("Zoom returned a recording outside the selected host.")
            return canonical
        email = meeting.get("host_email")
        observed = self.listed_hosts.get(selector)
        if email and (not isinstance(email, str) or email.casefold() != selector.casefold()):
            raise ZoomAPIError(
                "Recording host email changed. Confirm the intended host by Zoom user ID."
            )
        if expected is not None and not email and observed != canonical:
            raise ZoomAPIError(
                "Cannot confirm the retained host email. Configure its immutable Zoom user ID."
            )
        if observed and observed != canonical:
            raise ZoomAPIError(
                "Zoom returned inconsistent host IDs for one email. Check host selection."
            )
        return canonical

    @staticmethod
    def file_inventory(meeting):
        primary = meeting.get("recording_files")
        tracks = meeting.get("participant_audio_files", [])
        collections = (primary, tracks)
        files = [item for group in collections if isinstance(group, list) for item in group]
        return files, all(isinstance(group, list) for group in collections)

    def queue_meeting(self, selector, first, last, meeting):
        """Stage scoped page metadata before asking Zoom for the continuation.

        Signed locators are bounded in memory. The private database retains only
        enough metadata to identify work and request a fresh locator after restart.
        """
        try:
            if not isinstance(meeting, dict):
                raise ZoomAPIError("Zoom returned an invalid meeting.")
            mid = identifier(meeting.get("uuid"))
            self.recording_host(selector, meeting)
            utc_instant(meeting.get("start_time"))
            files, complete = self.file_inventory(meeting)
        except (ZoomAPIError, ValueError) as exc:
            self.problem("MEETING_SCHEMA", safe_reason(exc))
            self.increment("action_required")
            return False
        data = {key: meeting[key] for key in ("uuid","account_id","host_id","host_email","start_time","duration",
                                              "topic","type","total_size","recording_count") if key in meeting}
        data["recording_files"] = []
        if not complete:
            data["incomplete_file_list"] = True
        for item in files:
            if not isinstance(item, dict):
                data["recording_files"].append(None)
                continue
            metadata = {k: item[k] for k in ("id","file_type","status","file_size","recording_start","recording_end")
                        if k in item}
            if isinstance(item.get("id"), str) and isinstance(item.get("download_url"), str) and item["download_url"]:
                key = (selector, mid, item["id"])
                self.locators[key] = item["download_url"]
                self.locators.move_to_end(key)
                if len(self.locators) > 600:
                    self.locators.popitem(last=False)
                metadata["had_locator"] = True
            data["recording_files"].append(metadata)
        self.store.listed(self.account_id, selector, first, last, mid, data)
        return True

    def process_listed(self, selector, meeting):
        self.detail_denial = None
        files = meeting["recording_files"]
        count = meeting.get("recording_count")
        indexed, duplicates = self.index_files(files)
        need_detail = meeting.get("incomplete_file_list") or duplicates or type(count) is not int or count != len(files)
        for item in files:
            if not isinstance(item, dict):
                continue
            if item.pop("had_locator", False):
                item["download_url"] = self.locators.pop((selector, meeting["uuid"], item["id"]), None)
            if str(item.get("file_type", "")).upper() == "M4A" and item.get("status") == "completed":
                need_detail |= not item.get("download_url") or not item.get("file_size")
        complete = not duplicates
        if need_detail:
            try:
                detail = self.remote.meeting_recordings(meeting["uuid"])
                if not isinstance(detail, dict) or detail.get("uuid") != meeting["uuid"]:
                    raise ZoomAPIError("Zoom omitted the requested recording occurrence.")
                self.recording_host(selector, detail, self.recording_host(selector, meeting))
                expanded, detail_complete = self.file_inventory(detail)
                complete = detail_complete
                expected = detail.get("recording_count", count)
                if ((expected is not None and (type(expected) is not int or expected != len(expanded)))
                        or type(count) is int and count > len(expanded)):
                    complete = False
                # A detail read can change as Zoom processes another segment. Retain
                # every stable listing identity even if its detail temporarily vanished.
                refreshed, detail_duplicates = self.index_files(expanded)
                complete = complete and not detail_duplicates
                for fid, original in indexed.items():
                    updated = refreshed.get(fid)
                    if updated is None:
                        expanded.append(original)
                        complete = False
                    elif original.get("_size_conflict") or self.sizes_disagree(original, updated):
                        updated["_size_conflict"] = True
                        complete = False
                meeting["recording_files"] = expanded
                if not complete:
                    self.problem("INVENTORY_CHANGED", "Recording detail changed during discovery. Retrying the interval.",
                                 meeting=meeting["uuid"])
            except ZoomRateLimitError:
                raise
            except Exception as exc:
                self.problem("RECORDING_DETAIL", safe_reason(exc), meeting=meeting["uuid"])
                if getattr(exc, "status_code", None) in (401, 403, 404, 410):
                    self.detail_denial = (f"Recording detail for {meeting['uuid']} is unavailable. "
                                          "Check whether source access or retention has expired.")
                complete = False
        return self.meeting(selector, meeting) and complete

    @staticmethod
    def sizes_disagree(first, second):
        a, b = first.get("file_size"), second.get("file_size")
        return type(a) is int and type(b) is int and a > 0 and b > 0 and a != b

    def index_files(self, files):
        indexed = {}
        duplicate = False
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            if item["id"] in indexed:
                duplicate = True
                previous = indexed[item["id"]]
                if self.sizes_disagree(previous, item):
                    previous["_size_conflict"] = item["_size_conflict"] = True
            else:
                indexed[item["id"]] = item
        return indexed, duplicate

    def meeting(self, selector, meeting, only=None, expected_host=None):
        if not isinstance(meeting, dict):
            self.problem("MEETING_SCHEMA", "Zoom returned an invalid meeting.")
            self.increment("action_required")
            return False
        try:
            mid = identifier(meeting.get("uuid"))
            canonical = self.recording_host(selector, meeting, expected_host)
            meeting_start = utc_instant(meeting.get("start_time"))
            meeting_day = meeting_start.date()
        except (ValueError, ZoomAPIError) as exc:
            self.problem(
                "MEETING_SCHEMA",
                str(exc)
                if isinstance(exc, ZoomAPIError)
                else "Meeting omitted a valid UTC timestamp.",
            )
            self.increment("action_required")
            return False
        if expected_host is None:
            self.listed_hosts[selector] = canonical
            self.store.remember_host(self.account_id, selector, canonical)
        files, valid = self.file_inventory(meeting)
        if not valid:
            self.problem("MEETING_SCHEMA", "Meeting omitted a valid recording-file list.", meeting=mid)
        metadata = []
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("file_type"), str):
                self.problem("FILE_SCHEMA", "A file omitted its recording type.", meeting=mid)
                self.increment("action_required")
                valid = False
                continue
            if item.get("file_type", "").upper() != "M4A":
                if isinstance(item.get("id"), str):
                    metadata.append(item)
                continue
            try:
                fid = identifier(item.get("id"))
                segment_start = utc_instant(item["recording_start"]) if item.get("recording_start") else None
                segment = (segment_start or meeting_start).date()
                size = item.get("file_size")
                if size is not None and (type(size) is not int or size < 0):
                    raise ValueError()
            except (ZoomAPIError, ValueError):
                self.problem(
                    "FILE_SCHEMA",
                    "A recording lacks a stable ID, valid start time or size.",
                    meeting=mid,
                )
                self.increment("action_required")
                valid = False
                continue
            metadata.append(item)
            identity = (self.account_id, canonical, mid, fid)
            if only is not None and fid not in only:
                continue
            ready = item.get("status") == "completed" and bool(item.get("download_url"))
            if identity in self.seen:
                if identity in self.conflicts:
                    continue
                previous_size, previous_ready, counter, previous_host = self.seen[identity]
                conflict = item.get("_size_conflict") or size and previous_size and size != previous_size
                improved = (counter in ("awaiting_availability", "retry_required") and ready
                            and (not previous_ready or size and not previous_size))
                if not conflict and not improved:
                    continue
                self.report[counter] -= 1
                previous_host[counter] -= 1
                if previous_host is not self.host:
                    self.finish_host(previous_host)
                if conflict:
                    self.conflicting_size(identity)
                    valid = False
                    continue
            else:
                self.increment("recordings_discovered")
            self.store.discovered(identity, meeting_day, segment, self.job_id,
                                  meeting_start.isoformat(), segment_start.isoformat() if segment_start else None)
            counter = self.file(identity, segment, meeting.get("topic"), item)
            self.seen[identity] = (size, ready, counter, self.host)
            if self.settings.get("collect_participants") and self.service._stats:
                if meeting_day >= self.today - timedelta(
                    days=self.settings.get("participant_retention_days", 30)
                ):
                    self.attendance.add(mid)
        if self.service._stats and metadata:
            self.service._stats.record_meeting_data(
                {**meeting, "start_time":meeting_start.isoformat(), "recording_files": metadata}, self.account_id
            )
        return valid

    def file(self, identity, segment, topic, item):
        _, host, mid, fid = identity
        if item.get("_size_conflict"):
            self.conflicting_size(identity)
            return "retry_required"
        if not item.get("download_url") or item.get("status") != "completed":
            self.store.outcome(
                identity,
                self.job_id,
                "waiting",
                "Awaiting a completed recording and locator.",
                now_utc().timestamp() + 900,
            )
            self.increment("awaiting_availability")
            return "awaiting_availability"
        self.operation(f"Archiving a recording for {host}")
        original_url = item["download_url"]
        expected_size = item.get("file_size") or None

        def download(stage):
            try:
                return self.remote.download_recording(original_url, str(stage), expected_size)
            except ZoomRateLimitError:
                raise
            except ZoomAPIError as exc:
                if getattr(exc, "status_code", None) not in (401, 403, 404, 410):
                    raise
                refreshed = self.remote.meeting_recordings(mid)
                self.recording_host(self.host["host"], refreshed, host)
                refreshed_files, _ = self.file_inventory(refreshed)
                self.index_files(refreshed_files)
                for candidate in refreshed_files:
                    if (
                        isinstance(candidate, dict)
                        and candidate.get("id") == fid
                        and str(candidate.get("file_type","")).upper() == "M4A"
                        and candidate.get("status") == "completed"
                        and candidate.get("download_url")
                    ):
                        if candidate.get("_size_conflict") or (expected_size and candidate.get("file_size")
                                                              and expected_size != candidate["file_size"]):
                            raise SourceSizeConflict("The expected source size changed during locator refresh.")
                        return self.remote.download_recording(
                            candidate["download_url"], str(stage), expected_size
                        )
                raise ZoomAPIError("Zoom has no current locator for this file.") from None

        try:
            outcome, path = self.service.archive.capture(
                self.account_id,
                host,
                mid,
                fid,
                self.root,
                self.report["account"],
                segment,
                str(topic or "Untitled Meeting"),
                expected_size,
                download,
            )
        except ZoomRateLimitError as exc:
            self.store.outcome(
                identity,
                self.job_id,
                "retry",
                safe_reason(exc),
                now_utc().timestamp() + exc.retry_after,
                True,
            )
            self.increment("retry_required")
            raise
        except SourceSizeConflict:
            self.conflicting_size(identity)
            return "retry_required"
        except Exception as exc:
            message = safe_reason(exc)
            action = getattr(exc, "status_code", None) in (401, 403, 404, 410)
            self.store.outcome(
                identity,
                self.job_id,
                "action" if action else "retry",
                message,
                now_utc().timestamp() + (86400 if action else 60),
                True,
            )
            self.increment("action_required" if action else "retry_required")
            self.problem(
                "VALIDATION_FAILURE"
                if isinstance(exc, FileValidationError)
                else "TRANSFER_FAILURE",
                message,
                meeting=mid,
                file=fid,
            )
            return "action_required" if action else "retry_required"
        else:
            self.store.outcome(identity, self.job_id, "verified", attempt=outcome == "downloaded")
            counter = "recordings_downloaded" if outcome == "downloaded" else "recordings_skipped"
            self.increment(counter)
            return counter

    def conflicting_size(self, identity):
        self.conflicts.add(identity)
        self.service.archive.invalidate_evidence(*identity)
        reason = "Zoom returned conflicting byte counts for this file. Retained bytes need independent validation."
        self.store.outcome(identity, self.job_id, "integrity_review", reason, now_utc().timestamp() + 900, True)
        self.increment("retry_required")
        self.problem("SOURCE_METADATA_CONFLICT", reason, meeting=identity[2], file=identity[3])

    def root_name(self):
        return os.path.normcase(str(Path(self.root).absolute()))

    def retry_due(self, selector):
        for canonical in self.store.known_hosts(self.account_id, selector):
            due = self.store.due(
                self.account_id, canonical, self.root_name(), now_utc().timestamp()
            )
            by_meeting = {}
            for mid, fid in due:
                identity = (self.account_id, canonical, mid, fid)
                if identity not in self.seen:
                    by_meeting.setdefault(mid, set()).add(fid)
            for mid, files in by_meeting.items():
                action = False
                detail_complete = False
                try:
                    meeting = self.remote.meeting_recordings(mid)
                    count = meeting.get("recording_count")
                    detail_files, _ = self.file_inventory(meeting)
                    _, duplicates = self.index_files(detail_files)
                    detail_complete = self.meeting(selector, meeting, files, expected_host=canonical)
                    if duplicates or count is not None and (type(count) is not int or count != len(detail_files)):
                        detail_complete = False
                        self.problem("RETRY_DISCOVERY", "Recording detail has an inconsistent file count.", meeting=mid)
                except ZoomRateLimitError:
                    raise
                except Exception as exc:
                    action = getattr(exc, "status_code", None) in (401, 403, 404, 410)
                    self.problem("RETRY_DISCOVERY", safe_reason(exc), meeting=mid)
                for fid in files:
                    identity = (self.account_id, canonical, mid, fid)
                    if identity not in self.seen:
                        requires_action = action
                        if detail_complete:
                            requires_action = self.store.missing(identity, self.job_id, now_utc().timestamp())
                        self.increment("action_required" if requires_action else "retry_required")
                        if action:
                            self.store.outcome(
                                identity,
                                self.job_id,
                                "action",
                                "Check Zoom permissions or retention.",
                                now_utc().timestamp() + 86400,
                            )
                        self.reported_missing.add(identity)
                        self.problem(
                            "UNAVAILABLE",
                            "Previously discovered recording could not be verified.",
                            meeting=mid,
                            file=fid,
                        )

    def collect_attendance(self):
        stats = self.service._stats
        if not self.attendance:
            return
        collector = StatsCollector(self.remote, stats, account_id=self.account_id)
        for mid in sorted(self.attendance):
            if stats.participants_collected(self.account_id, mid):
                continue
            try:
                self.operation("Collecting optional attendance after archiving")
                collector.collect_meeting_participants(mid)
            except ZoomRateLimitError:
                raise
            except Exception as exc:
                self.problem("ATTENDANCE_INCOMPLETE", safe_reason(exc), meeting=mid)
                self.report["state"] = "partial"
