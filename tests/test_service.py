import configparser
import os
import plistlib
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class ServiceTests(unittest.TestCase):
    def test_units_use_service_identity_and_no_public_keys(self):
        unit = configparser.ConfigParser(strict=False)
        unit.read(ROOT / "services/zoom-archival.service")
        plist = plistlib.loads((ROOT / "services/zoom-archival.plist").read_bytes())
        self.assertNotIn(
            "FLASK_SECRET_KEY", (ROOT / "services/zoom-archival.service").read_text()
        )
        self.assertNotIn("FLASK_SECRET_KEY", plist.get("EnvironmentVariables", {}))
        self.assertEqual(unit["Service"]["UMask"], "0077")
        self.assertIn("service.py", unit["Service"]["ExecStart"])
        self.assertTrue(plist["UserName"])
        self.assertIn("/opt/zoom-capture/service.py", plist["ProgramArguments"])

    def test_key_provisioning_and_owner_command(self):
        from runtime_secrets import signing_key, valid_bootstrap_token
        from service import main

        with TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
            root = Path(temp)
            first = signing_key(root)
            self.assertEqual(first, signing_key(root))
            self.assertGreaterEqual(len(first), 32)
            output = StringIO()
            with redirect_stdout(output):
                main(["--state-dir", temp, "setup-code"])
                main(["--state-dir", temp, "setup-code"])
            codes = output.getvalue().splitlines()
            self.assertEqual(len(codes), 2)
            self.assertNotEqual(codes[0], codes[1])
            self.assertTrue(all(valid_bootstrap_token(root, code) for code in codes))
            self.assertFalse((root / "config.json").exists())
            self.assertNotEqual(codes[0], first)
            for placeholder in (
                "GENERATE_AND_PASTE_A_64_CHAR_HEX_SECRET",
                "<GENERATE_AND_PASTE_A_64_CHAR_HEX_SECRET>",
            ):
                with patch.dict(os.environ, {"FLASK_SECRET_KEY": placeholder}):
                    with self.assertRaises(ValueError):
                        signing_key(root)

    def test_server_loopback_shutdown(self):
        from service import serve_dashboard
        from unittest.mock import MagicMock

        app = MagicMock()
        scheduler = app.extensions["scheduler_service"]
        with (
            patch("waitress.create_server") as make,
            patch.dict(os.environ, {}, clear=True),
        ):
            serve_dashboard(app)
            self.assertEqual(make.call_args.kwargs["host"], "127.0.0.1")
            scheduler.start_service.assert_called_once()
            scheduler.shutdown.assert_called_once()
            make.return_value.close.assert_called_once()
