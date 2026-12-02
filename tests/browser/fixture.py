"""Run the real Flask routes against disposable state for the Chromium regression suite."""
import base64
import hashlib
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
from urllib.parse import parse_qs

from cryptography.fernet import Fernet
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app import create_app
from archive_store import ArchiveStore
from runtime_secrets import bootstrap_token


def synthetic_token(transport, request, **unused):
    """The browser's synthetic issuer has one token endpoint. Deny all other traffic."""
    from requests import Response
    if request.method != "POST" or request.url != "https://api.dropboxapi.com/oauth2/token":
        raise AssertionError("Unexpected provider request in browser fixture")
    fields = parse_qs(request.body)
    verifier = fields.get("code_verifier", [""])[0]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    if (fields.get("grant_type") != ["authorization_code"] or
            fields.get("redirect_uri") != ["http://localhost:5500/oauth/dropbox/callback"] or
            fields.get("client_id") != ["browserFixture"] or fields.get("code") != ["fixture-" + challenge] or
            not 43 <= len(verifier) <= 128):
        raise AssertionError("Unexpected authorization-code exchange in browser fixture")
    response = Response()
    response.status_code = 200
    response._content = json.dumps({"account_id": "synthetic-browser-account",
                                    "scope": "account_info.read files.metadata.read files.content.write",
                                    "refresh_token": secrets.token_urlsafe(48)}).encode()
    response._content_consumed = True
    return response


def serve(app, root, **metadata):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        print(json.dumps({"origin":f"http://127.0.0.1:{server.server_port}",
                          "setup_code":bootstrap_token(root), **metadata}), flush=True)
        sys.stdin.buffer.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        app.extensions["scheduler_service"].shutdown()
        app.extensions["stats_manager"].close()


def main():
    # Child-owned keys ensure no secret or configuration is inherited from an installation.
    os.environ["ZOOM_CAPTURE_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    with tempfile.TemporaryDirectory(prefix="zoom-browser-") as folder, patch(
        "requests.sessions.Session.send", new=synthetic_token
    ):
        root = Path(folder).resolve()
        if sys.argv[1:] == ["--fresh-offline"]:
            app = create_app(root / "fixture.json", root / "state.db", testing=True, offline=True)
            with patch("requests.sessions.Session.send", side_effect=AssertionError("Offline provider request")) as network:
                serve(app, root)
                network.assert_not_called()
            return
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
        serve(app, root, first=accounts[0]["id"])


if __name__ == "__main__":
    main()
