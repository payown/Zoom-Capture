# Docker qualification record

## Container hardening and provider-boundary checks

At `9a7e0ce7742171733303c2d55396a5b8cb788aaa`, both native Linux runners passed the production Compose confinement checks, SIGKILL recovery, disk exhaustion, offline Dropbox commit reconciliation, authentication, cold backup/restore and two-image rollback. Each passed 221 application tests with two platform skips. Each produced byte-identical independent OCI exports and a matching ordinary Compose runtime manifest. The image and source secret checks passed. Trivy's vulnerability JSON and SBOM included all 72 installed Debian packages and all 31 pinned Python distributions on each architecture. [Native qualification and artifacts](https://github.com/payown/Zoom-Capture/actions/runs/46576645011) · [Unfiltered evidence and counts](IMAGE-SCAN.md)

The six regression jobs each ran 221 tests across Python 3.12 and 3.13 on Linux, Windows and macOS. Linux and Windows skipped two platform-specific cases per job. The Chromium jobs exercised 19 keyboard, WCAG and narrow-screen views against the standalone and container fixtures. The three regression controls detected the expected deliberately broken behaviors. An independent Windows run from a clean Git export also completed 221 tests with two skips. Human speech output, Pi thermal/load performance, VPS network exposure and tenant acceptance still require the actual deployment environment. [Cross-platform and browser results](https://github.com/payown/Zoom-Capture/actions/runs/46576644920) · [Administrator actions](REMAINING-USER-ACTIONS.md)

Independent review found that Requests prepared a subsequent request even with automatic redirects disabled, and that state-only backup commands needed the same plaintext-grant check as a complete Docker snapshot. The corrected provider session leaves redirect bodies unread, rejects ambient credentials/cookies and gives the media downloader sole control over redirects. The review also split secret checks from SBOM processing and added a gate for lost package coverage. The native and regression runs above include these corrections.

The workstation used for this change runs Windows and has no local Docker CLI. Native Linux GitHub runners build and execute the production image separately for AMD64 and ARM64. The workflow retains the actual runtime inventory, CycloneDX SBOM and all-severity Trivy JSON per successful build for 30 days. Keep a private copy of the evidence with the selected image ID when approving a host.

## First candidate

At `4693cf4182b7492ad8220027fe5ee66d330237c8`, AMD64 built and reported CPython 3.13.18, SQLite 3.54.1 with WAL, Python OpenSSL 3.5.9, PyCA OpenSSL 4.0.3, Expat 2.9.0 and FFmpeg 7.1.5. The containerized Chromium run passed. ARM64 correctly refused a different loaded SQLite library. The AMD64 image scan found six fixable High package/advisory matches. Native regressions and the AMD64 image suite detected restored keys inheriting broader POSIX permissions when a caller used a permissive umask. The first lifecycle simulation also exposed an incomplete fake provider. This candidate failed qualification. [Docker run](https://github.com/payown/Zoom-Capture/actions/runs/46543510100) · [Native regressions](https://github.com/payown/Zoom-Capture/actions/runs/46543510140)

The follow-up binds CPython's SQLite extension to the exact built library, verifies the library mapping, creates backup files explicitly with mode 0600, and exercises the fake provider through the real scheduler before running its Docker interruption test.

## Second candidate

At `229d1ad8f045de6c16a4b8fdc2ba85c76ad633de`, both architectures passed image build, loaded-runtime qualification and the image vulnerability/secret scan gate. The application and its verification fixtures used the same source-built FFmpeg 9.1. During actual container backup, SQLite retained journal sidecars after the last read-only connection. The original snapshot tool refused to seal this state. The subsequent fix takes both service locks, asks SQLite itself to checkpoint committed work, closes the database and verifies the resulting cold copy. A permanent test kills a process after a WAL commit and checks that the committed row survives in the sealed, verified snapshot. [Docker run](https://github.com/payown/Zoom-Capture/actions/runs/46544825404) · [Native regressions](https://github.com/payown/Zoom-Capture/actions/runs/46544825418) · [Scan evidence and dispositions](IMAGE-SCAN.md)

## Successful two-architecture recovery and upgrade rehearsal

At `54908ae2930a28234e36dabc7b1e98189701da40`, both native Linux jobs passed the complete Compose lifecycle, including a forced stop, offline recovery, a stopped backup, restoration on empty storage and private-terminal owner recovery. Both passed the two-image upgrade and rollback rehearsal. The old image recovered its original job history, keys, encrypted account grants, verified media and upload queue. Recordings added after the upgrade remained available in the preserved newer archive. Each final image ran 214 Python tests with two platform skips and no failures. The AMD64 Chromium suite passed all 19 tested views. The image scans returned the same severity counts as the second candidate. [Docker qualification](https://github.com/payown/Zoom-Capture/actions/runs/46545712528) · [Cross-platform regressions](https://github.com/payown/Zoom-Capture/actions/runs/46545712531)

## Filesystem exhaustion and independent rebuilds

At `71c1a0080090c47c01e44559e3e603649f05767a`, AMD64 and ARM64 each exhausted a dedicated 272 MiB memory-backed filesystem after a synthetic download started. The kernel reported ENOSPC with zero bytes free. Each test preserved the prior recording checksum and 4,096 bytes of recoverable partial content, refused a new download while full, then recovered and verified two recordings after freeing space. The real Compose lifecycle and two-image upgrade and rollback also passed on both architectures. [Native qualification run and artifacts](https://github.com/payown/Zoom-Capture/actions/runs/46546607471)

Two independent, uncached builds of this revision on each architecture produced identical installed application and runtime manifests on that architecture. The SHA-256 values were `73bb264682d48f3f4859d339a3dee0420f12d722cf868c6099ca96fe9bf19dc5` for AMD64 and `a815aa794a7251f44b3a5cbc45dcf0a4be59618f9b7de513cb2659def5f5707b` for ARM64. For deployment, record the actual image identity separately. [Rebuild evidence scope](RUNTIME-QUALIFICATION.md#rebuild-evidence)

The standard suite on this revision exposed a timing dependency on the Windows 3.12 runner. The five-account ordering test started a ten-second deadline before recording validation. The revised test captures the committed account identities when each simulated attendance call enters. It checks that all five recordings are already verified when four attendance readers occupy the worker pool. [Windows test result](https://github.com/payown/Zoom-Capture/actions/runs/46546606794)

## Complete canonical image comparison

At `600932f56983f54ea9139493c16d923b453cbe29`, two fresh builders per architecture produced byte-identical complete OCI transfer archives. CI imported the first archive, checked the image configuration digest and all 17 filesystem layers, and ran the scan, runtime, lifecycle, restore, rollback, storage-pressure and regression suites on that image. All seven cross-platform and accessibility regression jobs also passed. [Native qualification and per-platform evidence](https://github.com/payown/Zoom-Capture/actions/runs/46548266657) · [Cross-platform results](https://github.com/payown/Zoom-Capture/actions/runs/46548266864)

| Architecture | Complete transfer archive SHA-256 at this revision |
|---|---|
| Linux AMD64 | `ca162dca5e2e8f920cf389584fa67db864277afd3a3904179241e0858d782871` |
| Linux ARM64 | `300e4ea74238effea038b76a131ff64127c737c12706ac96bef3bf5037e2a14b` |

For later revisions, select the successful push of the exact Git SHA and download the corresponding `image-evidence-amd64` or `image-evidence-arm64` artifact. `oci-first.json` records the archive, image configuration, manifest and layer digests. `oci-second.json` records the second build. The application revision is included in the image, so each new commit requires its own digests. [Qualification runs](https://github.com/payown/Zoom-Capture/actions/workflows/container.yml?query=branch%3Acodex%2Fproduction-remediation)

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
