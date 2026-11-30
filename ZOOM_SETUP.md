# Zoom Server-to-Server OAuth setup

Create and activate an internal Server-to-Server OAuth app for each Zoom account. The account owner or an administrator with appropriate Marketplace and recording privileges must configure its scopes. Copy the Account ID, Client ID and Client Secret into the dashboard's account form on a trusted connection. Cloud recording and audio-only recording must be enabled for the intended hosts if M4A files are expected. [Zoom internal apps](https://developers.zoom.us/docs/internal-apps/) · [Server-to-Server OAuth](https://developers.zoom.us/docs/internal-apps/s2s-oauth/)

## Choose recording hosts

**Selected hosts** accepts explicit Zoom user IDs or email addresses for that account. Prefer stable user IDs where possible. **All active hosts** enumerates the account's active users and pages through their recording lists. Disabled accounts are excluded. Deactivated, deleted, transferred or renamed hosts require an administrator to review the roster and Zoom retention rules. An upgrade requires an explicit coverage selection for each legacy account. [Zoom Users API](https://developers.zoom.us/docs/api/users/) · [Making Zoom API requests](https://developers.zoom.us/docs/api/using-zoom-apis/)

| Granular scope | When the application uses it |
|---|---|
| `cloud_recording:read:list_user_recordings:admin` | Discover and test recording reads for the chosen hosts. |
| `cloud_recording:read:list_recording_files:admin` | Read the occurrence's recording files, including separate participant audio, confirm missing file sizes and refresh expired download links. |
| `user:read:list_users:admin` | Enumerate the roster for All active hosts. |
| `meeting:read:list_past_participants:admin` | Collect optional attendance after archival, only when the administrator enables it. |

Review the current Marketplace permissions for your account and reactivate the app after changing its grants. Existing classic grants may cover equivalent operations. A successful token grant establishes authentication. The connection test additionally checks whether the intended hosts' recording lists can be read. Media retrieval, CDN redirects and occurrence-specific recovery require actual staging recordings to verify. [Zoom granular scope mapping](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/) · [Meetings and Cloud Recording API](https://developers.zoom.us/docs/api/meetings/)

The worker uses UTC date ranges of at most 28 days, follows pagination, and obtains a fresh expiring token through the account credentials grant. It attaches a bearer only to an approved Zoom media origin. If a staging transfer reports an unapproved redirect, confirm the exact hostname with the tenant administrator and Zoom before adding it to the service's comma-separated `ZOOM_CAPTURE_MEDIA_CDN_HOSTS`. Additional approved CDN redirect hosts receive no bearer. Review regional and government tenant endpoints separately. Never paste tokens, signed locator URLs or private recording information into issue reports.

## Check discovery coverage

Zoom can return a meeting's mixed audio and separate participant M4A tracks. The worker reads occurrence details when the list count indicates additional files or a completed M4A lacks a usable size or locator. The optional attendance setting controls collection of participant reports. Recording tracks follow the configured host coverage regardless of that setting. The worker drains the provider's continuation pages before downloading audio, and saves occurrence IDs and pending ranges in the private state database. Signed download URLs and page tokens remain in memory. [Zoom recording API](https://developers.zoom.us/docs/api/meetings/) · [Zoom pagination](https://developers.zoom.us/docs/api/pagination/)

Review **Coverage gaps** on the dashboard after a partial or unknown run. A range can remain pending after it falls outside the normal rolling search. A removed host's known gaps and pending recordings stay visible. Confirm the intended immutable host ID and the recording's disposition in the Zoom portal. If the host returns to configured coverage, run reconciliation again. Compare the intended host roster, occurrence UUIDs and individual file IDs against a tenant inventory before accepting coverage. A file that Zoom never exposed to an authorized endpoint may require recovery from the host or a separate backup.

Failed scheduled dispatch retains its due date. When several daily deadlines pass, one reconciliation run can cover the pending dates. The worker completes the queued accounts' audio passes before starting optional attendance. Search the archive by the M4A segment's UTC date, which can differ from the meeting start date. Older receipts may only have the recorded day. Use the identified meeting and file details in the portal to investigate uncertain times or unavailable source sizes.
