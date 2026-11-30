"""Disposable operator checks. Run with the reviewed venv and a legacy Python on PATH."""
import hashlib
import io
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import multiprocessing

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from app import create_app
from config_manager import ConfigError, ConfigManager
from service import main as service_command


def snapshot(source, destination):
    with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(destination)) as copy:
        live.backup(copy)


def change_settings(path, barrier, updates):
    manager = ConfigManager(path)
    barrier.wait(timeout=20)
    manager.update_settings(updates)


def clean_environment():
    return {key: value for key, value in os.environ.items()
            if not key.startswith(("ZOOM_", "FLASK_", "PYTHON", "__PYVENV"))}


def legacy_app(code, state, env):
    # Import only. The old network listener and scheduler are under its __main__ guard.
    script = """
import json, os
from app import app, config_manager, stats_manager
client = app.test_client()
client.get('/login')
with client.session_transaction() as session:
    csrf = session.get('csrf_token', '')
login = client.post('/api/login', json={'password':os.environ['FIXTURE_PASSWORD']},
                    headers={'X-CSRF-Token':csrf})
accounts = config_manager.get_accounts()
print(json.dumps([login.status_code, len(accounts), bool(accounts and
    accounts[0]['client_secret']==os.environ['FIXTURE_CREDENTIAL']),
    stats_manager.get_summary()['total_recordings']]))
stats_manager.close()
"""
    run = subprocess.run([sys._base_executable, "-B", "-c", script], cwd=state,
                         env={**env, "PYTHONPATH":str(code)}, capture_output=True, timeout=30)
    if run.returncode:
        raise RuntimeError("Baseline interpreter could not execute the isolated application.")
    return json.loads(run.stdout)


class OperatorRehearsal(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.git_environment = os.environ.copy()
        # Remove app overrides only. Windows discards empty environment entries
        # when a full clear/restore passes through its process environment API.
        for name in list(os.environ):
            if name.startswith(("ZOOM_", "FLASK_")):
                self.addCleanup(os.environ.__setitem__, name, os.environ.pop(name))
        self.enterContext(patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED":"1"}))

    def test_legacy_code_restores_only_from_its_actual_state_location(self):
        copy = self.temp / "baseline-code"
        copy.mkdir()
        # Keep the inherited shell environment intact for Git's command-line config.
        raw = subprocess.check_output(["git", "archive", "--format=zip", "39231d0"], cwd=ROOT,
                                      env=self.git_environment)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for member in z.namelist():
                if member.endswith(".py") or member.startswith(("templates/", "static/")):
                    z.extract(member, copy)
        source, saved, restored = (self.temp / n for n in ("staging", "backup", "restore"))
        for folder in (source, saved, restored):
            folder.mkdir(mode=0o700)
        key = Fernet.generate_key()
        password, credential, salt = (secrets.token_hex(20) for _ in range(3))
        archive = self.temp / "archive"
        archive.mkdir()
        audio = archive / "legacy.m4a"
        subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
                        "sine=duration=0.25","-c:a","aac",str(audio)], check=True)
        digest = hashlib.sha256(audio.read_bytes()).digest()
        settings = {"accounts":[{"id":"A","custom_name":"East","enabled":False,
                    "account_id":"fixture","client_id":"fixture",
                    "client_secret":"enc:"+Fernet(key).encrypt(credential.encode()).decode()}],
                    "auth":{"salt":salt,"password_hash":hashlib.sha256((salt+password).encode()).hexdigest()},
                    "base_archive_path":str(archive),"log_path":str(self.temp/"logs"),
                    "run_time":"04:30","downloaded_recordings":[]}
        (source/"config.json").write_text(json.dumps(settings),encoding="utf-8")
        database = source/"zoom_capture.db"
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript((ROOT/"tests/fixtures/legacy_schema.sql").read_text())
            db.execute("INSERT INTO recordings(id,account_id,meeting_id) VALUES('one','A','first')")
        shutil.copy2(source/"config.json", saved/"config.json")
        snapshot(database, saved/"zoom_capture.db")
        shutil.copy2(audio, saved/audio.name)
        os.environ["ZOOM_CAPTURE_ENCRYPTION_KEY"] = key.decode()
        app = create_app(source/"config.json",database,testing=True)
        client = app.test_client()
        token = client.get("/api/csrf").json["token"]
        self.assertEqual(client.post("/api/login",json={"password":password},
                                     headers={"X-CSRF-Token":token}).status_code,200)
        cfg = app.extensions["config_manager"]
        self.assertEqual(cfg.get_account("A")["client_secret"],credential)
        self.assertFalse(cfg.get_account("A")["enabled"])
        for field in ("run_time","log_path","base_archive_path"):
            self.assertEqual(cfg.get_settings()[field],settings[field])
        self.assertNotEqual(cfg.get_auth()["password_hash"],settings["auth"]["password_hash"])
        self.assertEqual(app.extensions["stats_manager"].get_summary()["total_recordings"],1)
        self.assertEqual(digest,hashlib.sha256(audio.read_bytes()).digest())
        snapshot(saved/"zoom_capture.db", restored/"zoom_capture.db")
        shutil.copy2(saved/"config.json", restored/"config.json")
        with closing(sqlite3.connect(restored/"zoom_capture.db")) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
        env = {**clean_environment(), "PYTHON_DOTENV_DISABLED":"1",
               "ZOOM_CAPTURE_ENCRYPTION_KEY":key.decode(),
               "FIXTURE_PASSWORD":password, "FIXTURE_CREDENTIAL":credential,
               "ZOOM_CAPTURE_STATE_DIR":str(restored)}
        self.assertEqual(legacy_app(copy,restored,env)[1:], [0,False,0])
        shutil.copy2(restored/"config.json",copy/"config.json")
        snapshot(restored/"zoom_capture.db",copy/"zoom_capture.db")
        self.assertEqual(legacy_app(copy,restored,env),[200,1,True,1])
        self.assertEqual(hashlib.sha256((saved/audio.name).read_bytes()).digest(),digest)

    def test_generated_key_restore_and_wrong_key_refusal(self):
        cfg = ConfigManager(self.temp/"config.json")
        value = secrets.token_hex(24)
        account = cfg.add_account("East","fixture","fixture",value)
        before = cfg.config_path.read_bytes()
        path = self.temp/".zoom-capture-secrets"/"credentials.key"
        escrow = path.read_bytes()
        path.unlink()
        with self.assertRaises(ConfigError):
            ConfigManager(cfg.config_path).ensure_config_exists()
        self.assertFalse(path.exists())
        path.write_bytes(Fernet.generate_key())
        path.chmod(0o600)
        with self.assertRaises(ConfigError):
            ConfigManager(cfg.config_path).get_accounts()
        self.assertEqual(cfg.config_path.read_bytes(),before)
        path.write_bytes(escrow)
        self.assertEqual(ConfigManager(cfg.config_path).get_account(account["id"])["client_secret"],value)

    def test_missing_config_is_reported_healthy_on_existing_state(self):
        path, database = self.temp/"config.json", self.temp/"zoom_capture.db"
        app = create_app(path, database, testing=True)
        app.extensions["config_manager"].add_account("East","fixture","fixture",secrets.token_hex(24))
        app.extensions["stats_manager"].record_meeting_data(
            {"uuid":"m","recording_files":[{"id":"f","file_type":"M4A"}]},"fixture")
        path.rename(self.temp/"preserved-config")
        output = io.StringIO()
        with redirect_stdout(output):
            service_command(["--state-dir",str(self.temp),"check-config"])
        self.assertIn("verified",output.getvalue())
        self.assertEqual(ConfigManager(path).get_accounts(),[])
        self.assertEqual(app.extensions["stats_manager"].get_summary()["total_recordings"],1)

    def test_first_service_start_dispatches_copied_enabled_accounts(self):
        path = self.temp/"config.json"
        app = create_app(path,self.temp/"zoom_capture.db",testing=True)
        cfg = app.extensions["config_manager"]
        cfg.add_account("Migrated","fixture","fixture",secrets.token_hex(24))
        folder = self.temp/"media"
        folder.mkdir()
        cfg.update_settings({"run_time":"01:00","timezone":"UTC","base_archive_path":str(folder)})
        clock = datetime(2025,12,1,12,tzinfo=timezone.utc)
        service = app.extensions["scheduler_service"]
        with patch("worker_runtime.now_utc",return_value=clock), patch("scheduler.ZoomClient") as provider:
            try:
                service.start_service()
                service.wait_for_jobs()
                result = service.get_status()["last_run"]
                self.assertEqual(result["kind"],"scheduled")
                provider.return_value.authenticate.assert_called_once()
            finally:
                service.shutdown()

    def test_two_processes_preserve_disjoint_config_edits(self):
        path = self.temp/"config.json"
        cfg = ConfigManager(path)
        cfg.ensure_config_exists()
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        children = [ctx.Process(target=change_settings,args=(path,barrier,updates))
                    for updates in ({"run_time":"03:45"},{"history_days":170})]
        for child in children:
            child.start()
        for child in children:
            child.join(30)
            self.assertEqual(child.exitcode,0)
        self.assertEqual((cfg.get_settings()["run_time"],cfg.get_settings()["history_days"]),
                         ("03:45",170))


if __name__ == "__main__":
    unittest.main(verbosity=2)
