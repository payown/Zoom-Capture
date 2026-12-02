"""Authenticated Zoom Capture dashboard. Importing this module touches no runtime files."""

import hashlib
import hmac
import json
import ipaddress
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import (
    Blueprint,
    Flask,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask.sessions import SecureCookieSessionInterface
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.local import LocalProxy
from werkzeug.security import check_password_hash, generate_password_hash

from config_manager import AccountNameConflict, ConfigError, ConfigManager, CONFIG_PATH, SettingError
from file_manager import is_alias
from log_storage import check_log_entry, log_directory, open_log_file
from scheduler import SchedulerService
from stats_manager import StatsManager, DEFAULT_DB_PATH
from zoom_api import ZoomClient, ZoomAuthError, ZoomAPIError
from runtime_secrets import signing_key, valid_bootstrap_token
from dropbox_dashboard import dropbox_web

web = Blueprint("web", __name__)


@web.app_template_filter("utc_epoch")
def utc_epoch(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc)


limiter = Limiter(
    key_func=get_remote_address, storage_uri="memory://", default_limits=[]
)
config_manager = LocalProxy(lambda: current_app.extensions["config_manager"])
stats_manager = LocalProxy(lambda: current_app.extensions["stats_manager"])
scheduler_service = LocalProxy(lambda: current_app.extensions["scheduler_service"])
LOG_PAGE_SIZE = 64 * 1024
PUBLIC_ASSETS = frozenset({
    "css/style.css", "js/accounts.js", "js/app.js", "js/auth.js", "js/dropbox.js",
    "js/dropbox-return.js", "js/jobs.js", "js/logs.js", "js/settings.js", "js/stats.js",
})


class TransportSessionInterface(SecureCookieSessionInterface):
    def get_cookie_secure(self, app):
        return request.is_secure or super().get_cookie_secure(app)


def create_app(config_path=None, db_path=None, secret_key=None, testing=False, offline=False):
    config_path = Path(config_path or CONFIG_PATH).resolve()
    db_path = Path(db_path or DEFAULT_DB_PATH).resolve()
    config = ConfigManager(config_path, db_path)
    config.verify_database()
    config.ensure_config_exists()
    config.verify_database(bind=True)
    app = Flask(__name__)
    trusted_hosts = [h.strip() for h in os.environ.get("ZOOM_CAPTURE_TRUSTED_HOSTS", "").split(",") if h.strip()]
    if any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", h) for h in trusted_hosts):
        raise ConfigError("ZOOM_CAPTURE_TRUSTED_HOSTS must contain exact hostnames without schemes, ports or wildcards.")
    tunnel_peer = os.environ.get("ZOOM_CAPTURE_TUNNEL_PEER")
    if tunnel_peer:
        try:
            tunnel_peer = str(ipaddress.ip_address(tunnel_peer))
        except ValueError:
            raise ConfigError("ZOOM_CAPTURE_TUNNEL_PEER must be one literal private bridge gateway address.") from None
        if not ipaddress.ip_address(tunnel_peer).is_private or ipaddress.ip_address(tunnel_peer).is_unspecified:
            raise ConfigError("ZOOM_CAPTURE_TUNNEL_PEER must identify a private bridge gateway.")
    app.config.update(
        SECRET_KEY=secret_key or signing_key(config_path.parent),
        STATE_DIR=config_path.parent,
        DB_PATH=db_path,
        OFFLINE_INSPECTION=offline,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=64 * 1024,
        TESTING=testing,
        TUNNEL_PEER=tunnel_peer,
        TRUSTED_HOSTS=(["localhost", "127.0.0.1", "[::1]", *trusted_hosts]
                       if trusted_hosts or os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1" else None),
    )
    app.session_interface = TransportSessionInterface()
    stats = StatsManager(
        db_path, archive_root=lambda: config.get_settings()["base_archive_path"], attendance_config=config
    )
    stats.init_db()
    stats.migrate_from_config(config)
    stats.apply_attendance_retention(config)
    app.extensions.update(
        config_manager=config,
        stats_manager=stats,
        scheduler_service=SchedulerService(config, stats_manager=stats, offline=offline),
    )
    app.register_blueprint(web)
    app.register_blueprint(dropbox_web)
    limiter.init_app(app)
    return app


@web.app_errorhandler(AccountNameConflict)
def name_conflict(error):
    return jsonify(error=str(error), field="custom_name"), 409


@web.app_errorhandler(ConfigError)
def configuration_error(error):
    return jsonify(error=str(error)), 400


def _is_loopback(address):
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def _token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


@web.app_context_processor
def inject_csrf_token():
    return {"csrf_token": _token()}


def _session_digest():
    return hashlib.sha256(session.get("login_id", "").encode()).hexdigest()


def _signin(password_hash):
    session.clear()
    session.permanent = True
    session["login_id"] = secrets.token_hex(32)
    expires = int(time.time() + current_app.permanent_session_lifetime.total_seconds())
    if not config_manager.register_session(password_hash, _session_digest(), expires):
        session.clear()
        return jsonify(error="Sign in again."), 401
    _token()
    return jsonify(success=True)


@web.before_app_request
def protect_request():
    # Remote clients require an HTTPS WSGI scheme from an explicitly trusted server.
    hostname = (
        request.host.partition("]")[0][1:]
        if request.host.startswith("[")
        else request.host.split(":")[0]
    )
    if not request.is_secure and (
        (not _is_loopback(request.remote_addr or "") and not (
            current_app.config["TUNNEL_PEER"] and request.remote_addr == current_app.config["TUNNEL_PEER"]
        ))
        or (hostname != "localhost" and not _is_loopback(hostname))
    ):
        return jsonify(error="Remote dashboard access requires HTTPS."), 403
    if request.endpoint == "static":
        name = request.view_args["filename"]
        if name not in PUBLIC_ASSETS:
            abort(404)
        asset = Path(current_app.static_folder) / name
        try:
            log_directory(asset.parent)
            check_log_entry(asset)
        except OSError:
            abort(404)
        return
    if request.endpoint == "dropbox.callback":
        # Public landing page contains only static instructions. Authorization,
        # denial and token exchange all use the owner-only, CSRF-protected POST.
        return
    auth = config_manager.get_auth()
    digest = auth.get("password_hash", "")
    public = {
        "web.login_page",
        "web.api_login",
        "web.setup_page",
        "web.api_setup",
        "web.csrf_token",
    }
    authenticated = digest and auth.get("sessions", {}).get(_session_digest(), 0) > time.time()
    if request.endpoint not in public and request.endpoint and not authenticated:
        if request.path.startswith("/api/"):
            return jsonify(
                error="Sign in to continue."
                if digest
                else "Complete local setup first."
            ), 401
        return redirect(url_for("web.login_page" if digest else "web.setup_page"))
    if request.path.startswith("/api/stats/"):
        bounds = [request.args.get(key) for key in ("from", "to")]
        try:
            for value in bounds:
                if value and (
                    not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
                    or not date.fromisoformat(value)
                ):
                    raise ValueError
            if all(bounds) and bounds[0] > bounds[1]:
                raise ValueError
        except ValueError:
            return jsonify(
                error="Enter an ordered date range in YYYY-MM-DD format."
            ), 400
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        token = request.headers.get("X-CSRF-Token") or request.form.get(
            "csrf_token", ""
        )
        expected = session.get("csrf_token", "")
        if (
            not expected
            or not token.isascii()
            or not secrets.compare_digest(token, expected)
        ):
            return jsonify(
                error="Your form session has changed. Refresh its security token and try again.",
                code="csrf",
            ), 403
        if request.is_json and not isinstance(request.get_json(silent=True), dict):
            return jsonify(error="Expected a JSON object."), 400
        if current_app.config["OFFLINE_INSPECTION"] and request.endpoint in {
            "web.api_test_account", "web.api_manual_run", "web.api_start_scheduler",
            "dropbox.authorization", "dropbox.connect", "dropbox.test_connection",
            "dropbox.retry", "dropbox.reconcile", "dropbox.retry_ambiguous",
        }:
            return jsonify(error="Offline inspection is active. Restart with serve to enable provider operations."), 409


@web.get("/api/csrf")
def csrf_token():
    return jsonify(token=_token())


@web.get("/login")
def login_page():
    if not config_manager.get_auth().get("password_hash"):
        return redirect(url_for("web.setup_page"))
    return render_template("login.html")


@web.post("/api/login")
@limiter.limit("10 per minute")
def api_login():
    data = request.get_json(silent=True) or {}
    password = data.get("password")
    auth = config_manager.get_auth()
    verifier = auth.get("password_hash", "")
    if not isinstance(password, str) or len(password) > 1024 or not verifier:
        return jsonify(error="Invalid password."), 401
    if re.fullmatch(r"[a-fA-F0-9]{64}", verifier):
        candidate = hashlib.sha256(
            (auth.get("salt", "") + password).encode()
        ).hexdigest()
        valid = secrets.compare_digest(verifier, candidate)
        if valid:
            upgraded = generate_password_hash(password)
            config_manager.upgrade_auth(verifier, upgraded)
            verifier = config_manager.get_auth().get("password_hash", "")
            valid = check_password_hash(verifier, password)
    else:
        valid = check_password_hash(verifier, password)
    if not valid:
        return jsonify(error="Invalid password."), 401
    return _signin(verifier)


@web.get("/setup")
def setup_page():
    if config_manager.get_auth().get("password_hash"):
        return redirect(url_for("web.login_page"))
    return render_template("setup.html")


@web.post("/api/setup")
@limiter.limit("10 per minute")
def api_setup():
    if config_manager.get_auth().get("password_hash"):
        return jsonify(error="Password already configured."), 409
    data = request.get_json(silent=True) or {}
    code = data.get("setup_code", "")
    if not valid_bootstrap_token(current_app.config["STATE_DIR"], code):
        return jsonify(error="Enter the setup code from the service computer."), 403
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        return jsonify(error="Use a password of 12 to 1024 characters."), 400
    verifier = generate_password_hash(password)
    if not config_manager.initialize_auth(verifier):
        return jsonify(error="Another administrator has already completed setup."), 409
    return _signin(verifier)


@web.post("/logout")
def logout():
    config_manager.revoke_session(_session_digest())
    session.clear()
    return redirect(url_for("web.login_page"))


@web.after_app_request
def security_headers(response):
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; "
                "style-src 'self'; "
                "font-src 'self'; img-src 'self' data:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        }
    )
    if request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


class StaleEdit(Exception):
    """An administrator or another tab updated an edited field."""


@web.app_errorhandler(StaleEdit)
def stale_response(error):
    return jsonify(
        error="Another session changed this field. Reopen the form and review its current values.",
        code="stale",
    ), 409


def edit_versions(scope, values, fields):
    # A keyed, field- and account-specific tag also covers blank-to-retain secrets
    # without exposing configuration values or a reusable password oracle.
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return {
        field: hmac.digest(
            key,
            json.dumps(
                [scope, field, values.get(field)], ensure_ascii=True, sort_keys=True
            ).encode(),
            "sha256",
        ).hex()
        for field in fields
    }


def edit_precondition(scope, fields, expected):
    if expected is None:
        return None  # Legacy API clients can still send ordinary partial updates.

    def check(current):
        versions = edit_versions(scope, current, fields)
        if not isinstance(expected, dict) or any(
            expected.get(field) != token for field, token in versions.items()
        ):
            raise StaleEdit

    return check


def settings_view(values):
    return {**values, "revision": edit_versions("settings", values, values)}


def mask_account(account):
    public = {
        field: account[field]
        for field in (
            "id",
            "custom_name",
            "account_id",
            "client_id",
            "enabled",
            "last_successful_run",
            "host_mode",
            "host_ids",
            "connection_test",
        )
        if field in account
    }
    public["has_secret"] = bool(account.get("client_secret"))
    public["revision"] = edit_versions(
        account["id"],
        account,
        (
            "custom_name",
            "client_id",
            "client_secret",
            "host_mode",
            "host_ids",
            "enabled",
        ),
    )
    return public


@web.get("/")
def dashboard():
    status = scheduler_service.get_status()
    accounts = config_manager.get_accounts()
    root = config_manager.get_settings().get("base_archive_path")
    archive_stats = scheduler_service.archive.summary(root) if root else None
    dropbox = config_manager.get_dropbox()
    return render_template(
        "dashboard.html",
        status=status,
        archive_stats=archive_stats,
        dropbox_enabled=dropbox["enabled"],
        dropbox_report=scheduler_service.dropbox.status() if dropbox["connected"] else None,
        archive_available=bool(root and Path(root).is_dir() and os.access(root, os.R_OK | os.W_OK | os.X_OK)),
        enabled_count=sum(bool(a.get("enabled")) for a in accounts),
        total_count=len(accounts),
        coverage_page=coverage_page_number(),
    )


@web.get("/getting-started")
def getting_started():
    settings = config_manager.get_settings()
    root = settings["base_archive_path"]
    accounts = [a for a in config_manager.load()["accounts"] if a.get("enabled", True)]
    covered = [a for a in accounts if a.get("host_mode") == "all_active" or (
        a.get("host_mode") == "selected" and a.get("host_ids")
    )]
    dropbox = config_manager.get_dropbox()
    with scheduler_service.ledger.connection() as db:
        # Look across retained jobs, including downloads followed by a later empty run.
        manual_download = db.execute("""SELECT 1 FROM worker_runs WHERE state!='running'
            AND json_extract(result,'$.kind')='manual' AND json_extract(result,'$.scope')='single_utc_day'
            AND json_extract(result,'$.recordings_downloaded')>0 LIMIT 1""").fetchone() is not None
        remote_receipts = db.execute("""SELECT count(*) FROM dropbox_jobs WHERE status='verified'
            AND root=? AND app_key=? AND account=? AND folder=?""", (
            scheduler_service.archive._root_name(root) if root else "", dropbox["app_key"],
            dropbox["account_id"], dropbox["root"],
        )).fetchone()[0] if dropbox["connected"] else 0
    return render_template(
        "getting_started.html", settings=settings, enabled=len(accounts), covered=len(covered),
        tests_passed=sum((a.get("connection_test") or {}).get("passed") is True for a in covered),
        archive_available=bool(root and Path(root).is_dir() and os.access(root, os.R_OK | os.W_OK | os.X_OK)),
        verified=scheduler_service.archive.summary(root)["total_files"] if root else 0,
        manual_download=manual_download, dropbox=dropbox, remote_receipts=remote_receipts,
        scheduler_state=scheduler_service.get_status()["scheduler_state"],
    )


@web.get("/archive")
def archive_page():
    root = config_manager.get_settings().get("base_archive_path")
    page = max(1, min(request.args.get("page", 1, type=int), 10000000))
    legacy_page = max(1, min(request.args.get("legacy_page", 1, type=int), 10000000))
    recovery_page = max(1, min(request.args.get("recovery_page", 1, type=int), 10000000))
    segment_day = request.args.get("segment_day") or None
    filter_error = None
    if segment_day:
        try:
            if date.fromisoformat(segment_day).isoformat() != segment_day:
                raise ValueError()
        except ValueError:
            filter_error = "Enter a recording date in YYYY-MM-DD format."
    store = scheduler_service.archive if root else None
    rows = store.list_objects(root, limit=51, offset=(page - 1) * 50, segment_day=segment_day) if store and not filter_error else []
    legacy = (
        store.list_legacy(root, limit=51, offset=(legacy_page - 1) * 50)
        if store
        else []
    )
    recovery = store.list_recovery(root, limit=51, offset=(recovery_page - 1) * 50) if store else []
    return render_template(
        "archive.html",
        rows=rows[:50],
        has_more=len(rows) > 50,
        legacy=legacy[:50],
        legacy_has_more=len(legacy) > 50,
        legacy_page=legacy_page,
        archive_stats=store.summary(root) if store else None,
        page=page,
        segment_day=segment_day or "",
        filter_error=filter_error,
        recovery=recovery[:50],
        recovery_has_more=len(recovery) > 50,
        recovery_page=recovery_page,
        configured=bool(root),
    )


@web.route("/accounts")
def accounts_page():
    """Accounts management page."""
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return render_template("accounts.html", accounts=accounts)


@web.route("/settings")
def settings_page():
    """Settings configuration page."""
    settings = config_manager.get_settings()
    return render_template("settings.html", settings=settings_view(settings))


@web.route("/logs")
def logs_page():
    """Log viewer page."""
    today = datetime.now(timezone.utc).date().isoformat()
    return render_template("logs.html", today=today)


@web.route("/manual-run")
def manual_run_page():
    """Manual run trigger page."""
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).strftime(
        "%Y-%m-%d"
    )
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return render_template("manual_run.html", yesterday=yesterday, accounts=accounts)


# ===================== API ROUTES =====================

# --- Accounts ---


@web.route("/api/accounts", methods=["GET"])
def api_get_accounts():
    """Return all accounts with masked secrets."""
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return jsonify(accounts)


def validate_coverage(data):
    mode = data.get("host_mode")
    hosts = data.get("host_ids", [])
    if mode not in ("selected", "all_active"):
        return "Choose the hosts this account should archive."
    if not isinstance(hosts, list) or any(
        not isinstance(h, str) or not h.strip() for h in hosts
    ):
        return "Enter a list of Zoom host user IDs or emails."
    if mode == "selected" and not hosts:
        return "Enter at least one Zoom host user ID or email."
    data["host_ids"] = (
        list(dict.fromkeys(h.strip() for h in hosts)) if mode == "selected" else []
    )


@web.route("/api/accounts", methods=["POST"])
def api_create_account():
    """Create a new account."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    required = ["custom_name", "account_id", "client_id", "client_secret"]
    for field in required:
        if not isinstance(data.get(field), str) or not data[field].strip():
            return jsonify({"error": f"{field} is required"}), 400

    if error := validate_coverage(data):
        return jsonify(error=error), 400
    account = config_manager.add_account(
        name=data["custom_name"].strip(),
        account_id=data["account_id"].strip(),
        client_id=data["client_id"].strip(),
        client_secret=data["client_secret"].strip(),
        host_mode=data["host_mode"],
        host_ids=data["host_ids"],
    )
    return jsonify(mask_account(account)), 201


@web.route("/api/accounts/<account_id>", methods=["GET"])
def api_get_account(account_id):
    """Return a single account with masked secret."""
    account = config_manager.get_account(account_id)
    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@web.route("/api/accounts/<account_id>", methods=["PUT"])
def api_update_account(account_id):
    """Update account fields."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    expected = data.pop("revision", None)
    allowed = {"custom_name", "client_id", "client_secret", "host_mode", "host_ids"}
    if data.keys() - allowed:
        return jsonify(error="An account field cannot be edited."), 400
    if ("host_mode" in data or "host_ids" in data) and (
        error := validate_coverage(data)
    ):
        return jsonify(error=error), 400
    for field in ("custom_name", "client_id"):
        if field in data and (
            not isinstance(data[field], str) or not data[field].strip()
        ):
            return jsonify(error=f"{field} is required."), 400
    if "client_secret" in data and not isinstance(data["client_secret"], str):
        return jsonify(error="Invalid client secret."), 400
    if not data.get("client_secret"):
        data.pop("client_secret", None)

    account = config_manager.update_account(
        account_id,
        data,
        precondition=edit_precondition(account_id, tuple(data), expected),
    )
    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@web.route("/api/accounts/<account_id>", methods=["DELETE"])
def api_delete_account(account_id):
    """Delete an account."""
    if config_manager.delete_account(account_id):
        return "", 204
    return jsonify({"error": "Account not found"}), 404


@web.route("/api/accounts/<account_id>/toggle", methods=["PATCH"])
def api_toggle_account(account_id):
    """Toggle account enabled/disabled."""
    desired = (request.get_json(silent=True) or {}).get("enabled")
    if not isinstance(desired, bool):
        return jsonify(error="An explicit enabled state is required."), 400
    account = config_manager.update_account(account_id, {"enabled": desired})

    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@web.route("/api/accounts/<account_id>/test", methods=["POST"])
def api_test_account(account_id):
    """Test account credentials by authenticating with Zoom."""
    account = config_manager.get_account(account_id)
    if not account:
        return jsonify({"error": "Account not found"}), 404

    client = ZoomClient(
        account_id=account["account_id"],
        client_id=account["client_id"],
        client_secret=account["client_secret"],
        account_name=account["custom_name"],
    )
    try:
        result = client.test_connection(
            host_mode=account.get("host_mode"), host_ids=account.get("host_ids", [])
        )
        checked = result.get("hosts_checked") if isinstance(result, dict) else None
        if (type(checked) is not int or checked < 0 or type(result.get("authenticated")) is not bool
                or result.get("discovery") not in ("complete", "incomplete", "unconfigured")
                or not isinstance(result.get("errors"), list)):
            result = {"authenticated": False, "discovery": "incomplete", "hosts_checked": 0,
                      "errors": [], "error": "The connection test returned incomplete information. Check the account's recording hosts and test again."}
        elif result["discovery"] == "complete" and checked == 0:
            result["discovery"] = "incomplete"
            result["errors"].append("No recording hosts were found. Check the active roster or choose a specific host.")
        passed = result["authenticated"] and result["discovery"] == "complete" and not result["errors"]
    except (ZoomAuthError, ZoomAPIError) as error:
        category = (
            "Authentication failed"
            if isinstance(error, ZoomAuthError)
            else "Zoom connection failed"
        )
        logging.getLogger(__name__).warning("Credential test: %s", category)
        passed = False
        result = {"authenticated": False, "error": category + ". Check app activation, the three app credentials and connectivity to Zoom, then test again."}
    finally:
        client.close()
    if not config_manager.record_zoom_test(account, passed):
        return jsonify(error="This Zoom account changed during testing. Refresh Accounts and test the saved configuration."), 409
    return jsonify(success=passed, **result)


# --- Settings ---


@web.route("/api/settings", methods=["GET"])
def api_get_settings():
    """Return current settings."""
    return jsonify(settings_view(config_manager.get_settings()))


@web.route("/api/settings", methods=["PUT"])
def api_update_settings():
    """Update settings."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    expected = data.pop("revision", None)
    allowed = {
        "run_time",
        "base_archive_path",
        "log_path",
        "timezone",
        "reconciliation_days",
        "history_days",
        "collect_participants",
        "participant_retention_days",
    }
    if data.keys() - allowed:
        return jsonify(error="Unknown setting."), 400
    for key in ("base_archive_path", "log_path"):
        if key in data and data[key] and not safe_directory(data[key]):
            return jsonify(
                error="Enter an absolute directory without links or parent references.", field=key,
            ), 400
    old = config_manager.get_settings()
    try:
        updated = config_manager.update_settings(
            data, precondition=edit_precondition("settings", tuple(data), expected)
        )
    except SettingError as error:
        return jsonify(error=str(error), field=error.field), 400
    except (ValueError, TypeError) as error:
        return jsonify(error=str(error)), 400
    if updated["participant_retention_days"] < old["participant_retention_days"]:
        try:
            stats_manager.apply_attendance_retention(config_manager)
        except (OSError, sqlite3.Error):
            return jsonify(error="Settings saved. Attendance expiration failed. Check state storage. The service retries automatically."), 503
    if any(
        key in data and old.get(key) != updated.get(key)
        for key in ("run_time", "timezone")
    ):
        try:
            scheduler_service.reschedule(updated["run_time"])
        except Exception:
            return jsonify(
                error="Settings saved. The scheduler could not apply the new time. "
                "Check scheduler status and restart scheduling."
            ), 503
    return jsonify(settings_view(updated))


def safe_directory(value):
    if not isinstance(value, str) or "\x00" in value:
        return False
    try:
        path = Path(value)
        return (
            path.is_absolute()
            and path != Path(path.anchor)
            and ".." not in path.parts
            and not any(is_alias(part) for part in (path, *path.parents))
        )
    except (ValueError, OSError):
        return False


@web.route("/api/settings/test-paths", methods=["POST"])
def api_test_paths():
    """Test if archive and log paths are writable."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    errors = []
    tested = False
    config_manager.check_mounted_paths({key: data[key] for key in ("base_archive_path", "log_path")
                                       if data.get(key)})
    for key in ("base_archive_path", "log_path"):
        value = data.get(key, "")
        if not isinstance(value, str):
            return jsonify(error="Enter a directory path."), 400
        if not value.strip():
            continue
        tested = True
        try:
            path = Path(value)
            if not safe_directory(value):
                raise ValueError
            path.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path, prefix=".zoom-check-") as owned:
                owned.write(b"test")
                owned.flush()
        except (OSError, ValueError):
            errors.append(f"{key} must be a writable absolute directory without links.")
    if not tested:
        errors.append("Enter a directory to test.")
    return jsonify(success=not errors, error=" ".join(errors))


def log_file_for(log_date):
    if not re.fullmatch(r"[0-9]{8}", log_date):
        abort(400)
    root = config_manager.get_settings().get("log_path")
    if not root:
        return None
    rotation = request.args.get("rotation", "0")
    if not re.fullmatch(r"(?:0|[1-9][0-9]?)", rotation):
        abort(400)
    name = f"zoom_archival_{log_date}.log" + (f".{rotation}" if rotation != "0" else "")
    base = Path(root)
    target = base / name
    if not safe_directory(root) or is_alias(target):
        abort(403)
    return target


@web.route("/api/logs/<log_date>", methods=["GET"])
def api_get_log(log_date):
    """Return log file content for a given date (YYYYMMDD)."""
    target = log_file_for(log_date)
    if target is None:
        return jsonify(
            content=None, error="Log directory is not configured.", rotations=[]
        )
    base = target.parent / f"zoom_archival_{log_date}.log"
    rotations = [
        i for i in range(1, 11) if base.with_name(base.name + f".{i}").is_file()
    ]
    try:
        with open_log_file(target) as stream:
            stat = os.fstat(stream.fileno())
            version = f"{stat.st_ino}:{stat.st_mtime_ns}:{stat.st_size}"
            if request.args.get("known") == version:
                return jsonify(unchanged=True, version=version, rotations=rotations)
            end = min(
                stat.st_size, max(0, request.args.get("before", stat.st_size, type=int))
            )
            start = max(0, end - LOG_PAGE_SIZE)
            stream.seek(start)
            raw = stream.read(end - start)
    except FileNotFoundError:
        return jsonify(content=None, date=log_date, rotations=rotations)
    except OSError:
        return jsonify(error="Log is unavailable. Check directory permissions and storage."), 403
    if start and b"\n" in raw[:-1]:
        cut = raw.index(b"\n") + 1
        start += cut
        raw = raw[cut:]
    content = raw.decode("utf-8", errors="replace")
    if request.args.get("errors_only") == "true":
        content = "\n".join(
            line
            for line in content.splitlines()
            if "ERROR" in line or "WARNING" in line
        )
    return jsonify(content=content, version=version, older=start, rotations=rotations)


@web.route("/api/logs/<log_date>/download", methods=["GET"])
def api_download_log(log_date):
    """Download a log file."""
    log_file = log_file_for(log_date)
    if log_file is None or not log_file.is_file():
        abort(404)

    try:
        stream = open_log_file(log_file)
    except FileNotFoundError:
        abort(404)
    except OSError:
        abort(403)
    try:
        return send_file(
            stream,
            as_attachment=True,
            download_name=log_file.name,
            mimetype="text/plain",
            conditional=False,
        )
    except BaseException:
        stream.close()
        raise


# --- Manual Run ---


@web.route("/api/manual-run", methods=["POST"])
@limiter.limit("5 per minute")
def api_manual_run():
    """Trigger a manual download job."""
    data = request.get_json() or {}

    download_all = data.get("download_all", False)
    if not isinstance(download_all, bool):
        return jsonify(error="Invalid download mode."), 400

    # Parse date (not required when download_all is True)
    date_str = data.get("date")
    target_date = None
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    account_ids = data.get("account_ids")
    eligible = {a["id"] for a in config_manager.get_accounts() if a.get("enabled")}
    if (
        not isinstance(account_ids, list)
        or not account_ids
        or any(not isinstance(i, str) or i not in eligible for i in account_ids)
    ):
        return jsonify(error="Select one or more currently enabled accounts."), 400
    account_ids = list(dict.fromkeys(account_ids))

    try:
        job_id = scheduler_service.run_now(
            target_date=target_date, account_ids=account_ids, download_all=download_all
        )
    except ValueError:
        return jsonify(error="The selected accounts are no longer available."), 400
    except RuntimeError:
        return jsonify({"error": "A download job is already running"}), 409

    return jsonify(
        message="Download job started", job_id=job_id, account_ids=account_ids
    ), 202


# --- Status ---


@web.route("/api/status", methods=["GET"])
def api_get_status():
    """Return current scheduler and job status."""
    page = coverage_page_number()
    options = {"coverage_offset": (page - 1) * 100} if page > 1 else {}
    return jsonify(scheduler_service.get_status(job_id=request.args.get("job_id"), **options))


def coverage_page_number():
    return max(1, min(10000000, request.args.get("coverage_page", default=1, type=int)))


@web.route("/api/scheduler/start", methods=["POST"])
def api_start_scheduler():
    """Start the scheduler."""
    try:
        scheduler_service.start()
        return jsonify({"message": "Scheduler started"})
    except Exception:
        logging.getLogger(__name__).error("Scheduler start failed")
        return jsonify({"error": "Failed to start scheduler"}), 500


@web.route("/api/scheduler/stop", methods=["POST"])
def api_stop_scheduler():
    """Stop the scheduler."""
    try:
        scheduler_service.stop()
        return jsonify({"message": "Scheduler stopped"})
    except Exception:
        logging.getLogger(__name__).error("Scheduler stop failed")
        return jsonify({"error": "Failed to stop scheduler"}), 500


# --- Stats ---


@web.route("/stats")
def stats_page():
    """Statistics page with charts and export controls."""
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return render_template("stats.html", accounts=accounts)


@web.route("/api/stats/summary", methods=["GET"])
def api_stats_summary():
    """Return overall statistics summary."""
    summary = stats_manager.get_summary()
    accounts = config_manager.get_accounts()
    summary["active_accounts"] = sum(1 for a in accounts if a.get("enabled"))
    return jsonify(summary)


@web.route("/api/stats/meetings", methods=["GET"])
def api_stats_meetings():
    """Return meeting-level stats with optional filters."""
    from_date = request.args.get("from", "2020-01-01")
    to_date = request.args.get("to", date.today().strftime("%Y-%m-%d"))
    account_id = request.args.get("account_id")
    meetings = stats_manager.get_meetings_by_date_range(from_date, to_date, account_id)
    return jsonify(meetings)


@web.route("/api/stats/daily", methods=["GET"])
def api_stats_daily():
    """Return daily aggregated stats for charts."""
    from_date = request.args.get(
        "from", (date.today() - timedelta(days=90)).strftime("%Y-%m-%d")
    )
    to_date = request.args.get("to", date.today().strftime("%Y-%m-%d"))
    daily = stats_manager.get_daily_stats(
        from_date, to_date, request.args.get("account_id")
    )
    return jsonify(daily)


@web.route("/api/stats/topics", methods=["GET"])
def api_stats_topics():
    """Return top meeting topics by frequency."""
    limit = request.args.get("limit", 20, type=int)
    topics = stats_manager.get_top_topics(limit)
    return jsonify(topics)


@web.route("/api/stats/by-account", methods=["GET"])
def api_stats_by_account():
    """Return stats grouped by account."""
    stats = stats_manager.get_stats_by_account()
    # Enrich with account names
    accounts = {a["id"]: a["custom_name"] for a in config_manager.get_accounts()}
    for s in stats:
        s["account_name"] = accounts.get(s["account_id"], s["account_id"])
    return jsonify(stats)


@web.route("/api/stats/meeting-types", methods=["GET"])
def api_stats_meeting_types():
    """Return meeting type distribution."""
    return jsonify(stats_manager.get_meeting_type_distribution())


@web.route("/api/stats/participants", methods=["GET"])
def api_stats_participants():
    """Return participant attendance summary."""
    from_date = request.args.get("from", "2020-01-01")
    to_date = request.args.get("to", date.today().strftime("%Y-%m-%d"))
    participants = stats_manager.get_participant_summary(
        from_date, to_date, request.args.get("account_id")
    )
    return jsonify(participants)


@web.route("/api/stats/export", methods=["GET"])
def api_stats_export():
    """Export stats data as CSV or JSON."""
    fmt = request.args.get("format", "csv")
    export_type = request.args.get("type", "meetings")
    from_date = request.args.get("from", "2020-01-01")
    to_date = request.args.get("to", date.today().strftime("%Y-%m-%d"))
    account_id = request.args.get("account_id")

    if fmt not in ("csv", "json") or export_type not in (
        "meetings",
        "rollup",
        "participants",
    ):
        return jsonify(error="Unknown export format or data type."), 400
    if fmt == "json":
        if export_type == "meetings":
            data = stats_manager.export_meetings_json(from_date, to_date, account_id)
        elif export_type == "participants":
            data = stats_manager.get_participant_summary(
                from_date, to_date, request.args.get("account_id")
            )
        else:
            data = stats_manager.get_monthly_rollup(from_date, to_date, account_id)
        response = jsonify(data)
        response.headers.set("Content-Disposition", "attachment", filename=f"zoom_{export_type}_{from_date}_to_{to_date}.json")
        return response

    # CSV export
    if export_type == "meetings":
        csv_data = stats_manager.export_meetings_csv(from_date, to_date, account_id)
        filename = f"zoom_meetings_{from_date}_to_{to_date}.csv"
    elif export_type == "rollup":
        csv_data = stats_manager.export_monthly_rollup_csv(
            from_date, to_date, account_id
        )
        filename = f"zoom_monthly_rollup_{from_date}_to_{to_date}.csv"
    else:
        csv_data = stats_manager.export_participants_csv(from_date, to_date, account_id)
        filename = f"zoom_participants_{from_date}_to_{to_date}.csv"

    return current_app.response_class(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


if __name__ == "__main__":
    from service import main

    main()
