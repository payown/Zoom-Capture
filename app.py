"""Zoom Capture - Flask web application and entry point."""

import logging
import os
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import (
    Flask, render_template, request, jsonify, session,
    send_file, abort,
)

from config_manager import ConfigManager
from scheduler import SchedulerService
from file_manager import FileManager
from zoom_api import ZoomClient, ZoomAuthError, ZoomAPIError

# --- App Initialization ---
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))

config_manager = ConfigManager()
scheduler_service = SchedulerService(config_manager)


# --- CSRF Protection ---

@app.before_request
def csrf_protect():
    """Validate CSRF token on state-changing requests."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    token = (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
    )
    if not token or token != session.get("csrf_token"):
        return jsonify({"error": "CSRF token invalid"}), 403


@app.context_processor
def inject_csrf_token():
    """Inject csrf_token into all Jinja2 templates."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return {"csrf_token": session["csrf_token"]}


# --- Helpers ---

def mask_secret(secret: str) -> str:
    """Return masked secret showing only last 4 characters."""
    if not secret or len(secret) < 4:
        return "****"
    return "****" + secret[-4:]


def mask_account(account: dict) -> dict:
    """Return account dict with client_secret masked."""
    masked = account.copy()
    masked["client_secret"] = mask_secret(masked.get("client_secret", ""))
    return masked


# ===================== PAGE ROUTES =====================

@app.route("/")
def dashboard():
    """Dashboard page with system status overview."""
    status = scheduler_service.get_status()
    accounts = config_manager.get_accounts()
    settings = config_manager.get_settings()

    archive_stats = {"total_files": 0, "total_size_human": "0 B",
                     "date_folders": 0}
    if settings.get("base_archive_path"):
        try:
            fm = FileManager(settings["base_archive_path"])
            archive_stats = fm.get_archive_stats()
        except Exception:
            pass

    enabled_count = sum(1 for a in accounts if a.get("enabled"))
    return render_template(
        "dashboard.html",
        status=status,
        archive_stats=archive_stats,
        enabled_count=enabled_count,
        total_count=len(accounts),
    )


@app.route("/accounts")
def accounts_page():
    """Accounts management page."""
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return render_template("accounts.html", accounts=accounts)


@app.route("/settings")
def settings_page():
    """Settings configuration page."""
    settings = config_manager.get_settings()
    return render_template("settings.html", settings=settings)


@app.route("/logs")
def logs_page():
    """Log viewer page."""
    today = date.today().strftime("%Y-%m-%d")
    return render_template("logs.html", today=today)


@app.route("/manual-run")
def manual_run_page():
    """Manual run trigger page."""
    yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return render_template("manual_run.html", yesterday=yesterday,
                           accounts=accounts)


# ===================== API ROUTES =====================

# --- Accounts ---

@app.route("/api/accounts", methods=["GET"])
def api_get_accounts():
    """Return all accounts with masked secrets."""
    accounts = [mask_account(a) for a in config_manager.get_accounts()]
    return jsonify(accounts)


@app.route("/api/accounts", methods=["POST"])
def api_create_account():
    """Create a new account."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    required = ["custom_name", "account_id", "client_id", "client_secret"]
    for field in required:
        if not data.get(field, "").strip():
            return jsonify({"error": f"{field} is required"}), 400

    # Check for duplicate name
    existing = config_manager.get_accounts()
    for acct in existing:
        if acct["custom_name"].lower() == data["custom_name"].strip().lower():
            return jsonify(
                {"error": "Account name already exists. Choose unique name."}
            ), 409

    account = config_manager.add_account(
        name=data["custom_name"].strip(),
        account_id=data["account_id"].strip(),
        client_id=data["client_id"].strip(),
        client_secret=data["client_secret"].strip(),
    )
    return jsonify(mask_account(account)), 201


@app.route("/api/accounts/<account_id>", methods=["GET"])
def api_get_account(account_id):
    """Return a single account with masked secret."""
    account = config_manager.get_account(account_id)
    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@app.route("/api/accounts/<account_id>", methods=["PUT"])
def api_update_account(account_id):
    """Update account fields."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    # If client_secret starts with **** or is empty, preserve existing
    if not data.get("client_secret") or data["client_secret"].startswith("****"):
        data.pop("client_secret", None)

    account = config_manager.update_account(account_id, data)
    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@app.route("/api/accounts/<account_id>", methods=["DELETE"])
def api_delete_account(account_id):
    """Delete an account."""
    if config_manager.delete_account(account_id):
        return "", 204
    return jsonify({"error": "Account not found"}), 404


@app.route("/api/accounts/<account_id>/toggle", methods=["PATCH"])
def api_toggle_account(account_id):
    """Toggle account enabled/disabled."""
    account = config_manager.toggle_account(account_id)
    if not account:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(mask_account(account))


@app.route("/api/accounts/<account_id>/test", methods=["POST"])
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
        user_info = client.test_connection()
        return jsonify({
            "success": True,
            "user_info": {
                "email": user_info.get("email", ""),
                "type": user_info.get("type", ""),
            },
        })
    except ZoomAuthError as e:
        return jsonify({
            "success": False,
            "error": f"Authentication failed: {e}",
        })
    except ZoomAPIError as e:
        return jsonify({
            "success": False,
            "error": f"API error: {e}",
        })
    finally:
        client.close()


# --- Settings ---

@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    """Return current settings."""
    return jsonify(config_manager.get_settings())


@app.route("/api/settings", methods=["PUT"])
def api_update_settings():
    """Update settings."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    # Validate run_time format
    run_time = data.get("run_time", "")
    if run_time:
        try:
            parts = run_time.split(":")
            h, m = int(parts[0]), int(parts[1])
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError()
        except (ValueError, IndexError):
            return jsonify(
                {"error": "Run time must be in HH:MM format (00:00-23:59)"}
            ), 400

    old_settings = config_manager.get_settings()
    updated = config_manager.update_settings(data)

    # Reschedule if run_time changed
    if run_time and run_time != old_settings.get("run_time"):
        try:
            scheduler_service.reschedule(run_time)
        except Exception as e:
            logging.error("Failed to reschedule: %s", e)

    return jsonify(updated)


@app.route("/api/settings/test-paths", methods=["POST"])
def api_test_paths():
    """Test if archive and log paths are writable."""
    data = request.get_json()
    if not data:
        return jsonify({"error": "Request body required"}), 400

    errors = []
    for key in ("base_archive_path", "log_path"):
        path = data.get(key, "").strip()
        if not path:
            continue
        p = Path(path)
        try:
            p.mkdir(parents=True, exist_ok=True)
            # Test write
            test_file = p / ".write_test"
            test_file.write_text("test")
            test_file.unlink()
        except OSError as e:
            errors.append(f"{key}: {e}")

    if errors:
        return jsonify({"success": False, "error": "; ".join(errors)})
    return jsonify({"success": True})


@app.route("/api/browse-folder", methods=["POST"])
def api_browse_folder():
    """Open a native folder picker dialog and return the selected path."""
    import threading

    data = request.get_json() or {}
    initial_dir = data.get("initial_dir", "").strip() or None

    # Validate initial_dir exists, fall back to None
    if initial_dir and not Path(initial_dir).is_dir():
        initial_dir = None

    result = {"path": None}

    def open_dialog():
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="Select Folder",
            initialdir=initial_dir,
        )
        root.destroy()
        result["path"] = selected if selected else None

    # tkinter must run on a dedicated thread with its own mainloop
    t = threading.Thread(target=open_dialog)
    t.start()
    t.join(timeout=120)

    if result["path"]:
        return jsonify({"path": result["path"]})
    return jsonify({"path": None})


# --- Logs ---

@app.route("/api/logs/<log_date>", methods=["GET"])
def api_get_log(log_date):
    """Return log file content for a given date (YYYYMMDD)."""
    settings = config_manager.get_settings()
    log_path = settings.get("log_path", "")
    if not log_path:
        return jsonify({"content": None, "error": "Log path not configured"})

    log_file = Path(log_path) / f"zoom_archival_{log_date}.log"
    if not log_file.exists():
        return jsonify({"content": None, "date": log_date})

    content = log_file.read_text(encoding="utf-8")

    errors_only = request.args.get("errors_only", "").lower() == "true"
    if errors_only:
        lines = content.splitlines()
        filtered = [l for l in lines if "ERROR" in l or "WARNING" in l]
        content = "\n".join(filtered) if filtered else "No errors found."

    return jsonify({"content": content, "date": log_date})


@app.route("/api/logs/<log_date>/download", methods=["GET"])
def api_download_log(log_date):
    """Download a log file."""
    settings = config_manager.get_settings()
    log_path = settings.get("log_path", "")
    if not log_path:
        abort(404)

    log_file = Path(log_path) / f"zoom_archival_{log_date}.log"
    if not log_file.exists():
        abort(404)

    return send_file(
        log_file,
        as_attachment=True,
        download_name=f"zoom_archival_{log_date}.log",
    )


# --- Manual Run ---

@app.route("/api/manual-run", methods=["POST"])
def api_manual_run():
    """Trigger a manual download job."""
    data = request.get_json() or {}

    download_all = data.get("download_all", False)

    # Parse date (not required when download_all is True)
    date_str = data.get("date")
    target_date = None
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    account_ids = data.get("account_ids")

    try:
        scheduler_service.run_now(target_date=target_date,
                                  account_ids=account_ids,
                                  download_all=download_all)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 409

    return jsonify({"message": "Download job started"}), 202


# --- Status ---

@app.route("/api/status", methods=["GET"])
def api_get_status():
    """Return current scheduler and job status."""
    return jsonify(scheduler_service.get_status())


@app.route("/api/scheduler/start", methods=["POST"])
def api_start_scheduler():
    """Start the scheduler."""
    try:
        scheduler_service.start()
        return jsonify({"message": "Scheduler started"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/scheduler/stop", methods=["POST"])
def api_stop_scheduler():
    """Stop the scheduler."""
    try:
        scheduler_service.stop()
        return jsonify({"message": "Scheduler stopped"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ===================== ENTRY POINT =====================

def setup_logging():
    """Configure root logger with console handler."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler()],
    )


if __name__ == "__main__":
    setup_logging()
    config_manager.ensure_config_exists()
    scheduler_service.start()
    try:
        app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)
    finally:
        scheduler_service.stop()
