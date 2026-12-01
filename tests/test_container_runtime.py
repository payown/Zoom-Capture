"""Qualification and storage admission regressions without a running daemon."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from container_runtime import ContainerError, bind_archive, check_mounts, check_private_state, own_storage


class ContainerStorageTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX ownership and permissions")
    def test_insecure_state_file_and_key_links_are_refused(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            config = state / "config.json"
            config.write_text("{}")
            config.chmod(0o644)
            with self.assertRaisesRegex(ContainerError, "private"):
                check_private_state(state)
            config.chmod(0o600)
            check_private_state(state)
            keys = state / ".zoom-capture-secrets"
            keys.mkdir(mode=0o700)
            (keys / "credentials.key").symlink_to(config)
            with self.assertRaisesRegex(ContainerError, "private"):
                check_private_state(state)

    def test_archive_binding_cannot_be_reassigned(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root)
            bind_archive("original", archive)
            bind_archive("original", archive)
            with self.assertRaisesRegex(ContainerError, "different state"):
                bind_archive("different", archive)
            self.assertEqual((archive / ".zoom-capture-installation").read_bytes(), b"original\n")

    def test_mounts_must_be_persistent_local_and_distinct(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            mounts = directory / "mountinfo"
            for records, reason in (
                ("", "Missing persistent mount"),
                (f"1 2 0:3 / {directory} rw - nfs4 server rw", "Unsupported filesystem"),
                (f"1 2 0:3 / {directory} ro - ext4 /dev/vda rw", "read-write"),
                (f"1 2 0:3 / {directory} rw - ext4 /dev/vda ro", "read-write"),
                (f"1 2 0:3 / {directory} rw - ext4 /dev/vda rw\n"
                 f"2 3 0:4 / {directory}/nested rw - tmpfs tmpfs rw", "Nested mounts"),
            ):
                with self.subTest(reason=reason):
                    mounts.write_text(records)
                    with self.assertRaisesRegex(ContainerError, reason):
                        check_mounts([directory], mounts)

    @unittest.skipUnless(os.name == "posix", "POSIX mount ownership and mode")
    def test_overlapping_host_sources_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            first, second = base / "state", base / "archive"
            for path in (first, second):
                path.mkdir(mode=0o700)
            mounts = base / "mountinfo"
            mounts.write_text(f"1 2 0:3 /volume {first} rw - ext4 /dev/vda rw\n"
                              f"2 2 0:3 /volume/child {second} rw - ext4 /dev/vda rw")
            with self.assertRaisesRegex(ContainerError, "overlap"):
                check_mounts((first, second), mounts)

    def test_exclusive_service_locks_and_incomplete_restore(self):
        import container_runtime as runtime

        with tempfile.TemporaryDirectory() as folder:
            paths = {name: Path(folder) / name for name in ("STATE", "ARCHIVE", "LOGS")}
            for path in paths.values():
                path.mkdir()
            with (
                patch.multiple(runtime, **paths),
                patch.object(runtime, "check_mounts"),
                patch.object(os, "geteuid", return_value=10001, create=True),
                patch.object(os, "getegid", return_value=10001, create=True),
            ):
                with own_storage(paths["STATE"]):
                    with self.assertRaisesRegex(ContainerError, "already owns"), own_storage(paths["STATE"]):
                        pass
                (paths["STATE"] / ".restore-incomplete").touch()
                with self.assertRaisesRegex(ContainerError, "Restore is incomplete"), own_storage(paths["STATE"]):
                    pass
                (paths["STATE"] / ".restore-incomplete").unlink()
                (paths["ARCHIVE"] / ".zoom-capture-installation").write_text("existing")
                with self.assertRaisesRegex(ContainerError, "existing installation"), own_storage(paths["STATE"]):
                    pass
