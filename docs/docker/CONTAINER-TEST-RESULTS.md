# Docker qualification record

The workstation used for this change runs Windows and has no local Docker CLI. Native Linux GitHub runners build and execute the production image separately for AMD64 and ARM64. The workflow retains the actual runtime inventory, CycloneDX SBOM and all-severity Trivy JSON per successful build for 30 days. Keep a private copy of the evidence with the selected image ID when approving a host.

## First candidate

At `4693cf4182b7492ad8220027fe5ee66d330237c8`, AMD64 built and reported CPython 3.13.18, SQLite 3.54.1 with WAL, Python OpenSSL 3.5.9, PyCA OpenSSL 4.0.3, Expat 2.9.0 and FFmpeg 7.1.5. The containerized Chromium run passed. ARM64 correctly refused a different loaded SQLite library. The AMD64 image scan found six fixable High package/advisory matches. Native regressions and the AMD64 image suite detected restored keys inheriting broader POSIX permissions when a caller used a permissive umask. The first lifecycle simulation also exposed an incomplete fake provider. This candidate failed qualification. [Docker run](https://github.com/payown/Zoom-Capture/actions/runs/46543510100) · [Native regressions](https://github.com/payown/Zoom-Capture/actions/runs/46543510140)

The follow-up binds CPython's SQLite extension to the exact built library, verifies the library mapping, creates backup files explicitly with mode 0600, and exercises the fake provider through the real scheduler before running its Docker interruption test.

## Second candidate

At `229d1ad8f045de6c16a4b8fdc2ba85c76ad633de`, both architectures passed image build, loaded-runtime qualification and the image vulnerability/secret scan gate. The application and its verification fixtures used the same source-built FFmpeg 9.1. During actual container backup, SQLite retained journal sidecars after the last read-only connection. The original snapshot tool refused to seal this state. The subsequent fix takes both service locks, asks SQLite itself to checkpoint committed work, closes the database and verifies the resulting cold copy. A permanent test kills a process after a WAL commit and checks that the committed row survives in the sealed, verified snapshot. [Docker run](https://github.com/payown/Zoom-Capture/actions/runs/46544825404) · [Native regressions](https://github.com/payown/Zoom-Capture/actions/runs/46544825418) · [Scan evidence and dispositions](IMAGE-SCAN.md)

## What the tests exercise

| Area | Repeatable evidence |
|---|---|
| Fresh installation | Build final image, admit the three empty bind mounts, read nonsecret health, enroll with owner code, authenticate, enforce CSRF and verify the persisted initial pause. |
| Lifecycle | Restart and recreate the service. A competing container shares the same state and archive and must exit. Missing and invalid mount fixtures must fail. |
| Local preservation | A manual request reaches a fake Zoom client through the real scheduler. Kill the container at the durable validation boundary, remove access to the original recording, recreate, recover and compare SHA-256. Offline regressions add shorter playable audio, multitrack damage, same-name identities, historical gaps, ENOSPC during publication and interrupted DB updates. |
| Dropbox | A simulated outage leaves a durable queue. Kill the container after the mock remote commit but before its SQLite receipt. Recover using byte count, Dropbox block hash and stable ID. A second upload fails the test. Native regressions cover token renewal, rate limits, quota, sessions, conflicts, movement, remote modification and retention interruptions. |
| Recovery | Back up the stopped state, archive and logs. Restore to fresh storage, rebind witnessed identities and verify the account, history, checksums and Dropbox receipt. Wrong-key, altered-backup and mismatched-archive tests fail closed. |
| Accessibility | Chromium exercises the containerized application using a disposable loopback fixture. Keyboard, axe and narrow-screen tests cover 19 states, including Dropbox settings and PKCE instructions. The three previously indeterminate dialog text targets measured 14.90:1 for the tested CSS colors. Human speech and spreadsheet-reader checks remain open. |
| Security | A real local TLS proxy test exercises Waitress, trusted headers and hosts, enrollment, Secure cookies, CSRF, session expiration, credential submission and authorized downloads. CI image scans include secrets, OS packages and Python components. |

The service and provider fixtures use disposable credentials, accounts and generated audio. Hosted container termination exercises process loss on local runner storage. Physical host power loss, site backups, real HTTPS endpoints, live provider behavior and native screen-reader use require target evidence. [Production checklist](PRODUCTION-CHECKLIST.md)
