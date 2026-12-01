# Container scan evidence

## Hardened candidate

The native jobs at `9a7e0ce7742171733303c2d55396a5b8cb788aaa` measured the results below. Both architectures produced identical advisory/package/version tuples, including every fix field. Their 208 rows affected 39 named packages. No fixed stable package was reported. The 92 distinct IDs comprised 13 high, 35 medium, 40 low and 4 unknown advisories. [Candidate run](https://github.com/payown/Zoom-Capture/actions/runs/46576645011) · [Individual decisions](VULNERABILITY-DISPOSITIONS.md)

| Critical | High | Medium | Low | Unknown | Total | Distinct IDs |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 49 | 75 | 78 | 6 | 208 | 92 |

| Platform | Docker image bytes | OCI transfer bytes | Trivy layer bytes | OCI manifest SHA-256 |
| --- | ---: | ---: | ---: | --- |
| AMD64 | 136,479,668 | 48,107,520 | 141,541,888 | `a8f85dd42cdf2ac57578fac7a566af44953af2df95560dbc19490d38e48ea4f1` |
| ARM64 | 159,116,984 | 48,701,440 | 164,251,136 | `7ba9e7e7c735dfa0b5ef40d5ccd516793e55cc1331e0e1ec15478b0754c5b2e9` |

The installed package inventories changed from 87 to 72 Debian packages. The purge removed `adduser`, `apt`, `debian-archive-keyring`, `libapt-pkg7.0`, `libhogweed6t64`, `liblz4-1`, `libnettle8t64`, `libseccomp2`, `libsemanage-common`, `libsemanage2`, `libsepol2`, `libxxhash0`, `mount`, `passwd`, `sqv`. Every retained Debian package kept the same version. The Python package inventories were also identical. Four high-severity package rows disappeared with the mount helper. All 13 high advisory identifiers remain on other binaries from their source packages. Seven libseccomp IDs and one apt ID left the image entirely. The full package manager metadata remains in the image.

Both native runtime inventories measured CPython 3.13.18, SQLite 3.54.1 with WAL, FFmpeg 9.1, CPython OpenSSL 3.5.9 and PyCA OpenSSL 4.0.3. Certificate and hostname verification were enabled. The exact application-loaded libraries and SBOM identify where separate upstream advisory review is required.

The candidate bundle includes both unmodified scans and SBOMs, runtime and OCI identifiers, scanner version/database metadata and size measurements. Its SHA-256 is `e00f2990970eb4c472842a242b52175eb862f682aaefc130184adb4ce15edf27`. Use the succeeding commit's qualification artifacts to identify its own revision-labelled image. [Hardened reports and SBOMs](evidence/candidate-46576645011.zip)

## Final hardening baseline

The original qualification and the fresh review both built `05bf7c3144c3fff16860f1197d35618e562eed33`. The two native jobs produced identical OCI archives for their respective architectures across the two runs. The table counts package/advisory matches for one architecture. Both architectures reported the same rows, package versions, severity and fix availability within each run. The 100 distinct identifiers included 13 high-severity identifiers across the 226 rows. No row reported an available fixed package.

| Evidence | Critical | High | Medium | Low | Unknown | Total | Distinct IDs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Original run](https://github.com/payown/Zoom-Capture/actions/runs/46549519388) | 0 | 53 | 79 | 81 | 13 | 226 | 100 |
| [Fresh unchanged baseline](https://github.com/payown/Zoom-Capture/actions/runs/46575374472) | 0 | 53 | 76 | 84 | 13 | 226 | 100 |

The scanner's severity for CVE-2026-84785 changed from medium to low on `libssl3t64`, `openssl` and `openssl-provider-legacy` between these runs. The affected bytes and versions stayed the same. The fresh baseline's unique IDs comprised 13 high, 35 medium, 41 low and 11 unknown advisories. Each inventory contained 123 CycloneDX components, and Trivy matched 44 named binary packages. Both jobs passed the secret, runtime, lifecycle and rebuild checks. [Individual vendor dispositions](VULNERABILITY-DISPOSITIONS.md)

| Architecture | Baseline OCI manifest SHA-256 | Baseline image bytes (Trivy `Metadata.Size`) |
| --- | --- | ---: |
| AMD64 | `c29b4ec0ea47d039feeadd29234299914d92b90898d7cfbe8bf208557da7383a` | 168,863,744 |
| ARM64 | `3b32ccc83c2946209777974c304262fe0ddc612f4995e019c749df6d1c8e9994` | 192,920,064 |

These repository archives preserve the complete unfiltered `vulnerabilities.json`, CycloneDX `sbom.json`, loaded `runtime.json` and `oci-first.json` from each architecture, byte for byte. The ZIP timestamps are normalized. Each scan's image configuration identifier matches its OCI report. [Original reports and SBOMs](evidence/original-46549519388.zip) · [Fresh baseline reports and SBOMs](evidence/baseline-46575374472.zip)

An archive-aware pre-push Gitleaks review flagged eight generic-key matches in the four original and baseline vulnerability reports. Both reported locations in each JSON are copies of the public Python release-signing-key fingerprint `7169605F62C751356D054A26A821E680E5FA6305`, in the base image environment and build history. The official Dockerfile publishes the same value. All report bytes are retained and the scanner has no exception for this value. The CI image secret checks are separate and passed. [Official Python base Dockerfile](https://github.com/docker-library/python/blob/master/3.13/slim-trixie/Dockerfile)

```sh
cd docs/docker/evidence
printf '%s  %s\n' 9b74f4aca2bbecbffe36c94a511d4256df7ac9c92fe997014a35ab8e60daa368 original-46549519388.zip \
                 5e09d56e73488e33e028f671c8348576e577054e3ceec5ff86a44afe812bab70 baseline-46575374472.zip | sha256sum --check
```

## Scanner coverage

The native AMD64 and ARM64 jobs scan the exact locally built image with digest-verified Trivy 0.76.2. The workflow retains the full vulnerability JSON, CycloneDX inventory, scanner database metadata, loaded runtime report, image size and OCI identifiers for 30 days. It compares the installed Debian packages and locked application wheels with the scanner and SBOM inventories. Independent secret checks cover committed sources, image layers and image configuration. They return a failing status on a match and keep match text private. All severities stay in the vulnerability JSON. The gate fails on every critical finding and on high findings with an available fixed package. A separate check requires a disposition for every observed advisory ID. [CI workflow](../../.github/workflows/container.yml) · [Trivy operating-system coverage](https://trivy.dev/latest/docs/coverage/os/) · [Trivy language coverage](https://trivy.dev/latest/docs/coverage/language/)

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
