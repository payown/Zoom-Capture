import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from stats_collector import StatsCollector
from stats_manager import StatsManager


class AttendanceTests(unittest.TestCase):
    def test_empty_complete_snapshot_cached_but_failed_fetch_retried(self):
        with TemporaryDirectory() as directory:
            stats = StatsManager(Path(directory) / "stats.db")
            stats.init_db()
            remote = Mock()
            remote.get_meeting_participants.side_effect = [RuntimeError("fixture"), []]
            collector = StatsCollector(remote, stats, account_id="local-account")
            with self.assertRaises(RuntimeError):
                collector.collect_meeting_participants("meeting")
            self.assertFalse(stats.participants_collected("local-account", "meeting"))
            self.assertEqual(collector.collect_meeting_participants("meeting"), 0)
            self.assertTrue(stats.participants_collected("local-account", "meeting"))
            self.assertEqual(collector.collect_meeting_participants("meeting"), 0)
            self.assertEqual(remote.get_meeting_participants.call_count, 2)
