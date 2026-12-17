"""Rehearse an offline two-image upgrade and rollback on an isolated Linux Docker host."""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile


PREVIOUS = "4693cf4182b7492ad8220027fe5ee66d330237c8"
DEPLOYED = "0491d0c2770f05a634f7cd118529e982c0d6b520"
SERVICE = "zoom-capture"
MODULES = (
    "app archive_store config_manager container_runtime discovery_state docker_snapshot "
    "dropbox_api dropbox_archive dropbox_dashboard file_manager log_storage runtime_check "
    "runtime_secrets scheduler service state_backup stats_collector stats_manager "
    "worker_runtime zoom_api zoom_transport"
).split()
TEMPLATES = (
    "_dropbox_report _job_status accounts archive base dashboard dropbox login logs manual_run settings setup stats"
).split()
JAVASCRIPT = "accounts app auth dropbox jobs logs settings stats".split()


def prepare_previous(context, deployed_tag):
    """Export only reviewed application assets from the trusted immutable Git object."""
    files = [*(n + ".py" for n in MODULES), *("templates/" + n + ".html" for n in TEMPLATES),
             *("static/js/" + n + ".js" for n in JAVASCRIPT), "static/css/style.css", "requirements-wheels.txt"]
    for name in files:
        target = context / "app" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # Image admission inventories the native FFmpeg build. The older adapter
        # queried package names for Debian's FFmpeg, which this runtime does not ship.
        source = DEPLOYED if name == "container_runtime.py" else PREVIOUS
        content = subprocess.check_output(["git", "show", source + ":" + name])
        target.write_bytes(content)
    previous_lock = (context / "app/requirements-wheels.txt").read_text().splitlines()
    deployed_lock = subprocess.check_output(["git", "show", DEPLOYED + ":requirements-wheels.txt"], text=True)
    if previous_lock != deployed_lock.splitlines():
        raise RuntimeError("Requalify the previous image's dependencies before reusing this native base.")
    # /app is image-owned. Replacing the directory also excludes modules introduced by the candidate.
    (context / "Dockerfile").write_text(
        f"FROM {deployed_tag}\nUSER root\nRUN find /app -mindepth 1 -delete\nCOPY app/ /app/\n"
        f"ENV ZOOM_CAPTURE_REVISION={PREVIOUS}\nLABEL org.opencontainers.image.revision={PREVIOUS}\n"
        "USER 10001:10001\n", encoding="utf-8")


def image_probe(mode, state=Path("/data/state"), root=Path("/data/archive"), expected_source=None):
    """Runs inside the selected image. Only comparison evidence goes back to the host."""
    from contextlib import closing
    from datetime import date
    import sqlite3
    from unittest.mock import patch

    from archive_store import ArchiveStore
    from cryptography import __version__ as pyca_version
    from cryptography.hazmat.backends.openssl.backend import backend
    from config_manager import ConfigManager
    from dropbox_archive import DropboxArchive
    from worker_runtime import RunLedger

    config = ConfigManager(state / "config.json")
    dbpath = state / "zoom_capture.db"
    expected = ("50.0.2", "4.0.3") if os.environ["ZOOM_CAPTURE_REVISION"] in (PREVIOUS, DEPLOYED) else ("51.0.0", "4.1.1")
    assert (pyca_version, backend.openssl_version_text().split()[1]) == expected
    with patch("requests.sessions.Session.send", side_effect=AssertionError("External requests disabled")):
        store = ArchiveStore(dbpath)
        if mode == "seed":
            config.update_dropbox({"enabled": True, "root": "/Test recordings", "app_key": "upgrade-test",
                                   "account_id": "synthetic-dropbox", "refresh_token": secrets.token_urlsafe(48)},
                                  revision=config.get_dropbox()["revision"])
            DropboxArchive(config, RunLedger(dbpath), store).enqueue(config.get_dropbox(), store._root_name(root))
        if mode == "post-upgrade":
            original, = root.rglob("*.m4a")
            payload = original.read_bytes()
            store.capture(config.get_accounts()[0]["id"], "fixture-host", "after-upgrade",
                          "synthetic-segment", root, "Fixture", date(2025, 1, 16), "After upgrade",
                          len(payload), lambda stage: stage.write_bytes(payload))
            assert len(list(root.rglob("*.m4a"))) == 2
            return
        grant = config.get_dropbox(secrets=True)["refresh_token"]
        account, = config.get_accounts()
        assert grant and grant not in config.config_path.read_text()
        original, = root.rglob("*.m4a")
        file_hash = hashlib.sha256(original.read_bytes()).hexdigest()
        if expected_source:
            assert hashlib.sha256(expected_source.read_bytes()).hexdigest() == file_hash
        with closing(sqlite3.connect(dbpath.as_uri() + "?mode=ro", uri=True)) as db:
            row, = db.execute("SELECT object_key,size,sha256 FROM archive_objects WHERE status='verified'").fetchall()
            assert row[1:] == (original.stat().st_size, file_hash)
            queued, = db.execute("SELECT object_key,bytes,sha256 FROM dropbox_jobs").fetchall()
            assert queued == row
            history = db.execute("SELECT job_id,result FROM worker_runs WHERE state!='running' ORDER BY job_id").fetchall()
            assert history
            upgraded_schema = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='dropbox_unknown'").fetchone())
        # Synthetic high-entropy credentials and recording evidence stay out of the displayed CI log.
        private_inputs = [grant, account["client_secret"], file_hash, row, history, config.load()["installation_id"]]
        private_inputs.append(config.get_auth()["password_hash"])
        for key in sorted((state / ".zoom-capture-secrets").glob("*.key")):
            private_inputs.append((key.name, key.read_bytes().hex()))
        digest = hashlib.sha256(json.dumps(private_inputs).encode()).hexdigest()
        print(json.dumps({"witness": digest, "upgraded_schema": upgraded_schema,
                          "revision": os.environ["ZOOM_CAPTURE_REVISION"]}))


def run_rehearsal(previous, deployed_tag, candidate_tag):
    from contextlib import ExitStack
    from encrypted_backup import recovered_backup
    from http.cookiejar import CookieJar
    from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler

    from qualification import command, directory, http, until

    revision = command("git", "rev-parse", "HEAD").stdout.strip()
    if not re.fullmatch(r"[a-f0-9]{40}", revision) or revision == previous:
        raise RuntimeError("The rehearsal needs a distinct candidate commit.")
    suffix = secrets.token_hex(5)
    current_tag = f"zoom-capture:upgrade-{revision[:12]}-{suffix}"
    previous_tag = f"zoom-capture:rollback-{previous[:12]}-{suffix}"
    command("docker", "tag", candidate_tag, current_tag)
    os.environ.update(COMPOSE_PROJECT_NAME="zc-upgrade-" + suffix,
                      ZOOM_CAPTURE_GATEWAY="172.30.249.1", ZOOM_CAPTURE_SUBNET="172.30.249.0/28")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        os.environ["ZOOM_CAPTURE_HOST_PORT"] = str(sock.getsockname()[1])
    work = Path(command("sudo", "mktemp", "-d", "/srv/zc-upgrade-XXXXXXXX").stdout.strip())
    if work.parent != Path("/srv") or not re.fullmatch(r"zc-upgrade-[A-Za-z0-9]{8}", work.name):
        raise RuntimeError("Unexpected temporary installation root.")
    live, restored, backups = work / "live", work / "rollback", work / "backups"
    script = Path(__file__).read_bytes()

    def compose(*args, fixture=False):
        files = ["-f", "compose.yaml"] + (["-f", "tests/container/compose.test.yaml"] if fixture else [])
        return command("docker", "compose", *files, *args)

    def serve(image, root, *, fixture=False):
        os.environ.update(ZOOM_CAPTURE_DATA_ROOT=str(root), ZOOM_CAPTURE_IMAGE=image,
                          ZOOM_CAPTURE_COMMAND="serve" if fixture else "serve-paused")
        compose("up", "-d", "--no-build", "--force-recreate", "--wait", "--wait-timeout", "120", fixture=fixture)
        container = compose("ps", "-q", SERVICE).stdout.strip()
        actual = command("docker", "inspect", "--format", "{{.Image}}", container).stdout.strip()
        expected = command("docker", "image", "inspect", "--format", "{{.Id}}", image).stdout.strip()
        assert actual == expected

    def probe(mode):
        result = subprocess.run(["docker", "compose", "-f", "compose.yaml", "exec", "-T", SERVICE, "python", "-", mode],
                                input=script, stdout=subprocess.PIPE, check=True, timeout=60)
        return json.loads(result.stdout) if mode != "post-upgrade" else None

    def snapshot(mode, digest=None, *, volume=None):
        mount = str(volume or backups) + ":/backup" + ("" if mode == "create" else ":ro")
        args = ["run", "--rm", "--no-deps", "-T", "-v", mount, "--entrypoint", "python",
                SERVICE, "docker_snapshot.py", mode, "/backup/before-upgrade"]
        if digest:
            args += ["--digest", digest]
        return compose(*args).stdout.strip()

    def new_browser():
        return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    media = ExitStack()
    try:
        if previous == DEPLOYED:
            command("docker", "tag", deployed_tag, previous_tag)
        else:
            with tempfile.TemporaryDirectory() as context:
                prepare_previous(Path(context), deployed_tag)
                subprocess.run(["docker", "build", "--network", "none", "--pull=false", "-t", previous_tag, context],
                               check=True, timeout=300)
        for target in (live, restored):
            command("sudo", "sh", "docker/prepare-storage.sh", str(target))
        directory(backups)
        serve(previous_tag, live, fixture=True)
        browser = new_browser()
        code = compose("exec", "-T", SERVICE, "python", "service.py", "setup-code").stdout.strip()
        password = secrets.token_urlsafe(32)
        http(browser, "/api/setup", {"password": password, "setup_code": code}, http(browser, "/api/csrf")["token"])
        token = http(browser, "/api/csrf")["token"]
        account = http(browser, "/api/accounts", {"custom_name": "Fixture", "account_id": "tenant",
                       "client_id": "synthetic", "client_secret": secrets.token_urlsafe(32),
                       "host_mode": "selected", "host_ids": ["fixture-host"]}, token, 201)["id"]
        job = http(browser, "/api/manual-run", {"date": "2025-01-15", "account_ids": [account]}, token, 202)["job_id"]
        until(lambda: http(browser, "/api/status?job_id=" + job)["selected_run"]["state"] != "running",
              "Previous image recording job")
        before = probe("seed")
        assert before["revision"] == previous and before["upgraded_schema"] == (previous == DEPLOYED)
        compose("stop")
        # This older snapshot format requires a closed SQLite main database.
        # Quiesce it under the same ownership locks without changing its schema.
        compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", SERVICE, "-c",
                "from container_runtime import own_storage, STATE\n"
                "from contextlib import closing\nimport sqlite3\n"
                "with own_storage(STATE), closing(sqlite3.connect(STATE/'zoom_capture.db')) as db:\n"
                " assert db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0] == 0")
        if previous == DEPLOYED:
            backups, digest = media.enter_context(recovered_backup(work, snapshot))
        else:
            digest = snapshot("create")
        assert re.fullmatch("[a-f0-9]{64}", digest)
        snapshot("verify", digest)

        def check(candidate, schema):
            fresh = new_browser()
            http(fresh, "/api/login", {"password": password}, http(fresh, "/api/csrf")["token"])
            status = http(fresh, "/api/status?job_id=" + job)
            assert not status["scheduler_active"] and status["selected_run"]["job_id"] == job
            assert http(fresh, "/api/accounts")[0]["id"] == account
            if candidate == revision:
                setup = http(fresh, "/getting-started")
                for evidence in (b"1 of 1 enabled accounts have recording hosts selected",
                                 b"A manual single-date download is recorded", b"1 verified local recording",
                                 b"Grant saved", b"Operator review required", b"Offline inspection"):
                    assert evidence in setup, "Upgraded setup checklist missed existing local evidence"
            assert probe("inspect") == {"witness": before["witness"], "upgraded_schema": schema, "revision": candidate}
            compose("exec", "-T", SERVICE, "python", "service.py", "check-config")

        serve(current_tag, live)
        check(revision, True)
        probe("post-upgrade")
        compose("stop")
        os.environ.update(ZOOM_CAPTURE_IMAGE=previous_tag, ZOOM_CAPTURE_DATA_ROOT=str(restored))
        snapshot("restore", digest)
        serve(previous_tag, restored)
        check(previous, previous == DEPLOYED)
        command("docker", "run", "--rm", "--network", "none", "--read-only",
                "-v", str(live / "archive") + ":/saved:ro", "--entrypoint", "python", current_tag,
                "-c", "from pathlib import Path; import hashlib; files=list(Path('/saved').rglob('*.m4a')); "
                      "assert len(files)==2 and len({hashlib.sha256(p.read_bytes()).digest() for p in files})==1")
        print("Passed old-image enrollment and backup, paused candidate upgrade, and old-image rollback "
              "on fresh storage. History, credentials, verified media, queue, and post-upgrade bytes matched.")
    finally:
        # These paths and unique tags were generated solely for this runner's disposable fixture.
        media.close()
        if os.environ.get("ZOOM_CAPTURE_DATA_ROOT") in {str(live), str(restored)}:
            compose("down", "--timeout", "3")
        command("docker", "image", "rm", previous_tag, current_tag, check=False)
        command("sudo", "rm", "-rf", "--", str(work))


if __name__ == "__main__":
    if sys.argv[1:]:
        if sys.argv[1:] not in (["seed"], ["inspect"], ["post-upgrade"]):
            raise SystemExit("Unrecognized qualification operation.")
        image_probe(sys.argv[1], expected_source=Path("/tmp/fixture.m4a") if sys.argv[1] == "seed" else None)
    else:
        candidate_tag = os.environ["ZOOM_CAPTURE_IMAGE"]
        deployed_tag = "zoom-capture:deployed-" + secrets.token_hex(5)
        with tempfile.TemporaryFile() as source:
            subprocess.run(["git", "archive", DEPLOYED], stdout=source, check=True)
            source.seek(0)
            subprocess.run(["docker", "build", "--build-arg", "VCS_REF=" + DEPLOYED,
                            "-t", deployed_tag, "-"], stdin=source, check=True, timeout=1200)
        try:
            for previous in (PREVIOUS, DEPLOYED):
                run_rehearsal(previous, deployed_tag, candidate_tag)
        finally:
            subprocess.run(["docker", "image", "rm", deployed_tag], check=True)
