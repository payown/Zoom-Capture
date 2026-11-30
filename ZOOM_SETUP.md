# Zoom Server-to-Server OAuth setup

Create and activate an internal Server-to-Server OAuth app for each Zoom account. The account owner or an administrator with appropriate Marketplace and recording privileges must configure its scopes. Copy the Account ID, Client ID and Client Secret into the dashboard's account form on a trusted connection. Cloud recording and audio-only recording must be enabled for the intended hosts if M4A files are expected. [Zoom internal apps](https://developers.zoom.us/docs/internal-apps/) · [Server-to-Server OAuth](https://developers.zoom.us/docs/internal-apps/s2s-oauth/)

## Choose recording hosts

**Selected hosts** accepts explicit Zoom user IDs or email addresses for that account. Prefer stable user IDs where possible. **All active hosts** enumerates the account's active users and pages through their recording lists. Disabled accounts are excluded. Deactivated, deleted, transferred or renamed hosts require an administrator to review the roster and Zoom retention rules. An upgrade requires an explicit coverage selection for each legacy account. [Zoom Users API](https://developers.zoom.us/docs/api/users/) · [Making Zoom API requests](https://developers.zoom.us/docs/api/using-zoom-apis/)

| Granular scope | When the application uses it |
|---|---|
| `cloud_recording:read:list_user_recordings:admin` | Discover and test recording reads for the chosen hosts. |
| `cloud_recording:read:list_recording_files:admin` | Refresh a meeting instance's file locator and recover previously discovered files. |
| `user:read:list_users:admin` | Enumerate the roster for All active hosts. |
| `meeting:read:list_past_participants:admin` | Collect optional attendance after archival, only when the administrator enables it. |

Review the current Marketplace permissions for your account and reactivate the app after changing its grants. Existing classic grants may cover equivalent operations. A successful token grant establishes authentication. The connection test additionally checks whether the intended hosts' recording lists can be read. Media retrieval, CDN redirects and occurrence-specific recovery require actual staging recordings to verify. [Zoom granular scope mapping](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/) · [Meetings and Cloud Recording API](https://developers.zoom.us/docs/api/meetings/)

The worker uses UTC date ranges of at most 28 days, follows pagination, and obtains a fresh expiring token through the account credentials grant. It attaches a bearer only to an approved Zoom media origin. If a staging transfer reports an unapproved redirect, confirm the exact hostname with the tenant administrator and Zoom before adding it to the service's comma-separated `ZOOM_CAPTURE_MEDIA_CDN_HOSTS`. Additional approved CDN redirect hosts receive no bearer. Review regional and government tenant endpoints separately. Never paste tokens, signed locator URLs or private recording information into issue reports.
