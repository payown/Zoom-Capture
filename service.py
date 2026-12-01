"""Local service entry point and owner-only installation commands."""

import argparse
import logging
import os
import signal
from contextlib import nullcontext
from pathlib import Path

from dotenv import load_dotenv


def dashboard_server_options():
    options = {
        "host": "0.0.0.0" if os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1" else "127.0.0.1",
        "port": int(os.environ.get("ZOOM_CAPTURE_PORT", "5000")),
        "max_request_body_size": 65536,
        "expose_tracebacks": False,
    }
    proxy = os.environ.get("ZOOM_CAPTURE_TRUSTED_PROXY")
    if proxy:
        from ipaddress import ip_address
        try:
            address = ip_address(proxy)
            if address.is_unspecified or address.is_multicast:
                raise ValueError
            proxy = str(address)
        except ValueError:
            raise ValueError("ZOOM_CAPTURE_TRUSTED_PROXY must identify one proxy by its literal IP address.") from None
    elif os.environ.get("ZOOM_CAPTURE_TRUST_LOCAL_PROXY") == "1":
        proxy = "127.0.0.1"
    if proxy:
        options.update(
            trusted_proxy=proxy,
            trusted_proxy_count=1,
            trusted_proxy_headers={"x-forwarded-proto", "x-forwarded-for"},
        )
    return options


def serve_dashboard(app):
    from waitress import create_server

    server = create_server(app, **dashboard_server_options())
    scheduler = app.extensions["scheduler_service"]
    try:
        scheduler.start_service()
        server.run()
    finally:
        server.close()
        scheduler.shutdown()


def reset_owner_password(config):
    """Change an enrolled owner's verifier from an echo-disabled terminal under exclusive ownership."""
    import getpass
    import sys
    import warnings

    from config_manager import ConfigError
    from werkzeug.security import generate_password_hash

    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ConfigError("Use an interactive private SSH terminal with a TTY for owner recovery.")
    if not config.config_path.is_file():
        raise ConfigError("No enrolled installation was found. Use setup-code for a fresh installation.")
    config.verify_database()
    previous = config.get_auth().get("password_hash")
    if not previous:
        raise ConfigError("The dashboard has no enrolled owner. Use setup-code to enroll.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("New dashboard passphrase (12 to 1024 characters, input hidden): ")
            if not 12 <= len(password) <= 1024:
                raise ConfigError("Use a passphrase of 12 to 1024 characters. The owner password was preserved.")
            confirmation = getpass.getpass("Repeat the new dashboard passphrase (input hidden): ")
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise ConfigError("Secure entry was cancelled or unavailable. The owner password was preserved.") from None
    if confirmation != password:
        raise ConfigError("The passphrases differ. The owner password was preserved.")
    if not config.upgrade_auth(previous, generate_password_hash(password)):
        raise ConfigError("Owner authentication changed during recovery. Review the installation and retry.")
    print("Owner passphrase changed. Existing dashboard sessions have expired.")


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
        choices=[
            "serve",
            "serve-paused",
            "setup-code",
            "reset-owner-password",
            "check-config",
            "scan-archive",
            "recover-archive",
            "backup-state",
            "seal-backup",
            "verify-backup",
            "migration-report",
            "check-runtime",
        ],
        default="serve",
        nargs="?",
    )
    parser.add_argument(
        "--destination",
        type=Path,
        help="New private directory used only by backup-state",
    )
    args = parser.parse_args(argv)
    if (args.command == "backup-state") != (args.destination is not None):
        parser.error(
            "Provide --destination only with backup-state, and supply it for every backup-state operation."
        )
    if args.command == "check-runtime":
        if os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1":
            from container_runtime import check_runtime
        else:
            from runtime_check import main as check_runtime

        parser.exit(check_runtime())
    directory = args.state_dir.resolve(strict=True)
    if not directory.is_dir():
        parser.error("State directory must exist.")
    if os.name == "posix" and (
        directory.stat().st_mode & 0o077 or directory.stat().st_uid != os.geteuid()
    ):
        parser.error(
            "Use a private service-owned state directory (mode 0700). See the migration guide."
        )
    if os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1":
        from container_runtime import check_private_state
        check_private_state(directory)
    load_dotenv(directory / ".env", override=False, interpolate=False)
    from config_manager import ConfigManager
    from runtime_secrets import bootstrap_token, signing_key

    config_path = directory / "config.json"
    config = ConfigManager(config_path)
    if (os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1" and config_path.is_file()
            and args.command in ("backup-state", "seal-backup")):
        config.require_encrypted_grants()
    if args.command == "reset-owner-password":
        if os.environ.get("ZOOM_CAPTURE_CONTAINER") != "1":
            parser.error("Run owner recovery from the stopped Compose installation using its service identity.")
        from container_runtime import own_storage

        with own_storage(directory):
            reset_owner_password(config)
        return
    if args.command == "backup-state":
        from state_backup import copy_backup

        copy_backup(directory, args.destination)
        print(
            "Private state copy matches the quiesced source and has been sealed. Protect its manifest separately."
        )
        return
    if args.command in ("seal-backup", "verify-backup"):
        from state_backup import backup_manifest

        backup_manifest(directory, seal=args.command == "seal-backup")
        print(
            "Backup files, SQLite integrity and encrypted account credentials verified."
        )
        return
    if args.command == "setup-code":
        if not config_path.exists() and (
            (directory / "zoom_capture.db").exists()
            or (directory / ".zoom-capture-secrets" / "credentials.key").exists()
        ):
            parser.error(
                "Existing state is missing configuration. Restore the matching backup first."
            )
        if config_path.exists() and config.get_auth():
            parser.exit(1, "Dashboard owner is already enrolled.\n")
        print(bootstrap_token(directory))
        return
    if args.command == "check-config":
        if not config_path.is_file():
            from config_manager import ConfigError

            raise ConfigError(
                "Config is missing. Inspect the backup or initialize a fresh private installation."
            )
        config.verify_database()
        config.ensure_config_exists()
        config.get_accounts()
        config.get_dropbox(secrets=True)
        signing_key(directory)
        print("Configuration and credential keys verified.")
        return
    if args.command == "migration-report":
        import sqlite3
        from contextlib import closing

        with closing(
            sqlite3.connect(
                (directory / "zoom_capture.db").as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            for state, count in db.execute(
                "SELECT disposition, count(*) FROM legacy_import_report GROUP BY disposition"
            ):
                print(f"Legacy configuration items {state}: {count}")
            for item, reason in db.execute(
                "SELECT item,reason FROM legacy_import_report WHERE disposition!='accepted' ORDER BY item"
            ):
                print(f"Review config history item {item}: {reason}")
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='legacy_recording_exceptions'"
            ).fetchone():
                for (row,) in db.execute(
                    "SELECT legacy_rowid FROM legacy_recording_exceptions ORDER BY legacy_rowid"
                ):
                    print(
                        f"Review preserved legacy database row {row}: missing recording or account identity"
                    )
        return
    if args.command in ("scan-archive", "recover-archive"):
        from archive_store import ArchiveStore
        from runtime_check import configure_journal
        import sqlite3
        from contextlib import closing

        path = config.get_settings()["base_archive_path"]
        if not path:
            parser.error("Set an archive directory before scanning.")
        config.verify_database()
        with closing(sqlite3.connect(directory / "zoom_capture.db")) as db:
            configure_journal(db)
        store = ArchiveStore(directory / "zoom_capture.db")
        if args.command == "recover-archive":
            summary = store.recover_archive(path)
            print(
                f"Verified files {summary['total_files']}. Private candidates {summary['candidate_count']}. Pending {summary['pending_count']}."
            )
        else:
            print(f"Indexed {store.scan(path)} archive files.")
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
            container = os.environ.get("ZOOM_CAPTURE_CONTAINER") == "1"
            if container:
                from container_runtime import bind_archive, own_storage, qualify
                from runtime_secrets import encryption_key

            with own_storage(directory) if container else nullcontext():
                if container:
                    # Binding inside create_app safely transitions a pre-upgrade journal.
                    report = qualify(inspect_installation=False)
                    if report["blockers"]:
                        parser.error("Unsupported container runtime: " + ", ".join(report["blockers"]))
                    if report["staging_tls_disposition"]:
                        logging.warning("Runtime has a staging-only TLS advisory disposition. Run check-runtime before production acceptance.")
                    if (config_path.is_file() and config.get_auth() and "FLASK_SECRET_KEY" not in os.environ
                            and not (directory / ".zoom-capture-secrets" / "session.key").is_file()):
                        parser.error("The enrolled installation is missing its signing key. Restore the matching backup.")
                app = create_app(
                    config_path=config_path,
                    db_path=directory / "zoom_capture.db",
                    offline=args.command == "serve-paused",
                )
                if container:
                    encryption_key(directory)
                    app.extensions["scheduler_service"].archive._root("/data/archive")
                    bind_archive(config.load()["installation_id"])
                if args.command == "serve-paused":
                    app.extensions["scheduler_service"].stop()
                serve_dashboard(app)
        except KeyboardInterrupt:
            pass
        finally:
            os.umask(old_mask)
    finally:
        signal.signal(signal.SIGTERM, original)


if __name__ == "__main__":
    from config_manager import ConfigError
    from container_runtime import ContainerError

    try:
        main()
    except (ConfigError, ContainerError) as error:
        raise SystemExit(str(error)) from None
