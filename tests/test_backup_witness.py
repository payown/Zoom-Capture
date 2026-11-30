"""Independent challenge of the quiesced-source snapshot and restore commands."""
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from app import create_app
from config_manager import ConfigError, ConfigManager
from service import main


class OperatorSnapshotTests(unittest.TestCase):
    def test_source_changes_during_copy_cannot_receive_a_seal(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        source = base / "source"
        source.mkdir(mode=0o700)
        create_app(source / "config.json", source / "zoom_capture.db", testing=True)
        cfg = ConfigManager(source / "config.json")
        cfg.add_account("Synthetic", "fixture-account", "fixture-client", "fixture-value")
        copy_bytes = shutil.copyfileobj
        def change_after_config(input_file, output, *args):
            copy_bytes(input_file, output, *args)
            if Path(input_file.name).name == "zoom_capture.db":
                cfg.update_settings({"run_time": "02:00"})
        interrupted = base / "incomplete"
        args = ["--state-dir", str(source), "backup-state", "--destination"]
        with patch("state_backup.shutil.copyfileobj", side_effect=change_after_config), self.assertRaises(ConfigError):
            main([*args, str(interrupted)])
        self.assertFalse((interrupted / "backup-manifest.json").exists())
        with self.assertRaises(ConfigError):
            main(["--state-dir", str(interrupted), "verify-backup"])
        protected = base / "closed"
        with redirect_stdout(StringIO()):
            main([*args, str(protected)])
            main(["--state-dir", str(protected), "verify-backup"])
        restored = ConfigManager(protected / "config.json")
        self.assertEqual(restored.get_settings()["run_time"], "02:00")
        self.assertEqual(restored.get_accounts()[0]["client_secret"], "fixture-value")
        with self.assertRaises(ConfigError):
            main([*args, str(protected)])
