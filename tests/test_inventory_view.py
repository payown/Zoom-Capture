"""Archive inventory ages must be available to administrators without JavaScript."""
from datetime import datetime
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
import unittest

from bs4 import BeautifulSoup

from app import create_app


class DashboardInventoryTest(unittest.TestCase):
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
