"""Dashboard contract tests using fictitious settings, credentials and logs."""

import csv
import hashlib
import io
import time
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from app import create_app
from runtime_secrets import bootstrap_token


class DashboardContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = create_app(
            config_path=self.root / "config.json",
            db_path=self.root / "test.db",
            secret_key=secrets.token_hex(32),
            testing=True,
        )
        self.client = self.app.test_client()
        self.cfg = self.app.extensions["config_manager"]
        self.service = self.app.extensions["scheduler_service"]
        self.password = " Synthetic Dashboard Passphrase "
        self.owner = bootstrap_token(self.root)

    def token(self, page):
        return BeautifulSoup(self.client.get(page).data, "html.parser").select_one(
            'meta[name="csrf-token"]'
        )["content"]

    def post(self, path, token, **fields):
        return self.client.post(path, json=fields, headers={"X-CSRF-Token": token})

    def enroll(self):
        self.assertEqual(
            self.post(
                "/api/setup",
                self.token("/setup"),
                password=self.password,
                setup_code=self.owner,
            ).status_code,
            200,
        )
        return self.token("/accounts")

    def test_owner_csrf_transport_and_secret_mask(self):
        csrf = self.token("/setup")
        self.assertEqual(
            self.post("/api/setup", csrf, password=self.password).status_code, 403
        )
        self.assertFalse(self.cfg.get_auth().get("password_hash"))
        token = self.enroll()
        self.assertTrue(self.cfg.get_auth()["password_hash"].startswith("scrypt:"))
        self.assertEqual(self.client.post("/logout").status_code, 403)
        self.assertEqual(
            self.client.get(
                "/accounts", environ_overrides={"REMOTE_ADDR": "192.0.2.2"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                "/api/settings", headers={"Host": "outside.example"}
            ).status_code,
            403,
        )
        response = self.post(
            "/api/accounts",
            token,
            custom_name="O'Brien & Sons",
            account_id="fixture",
            client_id="fixture",
            client_secret="fixture-secret",
            host_mode="selected",
            host_ids=["sample-host"],
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("client_secret", response.json)
        self.assertNotIn(b"fixture-secret", response.data)
        page = BeautifulSoup(self.client.get("/accounts").data, "html.parser")
        self.assertTrue(any("O'Brien" in s for s in page.stripped_strings))
        self.assertFalse(
            any(
                "O'Brien" in str(v)
                for el in page.find_all()
                for k, v in el.attrs.items()
                if k.startswith("on")
            )
        )
        self.assertEqual(self.client.get("/logout").status_code, 405)

    def test_getting_started_is_private_and_tracks_saved_evidence(self):
        self.assertTrue(self.client.get("/getting-started").location.endswith("/setup"))
        csrf = self.enroll()
        def checklist():
            page = BeautifulSoup(self.client.get("/getting-started").data, "html.parser")
            self.assertEqual(len(page.select("main ol > li > h2")), 12)
            self.assertFalse(page.select("main form, main button, main input"))
            return page.get_text(" ", strip=True)

        with patch("requests.sessions.Session.send", side_effect=AssertionError("provider request")):
            fresh = checklist()
            for evidence in ("0 of 0 enabled accounts", "No manual single-date download recorded",
                             "Archive directory needs attention", "Operator review required"):
                self.assertIn(evidence, fresh)
            archive = self.root / "recordings"
            archive.mkdir()
            self.cfg.update_settings({"base_archive_path":str(archive)})
            account = self.cfg.add_account("Fixture", "tenant", "client", "secret",
                                           host_mode="all_active", host_ids=[])
            endpoint = "/api/accounts/" + account["id"] + "/test"
            with patch("app.ZoomClient") as factory:
                factory.return_value.test_connection.return_value = {
                    "authenticated":True, "hosts_checked":2, "discovery":"complete", "errors":[]}
                self.assertTrue(self.post(endpoint, csrf).json["success"])
                self.assertIn("1 of 1 enabled Zoom accounts passed", checklist())
                self.assertIn("Passed", BeautifulSoup(self.client.get("/accounts").data, "html.parser")
                              .select_one('[data-field="test"]').get_text())
                factory.return_value.test_connection.return_value = {
                    "authenticated":True, "hosts_checked":0, "discovery":"complete", "errors":[]}
                empty = self.post(endpoint, csrf)
                self.assertFalse(empty.json["success"])
                self.assertIn("No recording hosts", empty.json["errors"][0])
                self.assertIn("0 of 1 enabled Zoom accounts passed", checklist())
                for incomplete in ({"discovery": "complete"}, None):
                    factory.return_value.test_connection.return_value = incomplete
                    response = self.post(endpoint, csrf)
                    self.assertEqual(response.status_code, 200)
                    self.assertFalse(response.json["success"])
                    self.assertEqual(response.json["discovery"], "incomplete")
                    self.assertIn("test again", response.json["error"])
                    self.assertFalse(self.cfg.get_account(account["id"])["connection_test"]["passed"])
                self.cfg.update_account(account["id"], {"client_id":"new-client"})
                self.assertNotIn("connection_test", self.cfg.get_account(account["id"]))
                self.assertFalse(self.cfg.record_zoom_test(account, True))
            self.app.config["OFFLINE_INSPECTION"] = True
            self.assertEqual(self.post(endpoint, csrf).status_code, 409)
            saved = checklist()
            self.assertIn("1 of 1 enabled accounts have recording hosts selected", saved)
            self.assertIn("Archive directory accessible", saved)
            self.assertIn("Tests are paused", saved)

    def test_legacy_login_migrates_once_and_resets_session(self):
        salt = "test-salt"
        digest = hashlib.sha256((salt + self.password).encode()).hexdigest()
        self.cfg.set_auth(salt=salt, password_hash=digest)
        before = self.token("/login")
        response = self.post("/api/login", before, password=self.password)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.cfg.get_auth()["password_hash"].startswith("scrypt:"))
        after = self.token("/accounts")
        self.assertNotEqual(before, after)
        self.assertEqual(self.post("/logout", before).status_code, 403)
        self.assertEqual(self.post("/logout", after).status_code, 302)
        self.assertEqual(self.client.get("/api/status").status_code, 401)

    def test_secure_cookie_and_persistent_tab_tokens(self):
        secure = self.client.get("/setup", base_url="https://localhost")
        self.assertIn("Secure", secure.headers["Set-Cookie"])
        self.assertIn("HttpOnly", secure.headers["Set-Cookie"])
        self.assertIn("SameSite=", secure.headers["Set-Cookie"])
        token = self.enroll()
        self.assertEqual(token, self.token("/accounts"))
        for _ in range(2):
            self.assertEqual(
                self.post(
                    "/api/settings/test-paths", token, base_archive_path=str(self.root)
                ).status_code,
                200,
            )

    def test_writable_probe_preserves_existing_file(self):
        token = self.enroll()
        original = self.root / ".write_test"
        original.write_bytes(b"owned by the administrator")
        result = self.post(
            "/api/settings/test-paths", token, base_archive_path=str(self.root)
        )
        self.assertTrue(result.json["success"])
        self.assertEqual(original.read_bytes(), b"owned by the administrator")

    def test_log_pages_rotate_and_bound_reads(self):
        self.enroll()
        self.cfg.update_settings({"log_path": str(self.root)})
        f = self.root / "zoom_archival_20241127.log"
        f.write_bytes(b"INFO row\n" * 36000 + b"WARNING done\n")
        f.with_name(f.name + ".1").write_bytes(b"ERROR archived\n")
        page = self.client.get("/api/logs/20241127").json
        self.assertLess(len(page["content"]), 70000)
        self.assertIn("WARNING done", page["content"])
        self.assertIn(1, page["rotations"])
        self.assertGreater(page["older"], 0)
        previous = self.client.get(
            "/api/logs/20241127", query_string={"before": page["older"]}
        ).json
        self.assertNotEqual(previous["older"], page["older"])
        self.assertEqual(
            self.client.get(
                "/api/logs/20241127", query_string={"known": page["version"]}
            ).json["unchanged"],
            True,
        )
        with self.client.get("/api/logs/20241127/download?rotation=1") as download:
            self.assertEqual(download.data, b"ERROR archived\n")

    def test_selected_accounts_reach_worker_and_disabled_rejected(self):
        token = self.enroll()
        accounts = [
            self.cfg.add_account(s, s, s, "fixture-secret")
            for s in ("One", "Two", "Three")
        ]
        self.cfg.toggle_account(accounts[-1]["id"])
        with patch.object(self.service, "run_now", return_value="job-a") as run:
            for ids in ([], [accounts[-1]["id"]], ["missing"]):
                self.assertEqual(
                    self.post("/api/manual-run", token, account_ids=ids).status_code,
                    400,
                )
            run.assert_not_called()
            resp = self.post(
                "/api/manual-run",
                token,
                account_ids=[accounts[1]["id"]],
                date="2024-11-25",
            )
            self.assertEqual(resp.json["job_id"], "job-a")
            self.assertEqual(run.call_args.kwargs["account_ids"], [accounts[1]["id"]])
        with patch.object(
            self.service, "get_status", return_value={"selected_run": None}
        ) as status:
            self.client.get("/api/status?job_id=job-a")
            status.assert_called_once_with(job_id="job-a")

    def test_all_pages_expose_headings_and_navigation(self):
        for path in ("/setup",):
            page = BeautifulSoup(self.client.get(path).data, "html.parser")
            self.assertTrue(page.select_one("main h1"))
            self.assertTrue(page.select_one('[role="alert"]'))
        self.enroll()
        for path in (
            "/",
            "/accounts",
            "/manual-run",
            "/settings",
            "/stats",
            "/logs",
            "/archive",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                page = BeautifulSoup(response.data, "html.parser")
                self.assertTrue(page.select_one("main h1"))
                self.assertTrue(page.select_one('a[aria-current="page"]'))
                self.assertTrue(page.select_one('a[href="#main"]'))

    def test_invalid_settings_preserve_active_schedule(self):
        token = self.enroll()
        old = self.cfg.get_settings()
        for fields in (
            {"run_time": ""},
            {"run_time": "99:99"},
            {"timezone": "Invalid/Zone"},
        ):
            self.assertEqual(
                self.client.put(
                    "/api/settings", json=fields, headers={"X-CSRF-Token": token}
                ).status_code,
                400,
            )
            self.assertEqual(self.cfg.get_settings(), old)

    def test_conflicting_edits_return_409_but_nonoverlapping_updates_merge(self):
        token = self.enroll()
        headers = {"X-CSRF-Token": token}
        account = self.cfg.add_account("West", "sample", "client", "fixture-only")
        url = "/api/accounts/" + account["id"]
        revision = self.client.get(url).json["revision"]
        self.cfg.update_account_last_run(account["id"])
        first = self.client.put(
            url, json={"client_id": "changed", "revision": revision}, headers=headers
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(
            self.client.put(
                url,
                json={"custom_name": "New name", "revision": revision},
                headers=headers,
            ).status_code,
            200,
        )
        conflict = self.client.put(
            url, json={"client_id": "stale", "revision": revision}, headers=headers
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.cfg.get_account(account["id"])["client_id"], "changed")
        original = self.client.get("/api/settings").json["revision"]
        for field, value in (("history_days", 10), ("reconciliation_days", 3)):
            result = self.client.put(
                "/api/settings",
                json={field: value, "revision": original},
                headers=headers,
            )
            self.assertEqual(result.status_code, 200)
        self.assertEqual(
            self.client.put(
                "/api/settings",
                json={"history_days": 20, "revision": original},
                headers=headers,
            ).status_code,
            409,
        )

    def test_session_lifetime_multiple_tabs_and_csrf_reauthentication(self):
        now = time.time()
        with patch("itsdangerous.timed.time.time", return_value=now):
            initial = self.token("/setup")
            self.assertEqual(
                self.post(
                    "/api/setup", initial, password=self.password, setup_code=self.owner
                ).status_code,
                200,
            )
            tab_a = self.token("/settings")
            tab_b = self.token("/accounts")
        with patch("itsdangerous.timed.time.time", return_value=now + 3700):
            for token in (tab_a, tab_b, tab_a):
                self.assertTrue(
                    self.post(
                        "/api/settings/test-paths", token, log_path=str(self.root)
                    ).json["success"]
                )
        with patch("itsdangerous.timed.time.time", return_value=now + 13 * 3600):
            self.assertEqual(self.client.get("/api/status").status_code, 401)
            self.assertEqual(
                self.post("/api/login", tab_b, password=self.password).json["code"],
                "csrf",
            )
            fresh = self.token("/login")
            self.assertEqual(
                self.post("/api/login", fresh, password=self.password).status_code, 200
            )
            renewed = self.client.get("/api/csrf").json["token"]
            self.assertNotEqual(renewed, tab_a)
            self.assertEqual(
                self.post(
                    "/api/settings/test-paths", tab_b, log_path=str(self.root)
                ).status_code,
                403,
            )
            self.assertEqual(self.post("/logout", renewed).status_code, 302)

    def test_json_fields_scope_test_and_concurrent_name_conflict(self):
        token = self.enroll()
        headers = {"X-CSRF-Token": token}
        for fields in (["invalid"], "invalid", 17, {}):
            resp = self.client.put("/api/settings", json=fields, headers=headers)
            self.assertEqual(resp.status_code, 400)
        acct = self.cfg.add_account(
            "East",
            "test",
            "test",
            "fixture-only",
            host_mode="selected",
            host_ids=["A", "B"],
        )
        url = "/api/accounts/" + acct["id"]
        with patch("app.ZoomClient") as cls:
            client = cls.return_value
            client.test_connection.return_value = {
                "authenticated": True,
                "hosts_checked": 1,
                "discovery": "incomplete",
                "errors": ["Missing recording scope for one host."],
            }
            result = self.post(url + "/test", token)
            self.assertFalse(result.json["success"])
            self.assertTrue(result.json["authenticated"])
            client.test_connection.assert_called_once_with(
                host_mode="selected", host_ids=["A", "B"]
            )
            client.close.assert_called_once()
        account2 = self.cfg.add_account("West", "test2", "test2", "fixture-only")
        resp = self.client.put(
            "/api/accounts/" + account2["id"],
            json={"custom_name": " EAST "},
            headers=headers,
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(self.cfg.get_account(account2["id"])["custom_name"], "West")

    def test_filters_match_monthly_and_meeting_exports_on_final_day(self):
        self.enroll()
        stats = self.app.extensions["stats_manager"]
        for owner in ("one", "two"):
            stats.record_meeting_data(
                {
                    "uuid": "m",
                    "topic": owner,
                    "duration": 30,
                    "start_time": "2024-02-29T23:59:59.999Z",
                    "recording_files": [
                        {"id": "f", "file_type": "M4A", "file_size": 10}
                    ],
                },
                owner,
            )
        query = {"from": "2024-02-29", "to": "2024-02-29", "account_id": "two"}
        meetings = self.client.get("/api/stats/meetings", query_string=query).json
        self.assertEqual([r["account_id"] for r in meetings], ["two"])
        rollup = self.client.get(
            "/api/stats/export",
            query_string={**query, "type": "rollup", "format": "json"},
        ).json
        csv_rows = list(
            csv.reader(
                io.StringIO(
                    self.client.get(
                        "/api/stats/export",
                        query_string={**query, "type": "rollup", "format": "csv"},
                    ).text
                )
            )
        )
        self.assertEqual(rollup[0]["month"], "2024-02")
        self.assertEqual(csv_rows[1][0], rollup[0]["month"])
        self.assertEqual(csv_rows[1][1], str(rollup[0]["meetings"]))
        self.assertEqual(
            self.client.get(
                "/api/stats/export", query_string={**query, "to": "invalid"}
            ).status_code,
            400,
        )

    def test_aged_retention_applied_after_shortening(self):
        token = self.enroll()
        stats = self.app.extensions["stats_manager"]
        with patch.object(stats, "purge_participants") as purge:
            resp = self.client.put(
                "/api/settings",
                json={"participant_retention_days": 10},
                headers={"X-CSRF-Token": token},
            )
            self.assertEqual(resp.status_code, 200)
            purge.assert_called_once_with(10)

    def test_nondefault_session_keys_isolate_installations(self):
        other = self.root / "another"
        other.mkdir()
        app_a = create_app(config_path=other / "a.json", db_path=other / "db")
        separate = self.root / "separate"
        separate.mkdir()
        app_b = create_app(config_path=separate / "b.json", db_path=separate / "db")
        self.assertNotEqual(app_a.secret_key, app_b.secret_key)
