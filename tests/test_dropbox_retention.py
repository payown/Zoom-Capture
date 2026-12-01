"""Offline retention recovery across ordinary host edits and process interruptions."""

import os
from pathlib import Path
from unittest.mock import patch

from test_dropbox_archive import DropboxFixture


class DropboxRetentionTests(DropboxFixture):
    def setUp(self):
        super().setUp()
        self.path = self.capture()[1]
        self.cfg.cfg.update(retention="immediate", delete_authorized=True)

    def test_replaced_public_entry_is_retained(self):
        rename = os.rename
        replacement = b"independent host-side recording"
        saved = self.path.with_suffix(".original")

        def move_with_host_edit(src, dst, **kwargs):
            if Path(src) == self.path:
                rename(src, saved)
                self.path.write_bytes(replacement)
            return rename(src, dst, **kwargs)

        with patch("dropbox_archive.os.rename", side_effect=move_with_host_edit):
            job = self.process()
        self.assertEqual(job["status"], "action_required")
        self.assertEqual(saved.read_bytes(), self.audio)
        self.assertEqual((self.root / job["cleanup_slot"]).read_bytes(), replacement)
        self.queue.retry()
        self.assertEqual(self.process()["status"], "action_required")
        self.assertEqual((self.root / job["cleanup_slot"]).read_bytes(), replacement)

    def test_interruption_after_capture_and_revoked_retention(self):
        original = self.queue._confirm_remote
        def stop_after_capture(job, client):
            if not self.path.exists():
                raise SystemExit(91)
            return original(job, client)
        with patch.object(self.queue, "_confirm_remote", side_effect=stop_after_capture):
            with self.assertRaises(SystemExit):
                self.process()
        job = self.job()
        candidate = self.root / job["cleanup_slot"]
        self.assertEqual(candidate.read_bytes(), self.audio)
        self.cfg.cfg["delete_authorized"] = False
        self.queue.reconcile()
        self.assertEqual(self.process()["status"], "action_required")
        self.assertEqual(candidate.read_bytes(), self.audio)
        self.cfg.cfg["delete_authorized"] = True
        self.queue.reconcile()
        self.assertEqual(self.process()["status"], "verified")
        self.assertFalse(candidate.exists())
        self.assertEqual(self.remote.uploads, 1)

    def test_interruption_after_unlink_preserves_new_public_file(self):
        update = self.queue._update
        def stop_before_receipt(key, **fields):
            if "cleaned_at" in fields:
                raise SystemExit(92)
            return update(key, **fields)
        with patch.object(self.queue, "_update", side_effect=stop_before_receipt):
            with self.assertRaises(SystemExit):
                self.process()
        job = self.job()
        self.assertEqual(job["cleanup_phase"], "discarding")
        self.assertFalse((self.root / job["cleanup_slot"]).exists())
        self.path.write_bytes(b"separate local recording")
        self.queue.reconcile()
        self.assertTrue(self.process()["cleaned_at"])
        self.assertEqual(self.path.read_bytes(), b"separate local recording")
