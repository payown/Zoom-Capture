"""Local service entry point and owner-only installation commands."""

import argparse
import logging
import os
import signal
from pathlib import Path

from dotenv import load_dotenv


def serve_dashboard(app):
    from waitress import create_server

    options = {
        "host": "127.0.0.1",
        "port": int(os.environ.get("ZOOM_CAPTURE_PORT", "5000")),
        "max_request_body_size": 65536,
        "expose_tracebacks": False,
    }
    if os.environ.get("ZOOM_CAPTURE_TRUST_LOCAL_PROXY") == "1":
        options.update(
            trusted_proxy="127.0.0.1",
            trusted_proxy_count=1,
            trusted_proxy_headers={"x-forwarded-proto", "x-forwarded-for"},
        )
    server = create_server(app, **options)
    scheduler = app.extensions["scheduler_service"]
    try:
        scheduler.start_service()
        server.run()
    finally:
        server.close()
        scheduler.shutdown()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Serve the local Zoom Capture dashboard or initialize its owner."
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(
            os.environ.get("ZOOM_CAPTURE_STATE_DIR", Path(__file__).resolve().parent)
        ),
        help="Existing private directory containing config.json, database and keys",
    )
    parser.add_argument(
        "command",
        choices=["serve", "setup-code", "check-config", "scan-archive"],
        default="serve",
        nargs="?",
    )
    args = parser.parse_args(argv)
    directory = args.state_dir.resolve(strict=True)
    if not directory.is_dir():
        parser.error("State directory must exist.")
    if os.name == "posix" and (
        directory.stat().st_mode & 0o077 or directory.stat().st_uid != os.geteuid()
    ):
        parser.error(
            "Use a private service-owned state directory (mode 0700). See the migration guide."
        )
    load_dotenv(directory / ".env", override=False, interpolate=False)
    from config_manager import ConfigManager
    from runtime_secrets import bootstrap_token, signing_key

    config_path = directory / "config.json"
    config = ConfigManager(config_path)
    if args.command == "setup-code":
        if config_path.exists() and config.get_auth():
            parser.exit(1, "Dashboard owner is already enrolled.\n")
        print(bootstrap_token(directory))
        return
    if args.command == "check-config":
        config.ensure_config_exists()
        config.get_accounts()
        signing_key(directory)
        print("Configuration and credential keys verified.")
        return
    if args.command == "scan-archive":
        from archive_store import ArchiveStore

        path = config.get_settings()["base_archive_path"]
        if not path:
            parser.error("Set an archive directory before scanning.")
        count = ArchiveStore(directory / "zoom_capture.db").scan(path)
        print(f"Indexed {count} archive files.")
        return

    from app import create_app

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    def terminate(signum, frame):
        raise KeyboardInterrupt

    original = signal.signal(signal.SIGTERM, terminate)
    try:
        old_mask = os.umask(0o077)
        try:
            app = create_app(config_path=config_path, db_path=directory / "zoom_capture.db")
            serve_dashboard(app)
        finally:
            os.umask(old_mask)
    finally:
        signal.signal(signal.SIGTERM, original)


if __name__ == "__main__":
    main()
