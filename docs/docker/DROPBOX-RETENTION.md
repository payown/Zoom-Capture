# Local recording retention

The default **Keep all verified local recordings** preserves the published local copy after upload. **Disable automatic local cleanup** also leaves every local recording in place. Either can be used while evaluating the remote archive.

| Dashboard choice | Effect |
| --- | --- |
| Keep all verified local recordings | Preserve local copies indefinitely. |
| Keep for a number of days after Dropbox verification | Consider a recording for cleanup after its first successful Dropbox verification plus 1–3650 days. |
| Remove after Dropbox verification | Consider a recording for cleanup once remote verification succeeds. |
| Disable automatic local cleanup | Suspend cleanup while uploads and verification continue. |

For either removal policy, select **I authorize automatic removal of eligible verified local recording copies** and **Save Dropbox settings**. The checkbox requires a fresh decision on each save. Switching to a keep policy revokes permission for subsequent removals.

Before removing a published local file the worker moves it into a private sibling directory named `.zc-retention-*` and records the cleanup phase in SQLite. It checks the captured file’s identity, checksum and length against its local receipt, retrieves fresh metadata by Dropbox file ID, and checks revision, expected path, size and content hash. The current account, app, folder and deletion policy must still allow removal. Pending or failed transfers, private staging files, changed local files, moved remote recordings and uncertain ownership require preservation or review. The ledger retains the recording and its remote receipt after cleanup.

Dropbox can lose a file through account closure, administrative action, corruption, a later edit or expiration of deleted-file history. Keep a separate backup on independently controlled storage before enabling local deletion. A point-in-time verification cannot guarantee Dropbox availability after that check. Orders to delete a local copy do not trigger remote deletion. [Backup and restore](BACKUP-AND-RESTORE.md) · [Recovery and reconciliation](DROPBOX-RECOVERY.md)
