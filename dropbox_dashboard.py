"""Owner-only Dropbox enrollment and archive operations."""

import base64
import hashlib
import re
import secrets
import time
from urllib.parse import urlencode

from flask import Blueprint, abort, current_app, jsonify, render_template, request, session

from config_manager import ConfigError, validate_dropbox_folder
from dropbox_api import SCOPES


dropbox_web = Blueprint("dropbox", __name__)
CLEAR_FLOW = {"oauth_owner": "", "oauth_verifier": "", "oauth_expiry": 0}
TUNNEL_ORIGIN = "http://localhost:5500"
CALLBACK_PATH = "/oauth/dropbox/callback"
CALLBACK_URI = TUNNEL_ORIGIN + CALLBACK_PATH


def config():
    return current_app.extensions["config_manager"]


def archive():
    return current_app.extensions["scheduler_service"].dropbox


def fields():
    return request.get_json(silent=True) if request.is_json else request.form


def session_binding(mode, state):
    # Only the digest of the state is persisted, bound to this login and flow.
    return hashlib.sha256(f"dropbox:{mode}:{session['login_id']}:{state}".encode()).hexdigest()


def browser_origin():
    return request.host_url == TUNNEL_ORIGIN + "/"


def verify_account(stored, received):
    if not received or (stored["account_id"] and stored["account_id"] != received):
        raise ConfigError("Reconnect the original Dropbox account. The archive belongs to a different account.")


@dropbox_web.get("/dropbox")
def page():
    page_number = max(1, min(request.args.get("page", 1, type=int), 10_000_000))
    return render_template("dropbox.html", dropbox=config().get_dropbox(), callback_uri=CALLBACK_URI,
                           tunnel_origin=TUNNEL_ORIGIN, browser_origin=browser_origin(),
                           report=archive().status(offset=(page_number - 1) * 100), page_number=page_number)


@dropbox_web.get(CALLBACK_PATH)
def callback():
    if not browser_origin():
        abort(400)
    # Cross-site navigation can omit the Strict session cookie. Do not generate
    # a new anonymous CSRF/session cookie here and overwrite the owner's login.
    # This fixed page reads no config or callback parameters. Its same-origin
    # script removes the query and completes through the protected POST route.
    return current_app.jinja_env.get_template("dropbox_return.html").render()


@dropbox_web.get("/api/dropbox/status")
def status():
    page_number = max(1, min(request.args.get("page", 1, type=int), 10_000_000))
    report = archive().status(offset=(page_number - 1) * 100)
    return jsonify(report=render_template("_dropbox_report.html", report=report, page_number=page_number),
                   pending_bytes=report["pending_bytes"], counts=report["counts"])


@dropbox_web.post("/api/dropbox/authorization")
def authorization():
    data = fields()
    mode = data.get("mode", "manual")
    if mode not in ("browser", "manual") or "redirect_uri" in data:
        raise ConfigError("Choose a Dropbox connection method on the Dropbox page.")
    if mode == "browser" and not browser_origin():
        raise ConfigError("Sign in at http://localhost:5500 through your SSH tunnel and start again.")
    key = data.get("app_key", "")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{5,128}", key):
        raise ConfigError("Enter the app key from your Dropbox app settings.")
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32) if mode == "browser" else ""
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    saved = config().update_dropbox({
        "app_key": key, "oauth_verifier": verifier, "oauth_owner": session_binding(mode, state),
        "oauth_expiry": int(time.time()) + 600,
    }, revision=data.get("revision"))
    params = {
        "client_id": key, "response_type": "code", "token_access_type": "offline",
        "code_challenge_method": "S256", "code_challenge": challenge, "scope": SCOPES, "force_reapprove": "true",
    }
    if mode == "browser":
        params.update(state=state, redirect_uri=CALLBACK_URI)
    url = "https://www.dropbox.com/oauth2/authorize?" + urlencode(params)
    return jsonify(revision=saved["revision"], authorization_url=url)


@dropbox_web.post("/api/dropbox/connect")
def connect():
    from dropbox_api import DropboxClient, DropboxError

    data = fields()
    stored = config().get_dropbox(secrets=True)
    mode = data.get("mode", "manual")
    if mode not in ("browser", "manual") or "redirect_uri" in data:
        raise ConfigError("Start a new connection from the Dropbox page.")
    state = data.get("state", "")
    if mode == "browser" and (not browser_origin() or not isinstance(state, str)
                              or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", state)
                              or set(data) - {"mode", "state", "code", "error"}):
        raise ConfigError("This Dropbox return could not be matched. Start a new connection through the tunnel.")
    if mode == "manual" and (state or stored["revision"] != data.get("revision")):
        raise ConfigError("Dropbox settings changed. Prepare a new authorization.")
    if (not stored["oauth_verifier"] or stored["oauth_expiry"] <= time.time()
            or not secrets.compare_digest(stored["oauth_owner"], session_binding(mode, state))):
        raise ConfigError("Prepare a new Dropbox authorization in this signed-in session.")
    code = data.get("code", "")
    valid_code = isinstance(code, str) and re.fullmatch(r"[!-~]{1,2048}", code.strip())
    if mode == "manual" and not valid_code:
        raise ConfigError("Enter the one-time authorization code from Dropbox.")
    # Claim the verifier before exchanging the single-use code. A disconnect or
    # fresh authorization during the network request invalidates its final save.
    owner = hashlib.sha256(session["login_id"].encode()).hexdigest()
    claimed = config().update_dropbox(CLEAR_FLOW, revision=stored["revision"], owner_session=owner)
    if "error" in data:
        if mode == "browser" and data.get("error") == "access_denied" and "code" not in data:
            raise ConfigError("Dropbox authorization was declined. Return to Dropbox settings to try again.")
        raise ConfigError("Dropbox could not complete authorization. Review the app registration and start again.")
    if not valid_code:
        raise ConfigError("A valid one-time code is required. Start a new Dropbox authorization.")
    try:
        grant = DropboxClient.exchange_code(stored["app_key"], code.strip(), stored["oauth_verifier"],
                                            redirect_uri=CALLBACK_URI if mode == "browser" else None)
    except DropboxError as exc:
        raise ConfigError(f"{exc} Reload this page and prepare a new authorization.") from None
    verify_account(stored, grant.get("account_id"))
    if not grant.get("refresh_token"):
        raise ConfigError("Dropbox did not issue an offline grant. Prepare a new authorization.")
    saved = config().update_dropbox({
        "account_id": grant["account_id"], "refresh_token": grant["refresh_token"],
    }, revision=claimed["revision"], owner_session=owner)
    return jsonify(revision=saved["revision"], account_id=saved["account_id"],
                   message="Dropbox connected. Review the account and test the destination in Dropbox settings.")


@dropbox_web.post("/api/dropbox/disconnect")
def disconnect():
    saved = config().update_dropbox({
        **CLEAR_FLOW, "enabled": False, "refresh_token": "", "retention": "keep",
        "delete_authorized": False,
    }, revision=fields().get("revision"))
    return jsonify(revision=saved["revision"], message="Disconnected. Local recordings, queue entries and receipts were retained.")


def inspect_folder(stored, root, write=False):
    from dropbox_api import DropboxClient, DropboxError

    if not stored["connected"]:
        raise ConfigError("Connect the original Dropbox account first.")
    client = DropboxClient(stored["app_key"], stored["refresh_token"])
    try:
        info = client.check(root, write=False)
        verify_account(stored, info.get("account_id"))
        if write:
            client.check(root, write=True)
    except DropboxError as exc:
        raise ConfigError(str(exc)) from None
    finally:
        client.close()
    archive().connection_checked()
    return info


@dropbox_web.post("/api/dropbox/test")
def test_connection():
    data = fields()
    root = validate_dropbox_folder(data.get("root", ""))
    write = data.get("write") is True
    info = inspect_folder(config().get_dropbox(secrets=True), root, write)
    msg = "Verified write access. The test file is in the destination folder." if write else "Account and destination are accessible."
    return jsonify(message=msg, account_id=info.get("account_id"), verified_email=info.get("verified_email"),
                   destination=root or "App access root",
                   used=info.get("used"), allocated=info.get("allocated"))


@dropbox_web.post("/api/dropbox/settings")
def settings():
    data = fields()
    root = validate_dropbox_folder(data.get("root", ""))
    retention = data.get("retention")
    destructive = retention in ("immediate", "days")
    if destructive and data.get("delete_authorized") is not True:
        raise ConfigError("Authorize automatic local deletion before selecting this retention policy.")
    days = data.get("retention_days")
    if type(days) is not int or not 1 <= days <= 3650:
        raise ConfigError("Enter a retention period between 1 and 3650 days.")
    enabled = data.get("enabled")
    if type(enabled) is not bool or retention not in ("keep", "disabled", "days", "immediate"):
        raise ConfigError("Choose a supported Dropbox upload and retention policy.")
    stored = config().get_dropbox(secrets=True)
    if stored["revision"] != data.get("revision"):
        raise ConfigError("Dropbox settings changed. Reload the page before saving.")
    if enabled and (not stored["enabled"] or root != stored["root"]):
        if current_app.config["OFFLINE_INSPECTION"]:
            return jsonify(error="Offline inspection is active. Restart with serve before enabling Dropbox."), 409
        inspect_folder(stored, root)
    saved = config().update_dropbox({
        "enabled": enabled, "root": root, "retention": retention,
        "retention_days": days, "delete_authorized": destructive,
    }, revision=data.get("revision"))
    return jsonify(revision=saved["revision"], message="Dropbox archive settings saved.")


@dropbox_web.post("/api/dropbox/retry")
def retry():
    archive().retry()
    return jsonify(message="Eligible failed uploads have been marked for retry.")


@dropbox_web.post("/api/dropbox/reconcile")
def reconcile():
    if not config().get_dropbox()["enabled"]:
        raise ConfigError("Enable the connected Dropbox archive before requesting reconciliation.")
    archive().reconcile()
    return jsonify(message="Reconciliation requested. Review the latest queue and receipt status after processing.")


@dropbox_web.post("/api/dropbox/retry-ambiguous")
def retry_ambiguous():
    data = fields()
    key = data.get("object_key")
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key) or data.get("confirm") is not True:
        raise ConfigError("Confirm that you reviewed Dropbox for this individual recording.")
    if not archive().retry_ambiguous(key):
        raise ConfigError("This recording is no longer waiting for this decision in the selected destination.")
    return jsonify(message="Authorized a new upload attempt for the selected recording.")
