"""Zoom discovery contracts and end-to-end synthetic jobs."""

import tempfile
import subprocess
import threading
import unittest
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from scheduler import SchedulerService
from stats_manager import StatsManager
from zoom_api import ZoomClient, ZoomAPIError
from test_worker_runtime import Settings


class ApiDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.client = ZoomClient("account", "client", "fixture")
        self.addCleanup(self.client.close)
        self.request = self.enterContext(patch.object(self.client, "_request_with_retry"))

    def responses(self, *pages):
        self.request.side_effect = [
            p if isinstance(p, Exception) else MagicMock(**{"json.return_value": p}) for p in pages
        ]

    def test_explicit_and_paginated_active_hosts(self):
        self.assertEqual(
            list(self.client.iter_hosts("selected", ["host-a", "host-b"])), ["host-a", "host-b"]
        )
        self.request.assert_not_called()
        self.responses(
            {"users": [{"id": "host-a"}], "next_page_token": "p2"}, {"users": [{"id": "host-b"}]}
        )
        self.assertEqual(list(self.client.iter_hosts("all_active", [])), ["host-a", "host-b"])
        self.assertEqual(self.request.call_args.kwargs["params"]["status"], "active")
        self.assertEqual(self.request.call_args.kwargs["params"]["next_page_token"], "p2")

    def test_page_failure_preserves_prior_items_and_exposes_incompleteness(self):
        self.responses(
            {"meetings": [{"uuid": "m"}], "next_page_token": "two"}, {"total_records": 10}
        )
        items = self.client.iter_recordings("host A", date(2025, 1, 1), date(2025, 1, 1))
        self.assertEqual(next(items)["uuid"], "m")
        with self.assertRaises(ZoomAPIError):
            next(items)
        self.assertTrue(self.request.call_args.args[1].endswith("/users/host%20A/recordings"))

    def test_participant_encoding_and_atomic_failure(self):
        self.responses(
            {"participants": [{"name": "Sample"}], "next_page_token": "2"},
            ZoomAPIError("Synthetic"),
        )
        with self.assertRaises(ZoomAPIError):
            self.client.get_meeting_participants("uuid/demo=")
        self.assertIn("uuid%252Fdemo%253D", self.request.call_args.args[1])

    def test_repeated_cursor_and_inconsistent_total(self):
        for pages in (
            ({"meetings": [], "next_page_token": "x"}, {"meetings": [], "next_page_token": "x"}),
            ({"meetings": [], "total_records": 1},),
        ):
            self.responses(*pages)
            with self.assertRaises(ZoomAPIError):
                list(self.client.iter_recordings("h", date(2025, 1, 1), date(2025, 1, 1)))


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        fixture = Path(cls.tmp.name) / "tone.m4a"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=duration=0.2",
                "-c:a",
                "aac",
                str(fixture),
            ],
            check=True,
        )
        cls.media = fixture.read_bytes()

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.cfg = Settings(self.root)
        self.cfg.data.update(reconciliation_days=3, history_days=100)
        self.cfg.data["base_archive_path"] = str(self.root / "archive")
        (self.root / "archive").mkdir()
        self.account = {
            "id": "A",
            "account_id": "tenant",
            "client_id": "fixture",
            "client_secret": "fixture",
            "custom_name": "Example",
            "enabled": True,
            "host_mode": "selected",
            "host_ids": ["alpha", "beta"],
        }
        self.cfg.get_accounts = lambda: [self.account]
        self.cfg.update_account_last_run = MagicMock()
        self.stats = StatsManager(self.root / "test.db")
        self.stats.init_db()
        self.addCleanup(self.stats.close)
        self.service = SchedulerService(self.cfg, self.stats)
        self.client = MagicMock()
        self.enterContext(patch("scheduler.ZoomClient", return_value=self.client))
        self.client.iter_hosts.side_effect = lambda mode, hosts: iter(hosts)
        self.client.download_recording.side_effect = lambda url, path, *args: Path(
            path
        ).write_bytes(self.media)
        self.client.iter_recordings.side_effect = lambda h, a, b: iter([])
        self.now = datetime(2025, 5, 15, 12, tzinfo=timezone.utc)
        self.clock = self.enterContext(patch("scheduler.now_utc", side_effect=lambda: self.now))
        self.addCleanup(self.service.shutdown)

    def record(self, ident, day="2025-05-14", status="completed"):
        return {
            "uuid": "meeting-" + ident,
            "start_time": day + "T23:00:00Z",
            "topic": "Test",
            "recording_count": 1,
            "recording_files": [
                {
                    "id": ident,
                    "file_type": "M4A",
                    "status": status,
                    "recording_start": "2025-05-15T00:15:00Z",
                    "file_size": len(self.media),
                    "download_url": "https://zoom.us/dummy",
                }
            ],
        }

    def runjob(self, **options):
        job_id = self.service.run_now(**options)
        self.service.wait_for_jobs()
        return self.service.get_status(job_id)["selected_run"]

    def test_two_hosts_siblings_partial_second_page_and_repeat(self):
        def listing(host, first, last):
            if host == "alpha":
                yield self.record("one")
                raise ZoomAPIError("Synthetic page failure.")
            yield self.record("two")

        self.client.iter_recordings.side_effect = listing
        result = self.runjob(target_date=date(2025, 5, 14))
        self.assertEqual((result["state"], result["recordings_downloaded"]), ("partial", 2))
        self.assertEqual(
            {p.parent.parent.name for p in (self.root / "archive").rglob("*.m4a")}, {"20250515"}
        )
        self.cfg.update_account_last_run.assert_not_called()
        self.client.iter_recordings.side_effect = lambda h, a, b: iter(
            [self.record("one" if h == "alpha" else "two")]
        )
        repeat = self.runjob(target_date=date(2025, 5, 14))
        self.assertEqual((repeat["state"], repeat["recordings_skipped"]), ("success", 2))
        self.assertEqual(self.client.download_recording.call_count, 2)
        self.cfg.update_account_last_run.assert_not_called()

    def test_catchup_after_outage_and_reconcile_delayed_sibling(self):
        self.account["host_ids"] = ["alpha"]
        self.runjob()
        self.now = datetime(2025, 6, 23, 12, tzinfo=timezone.utc)
        requests = []

        def listing(host, first, last):
            requests.append((first, last))
            if first <= date(2025, 5, 22) <= last:
                yield self.record("late", "2025-05-22")

        self.client.iter_recordings.side_effect = listing
        result = self.runjob()
        self.assertEqual(result["recordings_downloaded"], 1)
        self.assertTrue(all((last - first).days < 28 for first, last in requests))
        self.assertTrue(any(first <= date(2025, 5, 22) <= last for first, last in requests))

    def test_sparse_historical_scan_reaches_named_start(self):
        target = date(2025, 2, 8)

        def listing(host, first, last):
            if first <= target <= last and host == "alpha":
                yield self.record("old", str(target))

        self.client.iter_recordings.side_effect = listing
        result = self.runjob(download_all=True)
        self.assertEqual((result["state"], result["recordings_downloaded"]), ("success", 1))

    def test_malformed_file_does_not_hide_ready_sibling(self):
        m = self.record("one")
        m["recording_files"].insert(0, {"file_type": "M4A"})
        self.client.iter_recordings.side_effect = (
            lambda h, a, b: iter([m]) if h == "alpha" else iter([])
        )
        result = self.runjob(target_date=date(2025, 5, 14))
        self.assertEqual((result["state"], result["recordings_downloaded"]), ("partial", 1))
        self.assertGreaterEqual(result["action_required"], 1)

    def test_awaiting_recording_retried_outside_overlap(self):
        self.account["host_ids"] = ["alpha"]
        item = self.record("pending", status="processing")
        self.client.iter_recordings.side_effect = (
            lambda h, a, b: iter([item]) if a <= date(2025, 5, 14) <= b else iter([])
        )
        result = self.runjob(target_date=date(2025, 5, 14))
        self.assertEqual((result["state"], result["awaiting_availability"]), ("awaiting_retry", 1))
        self.now = datetime(2025, 8, 20, 12, tzinfo=timezone.utc)
        self.client.iter_recordings.side_effect = lambda *args: iter([])
        self.client.meeting_recordings.return_value = self.record("pending")
        result = self.runjob()
        self.assertEqual(result["recordings_downloaded"], 1)
        self.client.meeting_recordings.assert_called_once_with("meeting-pending")

    def test_no_roster_auth_failure_and_known_empty_are_distinct(self):
        self.client.iter_hosts.side_effect = ZoomAPIError("Set recording hosts.")
        self.assertEqual(self.runjob()["state"], "unknown")
        self.client.iter_hosts.side_effect = lambda *args: iter(["alpha"])
        self.assertEqual(self.runjob()["state"], "no_recordings")

    def test_media_locator_refresh_and_scoped_stats(self):
        self.account["host_ids"] = ["alpha"]
        item = self.record("expired")
        self.client.iter_recordings.side_effect = lambda *args: iter([item])
        fresh = self.record("expired")
        fresh["recording_files"][0]["download_url"] = "https://zoom.us/new"
        self.client.meeting_recordings.return_value = fresh

        def transfer(url, path, expected_size):
            if url.endswith("dummy"):
                exc = ZoomAPIError("Expired locator")
                exc.status_code = 403
                raise exc
            Path(path).write_bytes(self.media)

        self.client.download_recording.side_effect = transfer
        result = self.runjob(target_date=self.now.date())
        self.assertEqual(result["recordings_downloaded"], 1)
        self.assertEqual(self.stats.get_summary()["total_downloaded"], 1)
        self.assertEqual(self.client.download_recording.call_count, 2)

    def test_undue_retry_and_missing_availability_never_become_empty_success(self):
        self.account["host_ids"] = ["alpha"]
        item = self.record("pending")
        del item["recording_files"][0]["status"]
        self.client.iter_recordings.side_effect = lambda *args: iter([item])
        self.assertEqual(self.runjob(target_date=self.now.date())["awaiting_availability"], 1)
        self.client.iter_recordings.side_effect = lambda *args: iter([])
        res = self.runjob()
        self.assertEqual((res["state"], res["awaiting_availability"]), ("awaiting_retry", 1))
        self.cfg.update_account_last_run.assert_not_called()
        self.client.download_recording.assert_not_called()
        self.client.meeting_recordings.assert_not_called()

    def test_provider_cooldown_survives_restart_and_other_account_finishes(self):
        from zoom_api import ZoomRateLimitError

        self.account["host_ids"] = ["alpha"]
        other = {
            **self.account,
            "id": "B",
            "account_id": "tenantB",
            "custom_name": "Second",
            "host_ids": ["b"],
        }
        self.cfg.get_accounts = lambda: [self.account, other]
        healthy = MagicMock()
        healthy.iter_hosts.return_value = ["b"]
        healthy.iter_recordings.side_effect = lambda *args: iter([])
        self.client.iter_recordings.side_effect = ZoomRateLimitError(7200)
        with patch(
            "scheduler.ZoomClient",
            side_effect=lambda tenant, *a: self.client if tenant == "tenant" else healthy,
        ):
            result = self.runjob()
            self.assertEqual(result["state"], "partial")
            self.assertEqual(
                [r["state"] for r in result["accounts"]], ["awaiting_retry", "no_recordings"]
            )
            self.cfg.update_account_last_run.assert_called_once_with("B")
            again = SchedulerService(self.cfg, self.stats)
            self.addCleanup(again.shutdown)
            jid = again.run_now(account_ids=["A"])
            again.wait_for_jobs()
            self.assertEqual(again.get_status(jid)["selected_run"]["state"], "awaiting_retry")
            self.assertEqual(self.client.authenticate.call_count, 1)

    def test_background_retry_respects_minimum_delay_and_selected_roster(self):
        self.service.ledger.clock(enabled=1)
        self.account["host_ids"] = ["alpha"]
        missing = self.record("pending", status="processing")
        self.client.iter_recordings.side_effect = lambda *args: iter([missing])
        self.runjob(target_date=self.now.date())
        self.now += timedelta(minutes=5)
        self.service._dispatch_retries(self.now)
        self.assertEqual(self.service.get_status()["last_run"]["kind"], "manual")
        self.now += timedelta(minutes=12)
        self.account["host_ids"] = ["excluded"]
        self.service._dispatch_retries(self.now)
        self.assertEqual(self.service.get_status()["last_run"]["kind"], "manual")
        self.account["host_ids"] = ["alpha"]
        self.client.meeting_recordings.return_value = self.record("pending")
        self.service._dispatch_retries(self.now)
        self.service.wait_for_jobs()
        latest = self.service.get_status()["last_run"]
        self.assertEqual(
            (latest["kind"], latest["scope"], latest["recordings_downloaded"]),
            ("retry", "pending_retries", 1),
        )

    def test_stats_retention_failure_does_not_block_audio(self):
        self.account["host_ids"] = ["alpha"]
        self.client.iter_recordings.side_effect = lambda *args: iter([self.record("audio")])
        with patch.object(self.stats, "purge_participants", side_effect=OSError()):
            result = self.runjob(target_date=self.now.date())
        self.assertEqual((result["recordings_downloaded"], result["state"]), (1, "partial"))
        self.assertIn("RETENTION_ERROR", [e["type"] for e in result["errors"]])

    def test_slow_account_isolated_and_participant_work_runs_after_media(self):
        self.now = datetime.now(timezone.utc)
        self.account["host_ids"] = ["alpha"]
        other = {
            **self.account,
            "id": "B",
            "account_id": "tenantB",
            "custom_name": "Second",
            "host_ids": ["b"],
        }
        self.cfg.get_accounts = lambda: [self.account, other]
        self.cfg.data["collect_participants"] = True
        published = threading.Event()
        seen = threading.Event()
        other_client = MagicMock()
        other_client.iter_hosts.return_value = ["b"]
        other_client.iter_recordings.side_effect = lambda *args: iter(
            [self.record("second", str(self.now.date()))]
        )

        def write(url, path, size):
            Path(path).write_bytes(self.media)
            published.set()

        other_client.download_recording.side_effect = write

        def attendance(mid):
            self.assertTrue(any((self.root / "archive").rglob("*.m4a")))
            seen.set()
            return []

        other_client.get_meeting_participants.side_effect = attendance

        def slow(*args):
            self.assertTrue(published.wait(4))
            return iter([])

        self.client.iter_recordings.side_effect = slow
        with patch(
            "scheduler.ZoomClient",
            side_effect=lambda tenant, *args: self.client if tenant == "tenant" else other_client,
        ):
            first = self.runjob(target_date=self.now.date())
            repeat = self.runjob(target_date=self.now.date())
        self.assertTrue(first["success"], first)
        self.assertTrue(repeat["success"], repeat)
        self.assertTrue(seen.is_set())
        self.assertEqual(other_client.get_meeting_participants.call_count, 1)

    def test_explicit_host_mismatch_fails_closed_and_email_rename_reuses_canonical_object(self):
        self.account["host_ids"] = ["alpha"]
        rec = self.record("one")
        rec["host_id"] = "foreign"
        self.client.iter_recordings.side_effect = lambda *args: iter([rec])
        mismatch = self.runjob(target_date=self.now.date())
        self.assertFalse(mismatch["success"])
        self.client.download_recording.assert_not_called()
        for address in ("old@example.invalid", "new@example.invalid"):
            self.account["host_ids"] = [address]
            rec.update(host_id="alpha", host_email=address)
            result = self.runjob(target_date=self.now.date())
            self.assertTrue(result["success"])
        self.assertEqual(result["recordings_skipped"], 1)
        self.assertEqual(self.client.download_recording.call_count, 1)

    def test_retained_retry_does_not_archive_file_from_reassigned_email(self):
        self.account["host_ids"] = ["host@example.invalid"]
        item = self.record("one", status="processing")
        item.update(host_id="former-id", host_email="host@example.invalid")
        self.client.iter_recordings.side_effect = lambda *args: iter([item])
        self.assertEqual(self.runjob(target_date=self.now.date())["awaiting_availability"], 1)
        self.now += timedelta(hours=2)
        self.client.iter_recordings.side_effect = lambda *args: iter([])
        moved = self.record("one")
        moved.update(host_id="former-id", host_email="someone-else@example.invalid")
        self.client.meeting_recordings.return_value = moved
        result = self.runjob()
        self.assertFalse(result["success"])
        self.client.download_recording.assert_not_called()

    def test_persistent_permission_denial_requires_admin_action(self):
        self.account["host_ids"] = ["alpha"]
        item = self.record("denied")
        self.client.iter_recordings.side_effect = lambda *args: iter([item])
        error = ZoomAPIError("Cloud recording access denied.")
        error.status_code = 403
        self.client.download_recording.side_effect = error
        self.client.meeting_recordings.return_value = item
        result = self.runjob(target_date=self.now.date())
        self.assertEqual(result["action_required"], 1)
        self.client.iter_recordings.side_effect = lambda *args: iter([])
        again = self.runjob()
        self.assertEqual(again["action_required"], 1)
        self.assertFalse(again["success"])
