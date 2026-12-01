# Container scan evidence

The native AMD64 and ARM64 jobs scan the exact locally built image with digest-verified Trivy 0.76.2. The workflow saves the complete vulnerability JSON, CycloneDX component inventory and loaded runtime report for 30 days. Its separate secret scan fails on a match and keeps the match text private. The vulnerability gate fails on any HIGH or CRITICAL package finding with an available fix. All severities stay in the report, including advisories without a fix. [CI workflow](../../.github/workflows/container.yml) · [Trivy operating-system coverage](https://trivy.dev/latest/docs/coverage/os/) · [Trivy language coverage](https://trivy.dev/latest/docs/coverage/language/)

## Initial image and corrective changes

Commit `4693cf4182b7492ad8220027fe5ee66d330237c8` produced the following AMD64 Trivy results. The 2,382 rows represent 495 distinct advisory identifiers across 115 named packages. Scanner rows may repeat one source advisory against several binary packages. The secret scan passed. The ARM64 build stopped at the loaded SQLite version assertion before producing an image. [Initial qualification run and artifacts](https://github.com/payown/Zoom-Capture/actions/runs/46543510100)

| Severity | Fix available | No fix reported |
| --- | ---: | ---: |
| Critical | 0 | 10 |
| High | 6 | 383 |
| Medium | 2 | 1,206 |
| Low | 1 | 568 |
| Unknown | 2 | 204 |

* Five fixable HIGH findings came from msgpack, setuptools and urllib3 bundled with the base image’s pip. The SBOM separately showed application urllib3 2.8.0 and installer urllib3 2.7.0. The new image verifies the wheel installation with `pip check`, then removes pip and the bundled ensurepip wheel. Test-only dependencies install on the disposable runner.
* The other fixable HIGH finding was libzstd1. The build upgrades installed Debian packages against signed timestamped repositories. The November 30 snapshot includes patched libzstd1 `1.5.7+dfsg-1+deb13u1`, and patched passwd and login.defs `1:4.17.4-2+deb13u1` on both target architectures. [Debian libzstd advisory](https://security-tracker.debian.org/tracker/CVE-2026-124851)
* Nine CRITICAL binary-package rows identified the same FFmpeg video deband filter advisory. Another 306 HIGH rows appeared across nine Debian FFmpeg packages. The application supplied a fixed MOV audio-validation operation. Replacing the distribution's general-purpose media stack with a pinned upstream build removes the unused decoder, filter and display dependencies. One remaining initial CRITICAL row named libxml2. Use the new image's inventory to evaluate whether any affected package remains installed. [FFmpeg security advisories](https://ffmpeg.org/security.html) · [Debian FFmpeg tracker](https://security-tracker.debian.org/tracker/source-package/ffmpeg) · [Debian libxml2 tracker](https://security-tracker.debian.org/tracker/source-package/libxml2)
* The replacement Python SQLite extension binds to an absolute library path. Both native jobs must verify the loaded version, library map and journal after any architecture-specific packaging change. [Runtime qualification](RUNTIME-QUALIFICATION.md)

## Interpreting scan coverage

The rebuilt images at `229d1ad8f045de6c16a4b8fdc2ba85c76ad633de` both passed the secret and fixable-vulnerability gates. Each architecture had **zero critical**, 53 high, 79 medium, 81 low and 13 unknown findings. None had an available fixed Debian or Python package version in Trivy's report. Those 226 package/advisory rows covered 100 distinct advisory identifiers and 44 packages. CPython loaded the private SQLite 3.54.1 library on both architectures. Their runtime reports recorded OpenSSL 3.5.9 and PyCA OpenSSL 4.0.3. [Rebuilt AMD64 and ARM64 evidence](https://github.com/payown/Zoom-Capture/actions/runs/46544825404)

The 53 high rows covered 13 distinct advisories. Debian's tracker still lists the affected trixie packages as vulnerable. These application-specific dispositions are limited to the shipped Compose configuration and supported administrative workflows. Retain the unfiltered report and review changed packages or workflows before production.

| Affected component | Disposition of high findings |
| --- | --- |
| util-linux | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409 and CVE-2026-78410 concern privileged mount or namespace operations. Compose drops all capabilities, blocks privilege elevation, and mounts storage outside the process. The application and snapshot commands do not invoke mount helpers or nsenter. [Debian util-linux tracker](https://security-tracker.debian.org/tracker/source-package/util-linux) |
| OpenSSL | CVE-2026-107494 and CVE-2026-124709 concern QUIC handling. The application uses ordinary HTTPS and Fernet. The Docker image explicitly reports both OpenSSL implementations for review. [Debian OpenSSL tracker](https://security-tracker.debian.org/tracker/source-package/openssl) · [TLS scope and update gate](RUNTIME-QUALIFICATION.md) |
| SQLite | CVE-2026-119373, CVE-2026-119374 and CVE-2026-119379 concern the distribution library's FTS5 and session changeset code. The application loads the separately measured 3.54.1 library and never imports arbitrary databases or changesets from providers. Other programs launched manually in the container may load the installed Debian library. [Debian SQLite tracker](https://security-tracker.debian.org/tracker/source-package/sqlite3) |
| systemd | CVE-2026-16742 concerns home records managed by systemd-homed. The container runs Waitress under Docker's init process and has a fixed service UID. The SBOM lists systemd libraries. [Debian systemd-homed advisory](https://security-tracker.debian.org/tracker/CVE-2026-16742) |
| ACL | CVE-2026-54369 concerns path-based ACL manipulation by a privileged caller. The service runs unprivileged and uses ordinary file/directory permissions. Keep mount preparation on trusted host paths. [Debian ACL advisory](https://security-tracker.debian.org/tracker/CVE-2026-54369) |
| ncurses and Perl | CVE-2025-69720 concerns the infocmp terminal utility. CVE-2026-9538 concerns Perl Archive::Tar. Zoom Capture does not invoke these parsers. The Python snapshot utility copies and verifies private file trees. [Debian ncurses advisory](https://security-tracker.debian.org/tracker/CVE-2025-69720) · [Debian Perl advisory](https://security-tracker.debian.org/tracker/CVE-2026-9538) |

Distribution advisories apply to the installed distribution packages, including vendor backports. Upstream-compiled FFmpeg and SQLite require a separate upstream advisory review. The SBOM explicitly lists both source releases and their distribution SHA-256 digests. The runtime report measures the actual Python/SQLite/OpenSSL/PyCA/FFmpeg combination inside the image. A remote-storage outage, job interruption or incomplete recording also requires application testing. [SQLite release history](https://sqlite.org/chronology.html) · [FFmpeg release authentication](https://ffmpeg.org/download.html#verify) · [Runtime and TLS disposition](RUNTIME-QUALIFICATION.md)
