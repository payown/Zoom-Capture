"""Archive inventory ages must be available to administrators without JavaScript."""
from datetime import datetime
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
import unittest

from bs4 import BeautifulSoup

from app import create_app


class DashboardInventoryTest(unittest.TestCase):
    def test_archive_filters_segment_day_and_renders_both_instants(self):
        with TemporaryDirectory() as private:
            state = Path(private)
            archive = state / "archive"
            archive.mkdir()
            app = create_app(config_path=state / "config.json", db_path=state / "test.db",
                             secret_key=token_hex(32), testing=True)
            app.extensions["config_manager"].update_settings({"base_archive_path": str(archive)})
            scheduler = app.extensions["scheduler_service"]
            with scheduler.ledger.connection() as db:
                db.execute("""INSERT INTO archive_objects(root,object_key,account_id,host_id,meeting_id,
                    file_id,recorded_date,topic,status) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (scheduler.archive._root_name(archive), "k", "a", "h", "m", "f", "2026-01-02",
                     "Overnight fixture", "retry"))
            scheduler.discovery.discovered(("a","h","m","f"), "2026-01-02", "2026-01-03", "job",
                                           "2026-01-02T23:00:00+00:00", "2026-01-03T00:01:00+00:00")
            from app import archive_page
            with app.test_request_context("/archive?segment_day=2026-01-03"):
                page = BeautifulSoup(archive_page(), "html.parser")
                self.assertIn("Recording segment date", page.select_one('label[for="segmentDay"]').get_text())
                self.assertIn("Overnight fixture", page.get_text())
                self.assertIn("2026-01-02T23:00:00+00:00", page.get_text())
                self.assertIn("2026-01-03T00:01:00+00:00", page.get_text())
            with app.test_request_context("/archive?segment_day=2026-01-02"):
                self.assertNotIn("Overnight fixture", archive_page())

    def test_unscanned_root_and_completed_scan_are_distinguishable(self):
        with TemporaryDirectory() as private:
            state = Path(private)
            archive = state / "archive"
            archive.mkdir()
            app = create_app(config_path=state / "config.json", db_path=state / "test.db",
                             secret_key=token_hex(32), testing=True)
            app.extensions["config_manager"].update_settings({"base_archive_path": str(archive)})
            with app.test_request_context():
                from app import dashboard
                unscanned = BeautifulSoup(dashboard(), "html.parser")
                self.assertIn("No inventory scan completed", unscanned.get_text())
                app.extensions["scheduler_service"].archive.scan(archive)
                scanned = BeautifulSoup(dashboard(), "html.parser")
                timestamp = scanned.select_one("time[datetime]")
                self.assertIsNotNone(timestamp)
                self.assertIsNotNone(datetime.fromisoformat(timestamp["datetime"]).tzinfo)
                self.assertIn("UTC", timestamp.get_text())
