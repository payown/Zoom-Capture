# Zoom Capture remediation release notes

These notes describe the local remediation branch for staging review.

- **Existing audio survives failed transfers.** The worker validates an exclusive private stage, decodes the audio through its end and checks the byte count before publishing. Same-title recordings and multiple segments receive distinct names. A restart can finish an interrupted publication.
- **Choose host coverage explicitly.** Select individual Zoom user IDs or emails, or choose every active host in the account. Upgraded accounts need this choice before they can archive. The dashboard distinguishes a working token from recording-read permission. Some installations need additional Zoom scopes.
- **Recover missed and delayed work.** Each host has durable UTC coverage and a rotating historical sweep. Pending files can be retried after the original listing date. Size and SHA-256 receipts support repair when an archive is missing or a volume changes.
- **Understand what ran.** Scheduled, manual and retry jobs share one run owner and a persistent job history. The dashboard distinguishes unknown coverage, no recordings, a partial result and a completed job. Stopping scheduling permits the current job to finish.
- **Operate the dashboard by keyboard.** Account selection, form errors, focus return, progress and completion have explicit states. The archive browser lists indexed files and unidentified legacy media. Screen-reader acceptance remains part of staging.
- **Protect the administrative account.** New installations enroll with an owner code from the service computer. Existing password verifiers upgrade after successful login. Secrets are encrypted, sessions use a private per-install key, and remote use requires HTTPS.
- **Review attendance and statistics.** Attendance is opt-in and retention is configurable. Statistics aggregate files into meetings under the correct account. CSV exports protect text fields and the archive confirmation count uses the selected archive root.
- **Installation changes.** Provision a private state directory, supported Python environment, patched FFmpeg and loopback WSGI service. Preserve credentials, archived recordings and an offline backup when upgrading. [Migration guide](MIGRATION-GUIDE.md) · [Rollback guide](ROLLBACK-GUIDE.md)
