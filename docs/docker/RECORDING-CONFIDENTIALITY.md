# Dashboard confidentiality and route inventory

Zoom Capture has one dashboard owner. That owner can administer every connected Zoom account and the Dropbox destination. There is no participant login or per-meeting access grant. The production Compose service has no web route for audio, archive file downloads, raw backups, temporary files, database files, container inspection or server-side owner recovery.

## Registered routes

Each row covers a Flask rule. Every GET also supports HEAD. Flask supplies OPTIONS for every row, subject to the same access boundary. Owner means an unexpired signed cookie with an active server-side session for this installation. All writes, including login and setup, require the browser's CSRF token. Public routes still require accepted transport and host settings. The logout redirect follows a successful POST. A direct anonymous API request returns 401; a protected page redirects to the local login or first-use setup page.

| Method | Route | Access | CSRF | Information returned | File access or administrative operation |
|---|---|---|---|---|---|
| GET | `/static/<path:filename>` | Public | No | Allowlisted shipped CSS/JS assets | Read approved asset |
| GET | `/api/csrf` | Public | No | Current browser's CSRF token | None |
| GET | `/login` | Public | No | Sign-in form or setup redirect | None |
| POST | `/api/login` | Public | Required | Generic result | Start owner session with password |
| GET | `/setup` | Public | No | Enrollment form or login redirect | None |
| POST | `/api/setup` | Public | Required | Enrollment result | Claim first owner with local code and new password |
| POST | `/logout` | Owner | Required | Login redirect | Revoke current session |
| GET | `/` | Owner | No | Scheduler, coverage, account counts, archive and Dropbox summary | Read status |
| GET | `/getting-started` | Owner | No | Setup milestones derived from local settings, job history and verification counts | Read setup progress |
| GET | `/archive` | Owner | No | Indexed objects, dates, legacy entries and recovery candidates | Read inventory |
| GET | `/accounts` | Owner | No | Account names, identifiers and host selection | Read accounts |
| GET | `/settings` | Owner | No | Directories, schedule, time zone and retention | Read settings |
| GET | `/logs` | Owner | No | Log viewer and date controls | Read log viewer |
| GET | `/manual-run` | Owner | No | Account selection and date controls | Read job controls |
| GET | `/stats` | Owner | No | Statistics page and export controls | Read statistics |
| GET | `/api/accounts` | Owner | No | Masked account list and edit revisions | Read accounts |
| POST | `/api/accounts` | Owner | Required | Created masked account | Add Zoom account |
| GET | `/api/accounts/<account_id>` | Owner | No | Masked account and edit revision | Read account |
| PUT | `/api/accounts/<account_id>` | Owner | Required | Updated masked account | Edit account and credentials |
| DELETE | `/api/accounts/<account_id>` | Owner | Required | Empty success response | Delete account |
| PATCH | `/api/accounts/<account_id>/toggle` | Owner | Required | Updated masked account | Change eligibility |
| POST | `/api/accounts/<account_id>/test` | Owner | Required | Discovery/access summary or generic error | Test Zoom connection |
| GET | `/api/settings` | Owner | No | Settings and edit revisions | Read settings |
| PUT | `/api/settings` | Owner | Required | Updated settings | Change schedule, retention or paths |
| POST | `/api/settings/test-paths` | Owner | Required | Writability result | Create directory and temporary probe |
| GET | `/api/logs/<log_date>` | Owner | No | Bounded log text, offsets, rotations | Read daily log |
| GET | `/api/logs/<log_date>/download` | Owner | No | Complete selected daily log or rotation | Download log file |
| POST | `/api/manual-run` | Owner | Required | Job and account identifiers | Start archive job |
| GET | `/api/status` | Owner | No | Schedule, job progress, failures and coverage | Read job state |
| POST | `/api/scheduler/start` | Owner | Required | Action result | Enable scheduler |
| POST | `/api/scheduler/stop` | Owner | Required | Action result | Pause scheduler |
| GET | `/api/stats/summary` | Owner | No | Aggregate meeting, file and account counts | Read statistics |
| GET | `/api/stats/meetings` | Owner | No | Filtered meeting data | Read meeting metadata |
| GET | `/api/stats/daily` | Owner | No | Daily aggregates | Read statistics |
| GET | `/api/stats/topics` | Owner | No | Topics by frequency | Read meeting titles |
| GET | `/api/stats/by-account` | Owner | No | Statistics and account names | Read statistics |
| GET | `/api/stats/meeting-types` | Owner | No | Meeting type distribution | Read statistics |
| GET | `/api/stats/participants` | Owner | No | Attendance summary | Read attendance |
| GET | `/api/stats/export` | Owner | No | Generated CSV or JSON attachment | Export selected records |
| GET | `/dropbox` | Owner | No | Destination settings, queue, receipts and reconciliation | Read Dropbox archive |
| GET | `/oauth/dropbox/callback` | Public | No | Static return instructions at the exact loopback origin, without reading or setting a session | No exchange or state change |
| GET | `/api/dropbox/status` | Owner | No | Paginated report, pending bytes and counts | Read queue and receipt metadata |
| POST | `/api/dropbox/authorization` | Owner | Required | Dropbox authorization URL, public app key and PKCE challenge | Prepare OAuth flow |
| POST | `/api/dropbox/connect` | Owner | Required | Revision and connection result | Exchange single-use code and store grant |
| POST | `/api/dropbox/disconnect` | Owner | Required | Revision and disconnect result | Remove local grant and disable uploads |
| POST | `/api/dropbox/test` | Owner | Required | Access and quota result | Check destination, optionally write a test file |
| POST | `/api/dropbox/settings` | Owner | Required | Revision and settings result | Change destination, upload and retention policy |
| POST | `/api/dropbox/retry` | Owner | Required | Retry acknowledgement | Requeue eligible failures |
| POST | `/api/dropbox/reconcile` | Owner | Required | Reconciliation acknowledgement | Request remote inventory check |
| POST | `/api/dropbox/retry-ambiguous` | Owner | Required | Retry acknowledgement | Authorize retry of one uncertain upload |

## Enrollment, sessions and operator recovery

### Authorization evidence

The independent offline review enumerated 42 protected rules from the installed Flask application. Fresh anonymous clients received 401 or the local login redirect on all 107 method-and-rule checks, including Flask's HEAD and OPTIONS handling. All 23 separate byte-range requests were denied. None of the fixture markers appeared in response bodies or headers. The authenticated owner received 200 from all 23 GET handlers, retrieved the intended account and log, and could export meeting data. The archive has no recording download endpoint.

Permanent regression coverage compares the human-reviewed inventory above with Flask's runtime map. It exercises owner GETs and all protected writes, including mocked provider and scheduler actions, against synthetic accounts, meeting data, failed archive entries, a recovery candidate, Dropbox queue records, media and logs. The suite also checks closed sessions, enrollment races, direct requests to private filenames and browser headers. A separate review executed 29 offline transfer, transport, Dropbox dashboard and owner recovery tests. [Route matrix](../../tests/test_recording_confidentiality.py) · [Dropbox action tests](../../tests/test_dropbox_dashboard.py) · [HTTPS proxy tests](../../tests/test_dashboard_proxy.py)

Four changes followed the review. Enrollment codes expire, logout revokes the browser session on the server, static delivery accepts only shipped asset names and rejects linked entries, and the Docker path test enforces the configured mount before creating its probe. The SSH and dual-stack checks exercise a disposable Linux host. A real VPS firewall, public proxy, Dropbox ACL, or previously distributed copy requires its own verification.

### Password and session lifecycle

Run `setup-code` in the service container. Each generated code expires after 15 minutes. Concurrent valid codes authorize a single first-owner claim under the configuration lock. Enrollment closes immediately on success. After an upgrade, generate a fresh code if setup is pending. The password accepts 12–1024 characters and uses a salted scrypt verifier. A successful legacy login upgrades its verifier. Sign-in and enrollment each allow ten requests per source IP per minute. The limiter uses process memory, so clients sharing a tunnel or proxy address can share its allowance. Wait one window before trying again. Recovery uses the stopped service's local interactive terminal and the storage owner lock. There is no web password-reset workflow. [Recovery commands](SECURITY.md#recover-a-forgotten-dashboard-passphrase)

Each login receives an independent random identifier. The private configuration stores its digest and absolute 12-hour expiry. Logout revokes that session, including other copies of its cookie. Other signed-in devices remain active. Password reset clears all sessions. An upgrade from the previous cookie format requires signing in again. Restoring both the registry and signing key can restore the snapshot's still-unexpired sessions. Reset the owner password on the stopped restored instance before opening access. Backups and their independent witnesses require restricted storage. [Restore procedure](BACKUP-AND-RESTORE.md)

## Recording and credential boundaries

The archive page reads indexed metadata. The only application route that streams a stored file selects a daily log by eight ASCII digits plus an optional numeric rotation. The log reader rejects links, reparse points and multiply linked files and checks the opened file identity. The export handler generates an attachment from database queries. The production image contains only explicitly included public assets and runs with a read-only root filesystem. Never configure a second web server to serve the data mounts, repository, backup destination or directory indexes. Rendered pages, downloads and errors carry `Cache-Control: no-store`. Previously downloaded files, browser extensions, screen captures and owner-saved CSVs are under the recipient's control.

Server response serializers mask stored Zoom secrets and Dropbox tokens. The owner sees account identifiers, client IDs, host information, paths and job status. Developer tools can observe a secret or authorization code the owner submits during entry. Avoid collecting request bodies, cookies or tokens in proxy logging, browser traces or support bundles. Zoom downloads keep signed locators in memory and strip bearer authorization on cross-host redirects. Dropbox API and token calls use fixed HTTPS origins and decline redirects. Health is a container command; the application supplies no public diagnostic or environment endpoint.

## Dropbox privacy and staging acceptance

A Dropbox copy inherits Dropbox access at its destination. Zoom meeting passwords, sign-in restrictions and participant permissions do not transfer. Use a new **App Folder** in a dedicated account, or have an administrator verify a chosen private destination before uploads. The app asks for `account_info.read` (identity/space), `files.metadata.read` (folder, inventory and receipt checks) and `files.content.write` (uploads and an optional write test). It has no sharing scope, link-creation, invitation or permission-edit operation. Existing members, shared links, team policies, administrators, synchronized devices and backup custodians can independently have access. Inspect folder membership, inherited grants, existing links and team/external sharing settings in Dropbox. Recheck after moves or policy changes. Keep Zoom originals and verified local media during acceptance. [Dropbox setup](DROPBOX-SETUP.md) · [RackNerd installation and ingress checks](VPS-DEPLOYMENT.md)
