"""Run the real Flask routes against disposable state for the Chromium regression suite."""
import json
import logging
import os
import secrets
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app import create_app
from archive_store import ArchiveStore
from runtime_secrets import bootstrap_token


def main():
    # Child-owned keys ensure no secret or configuration is inherited from an installation.
    os.environ["ZOOM_CAPTURE_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    with tempfile.TemporaryDirectory(prefix="zoom-browser-") as folder, patch(
        "requests.sessions.Session.send", side_effect=AssertionError("Zoom HTTP is disabled in browser fixtures")
    ):
        root = Path(folder).resolve()
        archive, logs = root / "archive", root / "logs"
        archive.mkdir()
        logs.mkdir()
        db = root / "state.db"
        app = create_app(config_path=root / "fixture.json", db_path=db,
                         secret_key=secrets.token_urlsafe(40), testing=True)
        cfg = app.extensions["config_manager"]
        cfg.update_settings({"base_archive_path": str(archive), "log_path": str(logs), "timezone": "UTC"})
        names = ["First fixture", "Second fixture", "Disabled fixture"]
        accounts = [cfg.add_account(name, "synthetic-" + str(i), "sample", "sample",
                                    host_mode="selected", host_ids=["fixture-host"])
                    for i, name in enumerate(names)]
        cfg.toggle_account(accounts[-1]["id"])
        stamp = datetime.now(timezone.utc)
        current = logs / f"zoom_archival_{stamp:%Y%m%d}.log"
        current.write_text("INFO synthetic history\n" * 3500 + "INFO fixture started\nERROR fixture needs attention\n", encoding="utf-8")
        current.with_name(current.name + ".1").write_text("WARNING prior synthetic entry\n", encoding="utf-8")
        (archive / "unidentified-fixture.m4a").write_bytes(b"Unidentified synthetic fixture")
        (archive / (".zc-" + "a" * 20 + "-" + "b" * 32 + ".part")).write_bytes(b"Synthetic private candidate")
        ArchiveStore(db).scan(archive)
        stats = app.extensions["stats_manager"]
        stats.record_meeting_data({"uuid":"fixture-meeting", "topic":"Synthetic meeting",
                                   "start_time":stamp.isoformat(), "type":2, "duration":20,
                                   "recording_files":[{"id":"fixture-file","file_type":"M4A","file_size":24}]},
                                  accounts[0]["id"])
        worker = app.extensions["scheduler_service"]
        account = accounts[0]["id"]
        worker.discovery.account_name(account, "First fixture")
        for days_ago in range(1,101):
            day = stamp.date() - timedelta(days=days_ago)
            worker.discovery.gap(account,"fixture-host",day,day,"retry","Synthetic listing incomplete.",0)
        identity = (account,"departed-fixture","old-occurrence","waiting-audio")
        worker.discovery.discovered(identity,stamp.date(),stamp.date(),"fixture-run")
        worker.discovery.roster(account,{"fixture-host"})
        worker.run_now = lambda **unused: "browser-fixture-job"
        worker.start = worker.stop = lambda: None
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            print(json.dumps({"origin":f"http://127.0.0.1:{server.server_port}",
                              "setup_code":bootstrap_token(root),"first":accounts[0]["id"]}), flush=True)
            sys.stdin.buffer.read()  # Closing the parent's pipe releases server, SQLite and temp files.
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
            worker.shutdown()
            stats.close()


if __name__ == "__main__":
    main()
