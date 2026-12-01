"""Run on a disposable Linux Docker host with sudo, from the repository root."""
import hashlib
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import pty
import secrets
import select
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

SERVICE = "zoom-capture"
FIXTURE = ["-f", "compose.yaml", "-f", "tests/container/compose.test.yaml"]


def command(*args, check=True):
    try:
        result = subprocess.run(args, text=True, stdout=subprocess.PIPE, timeout=210)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{args[0]} timed out in the isolated qualification fixture") from None
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} exited with status {result.returncode} in the qualification fixture")
    return result


def compose(*args, check=True):
    return command("docker", "compose", *FIXTURE, *args, check=check)


def inside(*args, check=True):
    return compose("exec", "-T", SERVICE, *args, check=check)


def until(ready, label, timeout=100):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if ready():
            return
        time.sleep(.5)
    raise RuntimeError(label + " timed out")


def up():
    compose("up", "-d", "--no-build", "--force-recreate", "--wait", "--wait-timeout", "120")


def verify_confinement():
    """Inspect the running production service before adding the qualification fixture mount."""
    args = ["docker", "compose", "-f", "compose.yaml"]
    cid = command(*args, "ps", "-q", SERVICE).stdout.strip()
    container, = json.loads(command("docker", "inspect", cid).stdout)
    host = container["HostConfig"]
    assert container["Config"]["User"] == "10001:10001" and host["ReadonlyRootfs"]
    assert host["Init"] and not host["Privileged"] and host["PidsLimit"] == 512
    assert not host["Devices"] and not host["DeviceRequests"] and not host["CapAdd"]
    assert host["CapDrop"] == ["ALL"] and host["NetworkMode"] != "host"
    assert not host["PidMode"] and host["IpcMode"] != "host"
    assert host["RestartPolicy"]["Name"] == "unless-stopped"
    assert container["Config"]["StopTimeout"] == 300
    expected = {"/data/" + name: str(Path(os.environ["ZOOM_CAPTURE_DATA_ROOT"]) / name)
                for name in ("state", "archive", "logs")}
    binds = {m["Destination"]: m["Source"] for m in container["Mounts"]
             if m["Type"] == "bind" and m["RW"] and m["Propagation"] == "rprivate"}
    assert binds == expected
    assert all(m["Destination"] in {*expected, "/tmp"} for m in container["Mounts"])
    assert {"rw", "nodev", "noexec", "nosuid"} <= set(host["Tmpfs"]["/tmp"].split(","))
    assert container["NetworkSettings"]["Ports"] == {"5000/tcp": [
        {"HostIp": "127.0.0.1", "HostPort": os.environ["ZOOM_CAPTURE_HOST_PORT"]}]}
    probe = ("import json,resource; from pathlib import Path; "
             "s = dict(line.split(':',1) for line in Path('/proc/1/status').read_text().splitlines()); "
             "print(json.dumps([s['CapBnd'].strip(), s['NoNewPrivs'].strip(), s['Seccomp'].strip(), "
             "resource.getrlimit(resource.RLIMIT_CORE)]))")
    bounds, no_new_privs, seccomp, core = json.loads(command(*args, "exec", "-T", SERVICE,
                                                            "python", "-c", probe).stdout)
    assert int(bounds, 16) == 0 and no_new_privs == "1" and seccomp == "2" and core == [0, 0]
    security = json.loads(command("docker", "info", "--format", "{{json .SecurityOptions}}").stdout)
    if any("apparmor" in option for option in security):
        assert container["AppArmorProfile"] == "docker-default"
    print("Validated running service mounts, loopback port, seccomp, capabilities and process limits.")


def http(opener, route, fields=None, token=None, status=200, headers=None):
    hdr = dict(headers or {})
    if token:
        hdr["X-CSRF-Token"] = token
    if fields is not None:
        hdr["Content-Type"] = "application/json"
    req = Request("http://127.0.0.1:" + os.environ["ZOOM_CAPTURE_HOST_PORT"] + route,
                  data=json.dumps(fields).encode() if fields is not None else None, headers=hdr)
    try:
        reply = opener.open(req, timeout=20)
    except HTTPError as error:
        reply = error
    with reply:
        if reply.status != status:
            raise AssertionError(f"{route} returned {reply.status}, expected {status}")
        return json.load(reply) if reply.headers.get_content_type() == "application/json" else reply.read()


def directory(path):
    command("sudo", "install", "-d", "-m", "0700", "-o", "10001", "-g", "10001", str(path))


def reset_in_terminal(password):
    """Drive the normal interactive Compose command without putting its input in argv or logs."""
    master, slave = pty.openpty()
    args = ["docker", "compose", *FIXTURE, "run", "--rm", "--no-deps", "--entrypoint", "python",
            SERVICE, "service.py", "reset-owner-password"]
    try:
        with subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave) as process:
            output = bytearray()
            end = time.monotonic() + 60
            try:
                for prompt in (b"characters, input hidden): ", b"passphrase (input hidden): ",
                               b"Existing dashboard sessions have expired."):
                    while prompt not in output:
                        if time.monotonic() >= end:
                            raise AssertionError("Interactive owner reset did not complete its expected prompts.")
                        if select.select([master], [], [], 0.5)[0]:
                            output.extend(os.read(master, 8192))
                        elif process.poll() is not None:
                            raise AssertionError("Interactive owner reset exited before completing its prompts.")
                    if prompt.endswith(b": "):
                        os.write(master, password.encode() + b"\n")
                if process.wait(timeout=20) or password.encode() in output:
                    raise AssertionError("Interactive owner reset failed or echoed private input.")
            finally:
                if process.poll() is None:
                    process.terminate()
    finally:
        os.close(slave)
        os.close(master)


def exercise(work):
    live, restore, backups = work / "installation", work / "restored", work / "backups"
    os.environ["ZOOM_CAPTURE_DATA_ROOT"] = str(live)
    os.environ["COMPOSE_PROJECT_NAME"] = "zc-qualification-" + secrets.token_hex(5)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        os.environ["ZOOM_CAPTURE_HOST_PORT"] = str(sock.getsockname()[1])
    for root in (live, restore):
        command("sudo", "sh", "docker/prepare-storage.sh", str(root))
    directory(backups)
    def backup(mode, digest=None):
        args = ["run", "--rm", "--no-deps", "-v", str(backups) + ":/backup" +
                (":ro" if mode != "create" else ""), "--entrypoint", "python", SERVICE,
                "docker_snapshot.py", mode, "/backup/test"]
        if digest:
            args.extend(["--digest", digest])
        return compose(*args).stdout.strip()

    def new_browser():
        return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    browser = new_browser()
    password, credential = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    try:
        command("docker", "compose", "-f", "compose.yaml", "up", "-d", "--no-build", "--wait")
        verify_confinement()
        print(command("bash", "tests/container/private_ingress.sh").stdout.strip())
        command("docker", "compose", "-f", "compose.yaml", "exec", "-T", SERVICE,
                "python", "container_runtime.py", "health")
        up()
        http(browser, "/api/status", status=401)
        code = inside("python", "service.py", "setup-code").stdout.strip()
        csrf = http(browser, "/api/csrf")["token"]
        http(browser, "/api/setup", {"password": password, "setup_code": code}, status=403)
        http(browser, "/api/setup", {"password": password, "setup_code": code}, csrf)
        assert http(browser, "/api/status")["scheduler_state"] == "Paused"
        token = http(browser, "/api/csrf")["token"]
        account = http(browser, "/api/accounts", dict(custom_name="Synthetic", account_id="tenant",
                       client_id="fixture", client_secret=credential, host_mode="selected",
                       host_ids=["host"]), token, 201)["id"]
        assert credential not in inside("cat", "/data/state/config.json").stdout
        keys = inside("sha256sum", "/data/state/.zoom-capture-secrets/credentials.key",
                      "/data/state/.zoom-capture-secrets/session.key").stdout
        assert inside("python", "service.py", "setup-code", check=False).returncode
        assert inside("python", "service.py", "reset-owner-password", check=False).returncode
        assert compose("run", "--rm", "--no-deps", "--entrypoint", "python", SERVICE,
                       "service.py", "serve", check=False).returncode != 0
        compose("restart", SERVICE)
        compose("up", "-d", "--wait", "--no-build")
        assert http(browser, "/api/accounts")[0]["id"] == account
        inside("touch", "/data/state/arm-fixture")
        job = http(browser, "/api/manual-run", {"date":"2025-01-15", "account_ids":[account]},
                   token, 202)["job_id"]
        until(lambda: inside("test", "-f", "/data/state/reached-fixture", check=False).returncode == 0,
              "archival validation boundary")
        source_hash = inside("sha256sum", "/tmp/fixture.m4a").stdout.split()[0]
        inside("touch", "/data/state/offline-fixture")
        compose("kill", "-s", "SIGKILL", SERVICE)
        up()
        inside("python", "service.py", "recover-archive")
        def recording_digest():
            return inside("python", "-c", "from pathlib import Path; import hashlib; p, = Path('/data/archive').rglob('*.m4a'); print(hashlib.file_digest(p.open('rb'), 'sha256').hexdigest())").stdout.strip()
        assert recording_digest() == source_hash
        assert keys == inside("sha256sum", "/data/state/.zoom-capture-secrets/credentials.key",
                              "/data/state/.zoom-capture-secrets/session.key").stdout
        assert http(browser, "/api/status?job_id=" + job)["selected_run"]["job_id"] == job
        assert code not in compose("logs", "--no-color").stdout
        inside("python", "/fixture/dropbox_fixture.py", "pending")
        up()
        compose("exec", "-d", SERVICE, "python", "/fixture/dropbox_fixture.py", "interrupt")
        until(lambda: inside("test", "-f", "/tmp/fixture-dropbox-receipt.json", check=False).returncode == 0,
              "Dropbox commit before SQLite receipt")
        remote = inside("cat", "/tmp/fixture-dropbox-receipt.json").stdout
        compose("kill", "-s", "SIGKILL", SERVICE)
        up()
        inside("python", "/fixture/dropbox_fixture.py", "recover", remote)
        compose("stop")
        assert compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "python", SERVICE,
                       "service.py", "reset-owner-password", check=False).returncode
        replacement = secrets.token_urlsafe(32)
        reset_in_terminal(replacement)
        seal = backup("create")
        if len(seal) != hashlib.sha256().digest_size * 2:
            raise AssertionError("Missing snapshot witness")
        backup("verify", seal)
        os.environ["ZOOM_CAPTURE_DATA_ROOT"] = str(restore)
        backup("restore", seal)
        os.environ["ZOOM_CAPTURE_COMMAND"] = "serve-paused"
        up()
        fresh = new_browser()
        http(browser, "/api/status", status=401)
        csrf = http(fresh, "/api/csrf")["token"]
        http(fresh, "/api/login", {"password": password}, csrf, status=401)
        http(fresh, "/api/login", {"password": replacement}, csrf)
        assert http(fresh, "/api/accounts")[0]["id"] == account
        assert http(fresh, "/api/status?job_id=" + job)["selected_run"]["job_id"] == job
        inside("python", "service.py", "check-config")
        inside("python", "service.py", "recover-archive")
        assert recording_digest() == source_hash
        inside("python", "/fixture/dropbox_fixture.py", "restored", remote)
        compose("stop")
        command("sudo", "chmod", "0755", str(restore / "state"))
        assert compose("run", "--rm", "--no-deps", SERVICE, "serve-paused", check=False).returncode
        os.environ["ZOOM_CAPTURE_DATA_ROOT"] = str(work / "absent")
        assert compose("run", "--rm", "--no-deps", SERVICE, "serve", check=False).returncode
        print("Passed enrollment, CSRF, protected accounts, pause, duplicate ownership, restart, "
              "SIGKILL at a validated transfer, offline recovery, witnessed restore and mount failures.")
    finally:
        compose("down", "--timeout", "3", check=False)


if __name__ == "__main__":
    # The installer requires a root-owned parent. Never use a shared /tmp tree for these mounts.
    work = Path(command("sudo", "mktemp", "-d", "/srv/zoom-qualification-XXXXXXXX").stdout.strip())
    exercise(work)
