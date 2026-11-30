"""Start the supported entry point with empty temporary state and no Zoom accounts."""

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from filelock import FileLock

PROJECT = Path(__file__).resolve().parents[1]


class LocalServiceHTTPTests(unittest.TestCase):
    def test_private_loopback_service_starts_with_isolated_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            with socket.socket() as reserve:
                reserve.bind(("127.0.0.1", 0))
                port = reserve.getsockname()[1]
            # Start a new private service. Never read the application's real .env.
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("ZOOM_", "FLASK_"))
            }
            env["ZOOM_CAPTURE_PORT"] = str(port)
            executable = sys.executable
            if os.name == "nt" and sys.prefix != sys.base_prefix:
                # Use CPython's Windows multiprocessing launch convention. Terminating
                # the venv redirector alone can leave the actual HTTP worker alive.
                executable = sys._base_executable
                env["__PYVENV_LAUNCHER__"] = sys.executable
            child = subprocess.Popen(
                [
                    executable,
                    "-B",
                    str(PROJECT / "service.py"),
                    "--state-dir",
                    str(directory),
                    "serve",
                ],
                cwd=directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                opener = build_opener(ProxyHandler({}))
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    if child.poll() is not None:
                        self.fail(
                            "Isolated service failed to start: "
                            + child.stderr.read().decode(errors="replace")
                        )
                    try:
                        with opener.open(
                            f"http://127.0.0.1:{port}/setup", timeout=2
                        ) as response:
                            self.assertEqual(response.status, 200)
                            self.assertIn("no-store", response.headers["Cache-Control"])
                            self.assertIn(b"csrf-token", response.read())
                        break
                    except URLError:
                        time.sleep(0.1)
                else:
                    self.fail("Isolated loopback service startup timed out.")
                self.assertTrue((directory / "zoom_capture.db").is_file())
            finally:
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
                child.stderr.close()
                with FileLock(str(directory / "zoom_capture.db.scheduler.lock"), timeout=2):
                    pass
