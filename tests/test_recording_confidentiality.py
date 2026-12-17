"""Compare the independently reviewed route inventory with a populated, offline Flask fixture."""
import concurrent.futures
from contextlib import ExitStack
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from app import create_app, log_file_for
from file_manager import ArchivePathError, checked_path
from runtime_secrets import bootstrap_token, ENROLLMENT_SECONDS
from werkzeug.exceptions import BadRequest


INVENTORY = Path(__file__).resolve().parents[1] / "docs/docker/RECORDING-CONFIDENTIALITY.md"
ROWS = re.compile(r"^\| (GET|POST|PATCH|PUT|DELETE) \| `([^`]+)` \| (Public|Owner) \|", re.M)


def post(client, path, **data):
    token = client.get("/api/csrf").json["token"]
    return client.post(path, json=data, headers={"X-CSRF-Token": token})


class ConfidentialityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.app = create_app(self.root / "config.json", self.root / "zoom_capture.db", testing=True)
        self.enterContext(patch("requests.sessions.Session.send", side_effect=AssertionError("External call")))
        self.cfg = self.app.extensions["config_manager"]
        self.worker = self.app.extensions["scheduler_service"]
        self.owner = self.app.test_client()
        self.password = secrets.token_urlsafe(32)

    def enroll(self):
        result = post(self.owner, "/api/setup", password=self.password, setup_code=bootstrap_token(self.root))
        self.assertEqual(result.status_code, 200)

    def seed(self):
        self.audio = b"synthetic confidential audio bytes"
        self.zoom, self.dropbox = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.folder = self.root / "archive"
        self.folder.mkdir()
        (self.folder / "private-recording.m4a").write_bytes(self.audio)
        (self.root / "zoom_archival_20250115.log").write_bytes(b"Synthetic confidential log")
        self.cfg.update_settings({"base_archive_path": str(self.folder), "log_path": str(self.root)})
        account = self.cfg.add_account("Confidential account", "tenant", "client", self.zoom)
        self.account = account["id"]
        self.cfg.update_dropbox({"app_key": "exampleApp", "account_id": "test-account",
                                "refresh_token": self.dropbox, "root": "/Private-Destination"}, revision="")
        stats = self.app.extensions["stats_manager"]
        stats.record_meeting_data({"uuid": "private-meeting", "topic": "Confidential title",
            "host_email": "private-host@example.test", "start_time": "2025-01-15T00:00:00Z",
            "recording_files": [{"id": "private-recording", "file_type": "M4A",
                                 "download_url": "https://example.invalid/private-locator"}]}, self.account)
        root_name = self.worker.archive._root_name(self.folder)
        with self.worker.ledger.connection() as db:
            db.execute("""INSERT INTO archive_objects(root,object_key,account_id,host_id,meeting_id,
                file_id,recorded_date,topic,status,error) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (root_name,"test-key",self.account,"private-host","private-meeting","private-recording",
                 "2025-01-15","Confidential title","failed","Private failure"))
            db.execute("INSERT INTO archive_candidates(root,path,reason) VALUES(?,?,?)",
                       (root_name,"private-recovery.m4a","Private candidate"))
            db.execute("""INSERT INTO dropbox_jobs(object_key,root,account,app_key,folder,destination,
                bytes,sha256,status) VALUES(?,?,?,?,?,?,?,?,?)""",
                ("a"*64,root_name,"test-account","exampleApp","/Private-Destination",
                 "/Private-Destination/private-recording.m4a",100,"test-hash","pending"))

    def test_reviewed_routes_and_all_owner_reads(self):
        reviewed = {(method, path): access for method, path, access in ROWS.findall(INVENTORY.read_text("utf-8"))}
        registered = {(m, r.rule) for r in self.app.url_map.iter_rules() for m in r.methods - {"HEAD", "OPTIONS"}}
        self.assertEqual(registered, set(reviewed))
        self.enroll()
        self.seed()
        original = self.cfg.config_path.read_bytes()
        private = [self.audio, self.zoom.encode(), self.dropbox.encode(), self.password.encode(),
                   b"private-locator", b"private-recording", b"Confidential title", b"Private failure",
                   b"Private candidate", b"Confidential account", b"private-host", b"2025-01-15",
                   b"Private-Destination", b"Synthetic confidential log"]
        for rule in self.app.url_map.iter_rules():
            method, = rule.methods - {"HEAD", "OPTIONS"}
            if reviewed[method, rule.rule] == "Public":
                continue
            path = rule.rule.replace("<account_id>", self.account).replace("<log_date>", "20250115")
            for verb, headers in ([(v, {}) for v in sorted(rule.methods)] +
                                  ([("GET", {"Range": "bytes=0-7"})] if method == "GET" else [])):
                with self.subTest(path=path, method=verb, headers=headers):
                    client = self.app.test_client()
                    if verb not in {"GET", "HEAD", "OPTIONS"}:
                        headers = {"X-CSRF-Token": client.get("/api/csrf").json["token"]}
                    with client.open(path, method=verb, headers=headers) as response:
                        self.assertEqual(response.status_code, 401 if path.startswith("/api/") else 302)
                        if response.status_code == 302:
                            self.assertEqual(response.location, "/login")
                        self.assertEqual(response.cache_control.no_store, True)
                        wire = response.data + str(response.headers).encode()
                        self.assertFalse(any(marker in wire for marker in private))
            if method == "GET":
                with self.subTest(owner=path), self.owner.get(path) as result:
                    self.assertEqual(result.status_code, 200)
                    self.assertTrue(result.cache_control.no_store)
                    for marker in private[:5]:
                        self.assertNotIn(marker, result.data + str(result.headers).encode())
            else:
                self.assertEqual(self.owner.open(path, method=method, json={}).status_code, 403)
        self.assertEqual(self.cfg.config_path.read_bytes(), original)
        self.assertIn(b"Confidential title", self.owner.get("/api/stats/export").data)
        self.assertIn(b"Private candidate", self.owner.get("/archive").data)
        self.assertIn(b"Private-Destination", self.owner.get("/dropbox").data)

    def test_owner_account_and_scheduler_actions(self):
        self.enroll()
        self.seed()
        headers = {"X-CSRF-Token": self.owner.get("/api/csrf").json["token"]}
        endpoint = "/api/accounts/" + self.account
        with ExitStack() as mocks:
            for method in ("start", "stop", "run_now"):
                mocks.enter_context(patch.object(self.worker, method, return_value="fixture-job"))
            zoom = mocks.enter_context(patch("app.ZoomClient"))
            zoom.return_value.test_connection.return_value = {
                "authenticated": True, "discovery": "complete", "hosts_checked": 1, "errors": [],
            }
            for verb, path, data, status in (
                ("POST", "/api/accounts", {"custom_name":"Second","account_id":"2","client_id":"2",
                    "client_secret":self.zoom,"host_mode":"selected","host_ids":["example"]}, 201),
                ("PUT", endpoint, {"custom_name":"Changed"}, 200),
                ("PATCH", endpoint + "/toggle", {"enabled":True}, 200),
                ("POST", endpoint + "/test", {}, 200),
                ("PUT", "/api/settings", {"history_days":200}, 200),
                ("POST", "/api/settings/test-paths", {"log_path":str(self.root)}, 200),
                ("POST", "/api/manual-run", {"account_ids":[self.account]}, 202),
                ("POST", "/api/scheduler/start", {}, 200), ("POST", "/api/scheduler/stop", {}, 200),
                ("DELETE", endpoint, {}, 204), ("POST", "/logout", {}, 302),
            ):
                with self.subTest(path=path, method=verb):
                    result = self.owner.open(path, method=verb, json=data, headers=headers)
                    self.assertEqual(result.status_code, status)
                    self.assertNotIn(self.zoom.encode(), result.data)

    def test_enrollment_lifetime_and_single_winner(self):
        first = bootstrap_token(self.root)
        for password in ("a" * 11, "a" * 1025):
            self.assertEqual(post(self.owner, "/api/setup", password=password, setup_code=first).status_code, 400)
        with patch("time.time", return_value=time.time() + ENROLLMENT_SECONDS + 2):
            self.assertEqual(post(self.owner, "/api/setup", password=self.password, setup_code=first).status_code, 403)
        self.assertFalse(self.cfg.get_auth())
        barrier = threading.Barrier(2)
        def enroll_once(_):
            client = self.app.test_client()
            code = bootstrap_token(self.root)
            barrier.wait(timeout=15)
            return post(client, "/api/setup", password=self.password, setup_code=code).status_code
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(enroll_once, range(2))), [200, 409])
        self.assertEqual(post(self.owner, "/api/setup", password=self.password, setup_code=first).status_code, 409)

    def test_origin_and_public_responses(self):
        self.enroll()
        self.seed()
        anonymous = self.app.test_client()
        origin = {"Origin": "https://other.example.test"}
        for path in ("/login", "/setup", "/api/csrf", "/api/status", "/static/js/auth.js",
                     "/static/js/dropbox.js", "/static/css/style.css"):
            with self.subTest(path=path), anonymous.get(path, headers=origin) as response:
                self.assertTrue(response.cache_control.no_store)
                self.assertEqual(response.headers["X-Frame-Options"], "DENY")
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                self.assertNotIn("Access-Control-Allow-Origin", response.headers)
                for marker in (self.zoom, self.dropbox, self.password, "Confidential account"):
                    self.assertNotIn(marker, response.get_data(as_text=True) + str(response.headers))
        self.assertEqual(self.owner.post("/api/manual-run", headers=origin,
                                         json={"account_ids":[self.account]}).status_code, 403)

    def test_logout_revokes_only_this_session_and_throttle_recovers(self):
        self.enroll()
        other = self.app.test_client()
        self.assertEqual(post(other, "/api/login", password=self.password).status_code, 200)
        saved = self.owner.get_cookie("session").value
        self.assertEqual(post(self.owner, "/logout").status_code, 302)
        for cookie in (saved, "invalid-signature"):
            self.owner.set_cookie("session", cookie)
            self.assertEqual(self.owner.get("/api/logs/20250115/download").status_code, 401)
        self.assertEqual(other.get("/api/status").status_code, 200)
        for _ in range(9):  # The successful login also used this address and minute.
            reply = post(self.owner, "/api/login", password="incorrect")
            self.assertEqual((reply.status_code, reply.json), (401, {"error":"Invalid password."}))
        self.assertEqual(post(self.owner, "/api/login", password=self.password).status_code, 429)
        with patch("time.time", return_value=time.time() + 65):
            self.assertEqual(post(self.owner, "/api/login", password=self.password).status_code, 200)

    def test_only_approved_assets_and_no_data_mount_file_service(self):
        self.enroll()
        self.seed()
        assets = Path(self.app.static_folder)
        public = self.root / "web"
        public.mkdir()
        self.app.static_folder = str(public)
        (public / "js").mkdir()
        (public / "js/app.js").write_bytes((assets / "js/app.js").read_bytes())
        (public / "private-recording.m4a").write_bytes(self.audio)
        os.link(public / "private-recording.m4a", public / "js/auth.js")
        names = ("static/private-recording.m4a", "data/archive/private-recording.m4a",
                 "archive/private-recording.m4a", "download/private-recording", "data/state/config.json",
                 "data/state/zoom_capture.db", ".zoom-capture-secrets/session.key",
                 ".zoom-capture-secrets/credentials.key", "backup/config.json", "tmp/private-recording.m4a",
                 "archive/private-recovery.m4a", "static/PRIVATE-RECORDING.M4A", "static/r%C3%A9union.m4a",
                 "static/js/auth.js")
        for client in (self.app.test_client(), self.owner):
            with client.get("/static/js/app.js") as asset:
                self.assertEqual(asset.status_code, 200)
            for name in names:
                with self.subTest(path=name), client.get("/" + name, headers={"Range":"bytes=0-31"}) as result:
                    self.assertEqual(result.status_code, 404)
                    self.assertNotIn(self.audio, result.data)

    def test_mounted_directory_probe_and_linked_log(self):
        self.enroll()
        self.cfg.update_settings({"log_path": str(self.root)})
        outside = self.root / "unexpected"
        with patch.dict(self.cfg._mounted_paths, {"log_path": str(self.root)}):
            self.assertEqual(post(self.owner, "/api/settings/test-paths", log_path=str(outside)).status_code, 400)
            self.assertFalse(outside.exists())
        os.link(self.cfg.config_path, self.root / "zoom_archival_20250115.log")
        for suffix in ("", "/download"):
            self.assertEqual(self.owner.get("/api/logs/20250115" + suffix).status_code, 403)

    def test_file_selectors_validate_before_opening(self):
        self.cfg.update_settings({"log_path": str(self.root)})
        with self.app.test_request_context("/"):
            self.assertEqual(log_file_for("20250115"), self.root / "zoom_archival_20250115.log")
            for invalid in ("config.json", "../fixture", str(self.root / "fixture"), "２０２５０１１５"):
                with self.subTest(selector=invalid), self.assertRaises(BadRequest):
                    log_file_for(invalid)
        for invalid in ("../fixture", str(self.root / "fixture")):
            with self.subTest(relative=invalid), self.assertRaises(ArchivePathError):
                checked_path(self.root, invalid)
