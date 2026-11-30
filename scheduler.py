"""Per-host UTC discovery and recoverable delivery of Zoom cloud recording audio."""

import copy
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from filelock import Timeout
from archive_store import ArchiveStore
from discovery_state import DiscoveryState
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


def counters():
    return dict.fromkeys(COUNTERS, 0)


def utc_day(stamp):
    if not isinstance(stamp, str):
        raise ValueError("Recording timestamp is missing.")
    instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Recording timestamp has no time zone.")
    return instant.astimezone(timezone.utc).date()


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
    def __init__(self, config_manager, stats_manager=None):
        self._stats = stats_manager
        db = (
            stats_manager.db_path
            if stats_manager
            else Path(config_manager.config_path).with_name("zoom_capture.db")
        )
        super().__init__(config_manager, db)
        self.discovery = DiscoveryState(self.ledger)
        self.archive = ArchiveStore(db)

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
            if a["host_mode"] == "selected":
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
        except Exception as exc:
            job.update(state="failed")
            job["errors"].append(
                {"account": "System", "type": "STORAGE_ERROR", "error": safe_reason(exc)}
            )
            return

        retention_error = None
        if self._stats:
            try:
                self._stats.purge_participants(settings.get("participant_retention_days", 30))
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

        def handle(index, account):
            report = copy.deepcopy(job["accounts"][index])
            task = AccountRun(
                self, account, report, job["job_id"], settings, lambda: update(index, report)
            )
            task.run(target_date, history, job["kind"] == "retry")
            update(index, report)

        try:
            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="zoom-account") as pool:
                futures = [pool.submit(handle, i, a) for i, a in enumerate(accounts)]
                for future in futures:
                    future.result()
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
        self.seen = set()
        self.listed_hosts = {}
        self.reported_missing = set()
        self.attendance = set()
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
        try:
            cooldown = self.store.cooldown(self.account_id)
            if cooldown > now_utc().timestamp():
                raise ZoomRateLimitError(max(1, int(cooldown - now_utc().timestamp()) + 1))
            self.operation("Authenticating")
            self.remote.authenticate()
            self.report["authenticated"] = True
            self.operation("Identifying intended recording hosts")
            for selector in self.remote.iter_hosts(
                self.account.get("host_mode"), self.account.get("host_ids", [])
            ):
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
            if not self.report["hosts"]:
                self.report["coverage_note"] = (
                    "No active recording hosts matched the configured coverage."
                )
            self.report["state"] = combined([h["state"] for h in self.report["hosts"]])
            self.collect_attendance()
            if self.report["state"] in DONE and target is None and not history and not retry_only:
                self.service._config.update_account_last_run(self.account_id)
        except ZoomRateLimitError as exc:
            self.store.defer(self.account_id, now_utc().timestamp() + exc.retry_after)
            self.problem("RATE_LIMIT", safe_reason(exc))
            error = "awaiting_retry"
        except Exception as exc:
            self.problem(
                "AUTH_FAILURE" if isinstance(exc, ZoomAuthError) else "DISCOVERY_ERROR",
                safe_reason(exc),
            )
            error = "failed" if isinstance(exc, ZoomAuthError) else "unknown"
        finally:
            self.remote.close()
        if error:
            completed = self.report["recordings_downloaded"] or self.report["recordings_skipped"]
            self.report["state"] = (
                "partial"
                if completed or any(h["state"] in DONE for h in self.report["hosts"])
                else error
            )
        self.report["operation"] = self.report["state"]

    def run_host(self, selector, target, history, retry_only):
        for canonical in self.store.known_hosts(self.account_id, selector):
            if not retry_only:
                self.service.archive.reconcile(self.root, self.account_id, canonical)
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
        continuing = True
        for first, last, kind in ranges:
            interval = {"from": str(first), "to": str(last), "complete": False}
            self.host["intervals"].append(interval)
            self.operation(f"Discovering {selector}, {first} through {last}")
            malformed = False
            try:
                for meeting in self.remote.iter_recordings(selector, first, last):
                    if not self.meeting(selector, meeting):
                        malformed = True
                interval["complete"] = not malformed
            except ZoomRateLimitError:
                raise
            except Exception as exc:
                self.problem("DISCOVERY_ERROR", safe_reason(exc))
            if interval["complete"] and (continuing or kind != "forward"):
                self.store.checkpoint(self.account_id, selector, kind, last)
            elif kind == "forward":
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
        host = self.host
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

    def meeting(self, selector, meeting, only=None, expected_host=None):
        if not isinstance(meeting, dict) or not isinstance(meeting.get("recording_files"), list):
            self.problem("MEETING_SCHEMA", "Meeting omitted its recording-file list.")
            self.increment("action_required")
            return False
        try:
            mid = identifier(meeting.get("uuid"))
            canonical = self.recording_host(selector, meeting, expected_host)
            meeting_day = utc_day(meeting.get("start_time"))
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
        valid = True
        metadata = []
        for item in meeting["recording_files"]:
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
                segment = utc_day(item.get("recording_start") or meeting.get("start_time"))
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
            if identity in self.seen or only is not None and fid not in only:
                continue
            self.seen.add(identity)
            self.store.discovered(identity, meeting_day, segment, self.job_id)
            self.increment("recordings_discovered")
            self.file(identity, segment, meeting.get("topic"), item)
            if self.settings.get("collect_participants") and self.service._stats:
                if meeting_day >= self.today - timedelta(
                    days=self.settings.get("participant_retention_days", 30)
                ):
                    self.attendance.add(mid)
        if self.service._stats and metadata:
            self.service._stats.record_meeting_data(
                {**meeting, "recording_files": metadata}, self.account_id
            )
        return valid

    def file(self, identity, segment, topic, item):
        _, host, mid, fid = identity
        if not item.get("download_url") or item.get("status") != "completed":
            self.store.outcome(
                identity,
                self.job_id,
                "waiting",
                "Awaiting a completed recording and locator.",
                now_utc().timestamp() + 900,
            )
            self.increment("awaiting_availability")
            return
        self.operation(f"Archiving a recording for {host}")
        original_url = item["download_url"]
        expected_size = item.get("file_size")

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
                for candidate in refreshed["recording_files"]:
                    if (
                        isinstance(candidate, dict)
                        and candidate.get("id") == fid
                        and candidate.get("status") == "completed"
                        and candidate.get("download_url")
                    ):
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
        else:
            self.store.outcome(identity, self.job_id, "verified", attempt=outcome == "downloaded")
            self.increment(
                "recordings_downloaded" if outcome == "downloaded" else "recordings_skipped"
            )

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
                try:
                    meeting = self.remote.meeting_recordings(mid)
                    self.meeting(selector, meeting, files, expected_host=canonical)
                except ZoomRateLimitError:
                    raise
                except Exception as exc:
                    action = getattr(exc, "status_code", None) in (401, 403, 404, 410)
                    self.problem("RETRY_DISCOVERY", safe_reason(exc), meeting=mid)
                for fid in files:
                    identity = (self.account_id, canonical, mid, fid)
                    if identity not in self.seen:
                        self.increment("action_required" if action else "retry_required")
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
