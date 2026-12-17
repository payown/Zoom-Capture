# Qualifying a Zoom Capture image

Run these commands on each architecture and on the intended storage before supplying credentials. Save the JSON and image ID with the deployment record. The JSON contains versions, features and checksums. It does not read or print credentials, recording names or download locations.

```sh
docker compose --env-file deployment.env images
docker compose --env-file deployment.env exec -T zoom-capture python service.py check-runtime
docker compose --env-file deployment.env exec -T zoom-capture python container_runtime.py health
```

A zero runtime exit status means the image meets the **staging** checks. A nonempty `blockers` array fails the check and prevents service startup. Require an empty `upstream_version_review` array. The December 17 candidate removes the OpenSSL 3.5.9 staging exception. Run qualification for each replacement image, including a rebuild from the same application revision.

## Build inputs

| Component | Pinned input or check |
| --- | --- |
| Base | Official `python:3.13.18-slim-trixie` multi-architecture manifest `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`. The index includes Linux AMD64 and ARM64. See the [test results](CONTAINER-TEST-RESULTS.md) for executed targets. |
| Operating system | Debian 13. OS installation upgrades the base packages from signed Debian and Debian Security snapshots dated 2026-12-16 23:00 UTC. Package signature verification remains enabled. Historical index expiry is disabled only for those snapshot sources. |
| Python application packages | Binary wheels exclusively, exact pins and SHA-256 from `requirements-wheels.txt`. The build runs `pip check`, then removes pip and ensurepip, including their bundled dependencies. Waitress uses one process and multiple HTTP threads. |
| SQLite | Build stage compiles the official 3.55.0 amalgamation. SHA-256 `c3408626159420e3096ff78825648787eb92e3e1250ecbae1ea096cfeb1fd782`; vendor SHA3-256 `d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214`. Runtime contains the shared library and excludes the build compiler. Python must load exactly 3.55.0 with serialized threading. |
| FFmpeg | Official 9.1 signed source distribution, SHA-256 `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433`. Limited MOV demuxing, audio decoding, sample generation and hashing. The runtime includes `ffmpeg` and `ffprobe`. Qualification inventories the binary digest, build flags and audio decoders and checks for AAC, ALAC, MOV input, PCM output and streamhash. |
| TLS | Inventory reports CPython's loaded OpenSSL and the separate OpenSSL embedded in the pinned PyCA wheel. Both must be checked for each image. |

The base digest, signed repository snapshot and locked wheels fix the dependency inputs. Security updates require a new reviewed build. The application image is built locally by default. Preserve the exact image ID for rollback. Docker's recommendations distinguish immutable digest pins from tags, which can change. [Docker build practices](https://docs.docker.com/build/building/best-practices/) · [Debian snapshots](https://snapshot.debian.org/) · [Debian 13 lifecycle](https://www.debian.org/releases/trixie/) · [Python support status](https://devguide.python.org/versions/) · [Waitress deployment](https://flask.palletsprojects.com/en/stable/deploying/waitress/)

## Rebuild evidence

Each native CI job invokes [the OCI export script](../../docker/export-oci.sh) twice for the same committed Git revision, using a fresh BuildKit builder with its own empty cache for each solve. CI imports each export into Docker and verifies that its image ID and filesystem layer IDs match the OCI configuration. Compose lifecycle tests, runtime checks and Trivy scans run against the first imported image. CI compares the two complete OCI archives byte for byte. The architecture job fails on any difference. `oci-first.json` and `oci-second.json` record SHA-256 values for the transfer tar, root index, platform manifest, config and layers. `rebuild-images.json` records the imported Docker IDs.

A second comparison in `rebuild-first.json` and `rebuild-second.json` covers bytes, ownership, permissions and link targets in the installed application and Python package directories. It also covers the Python executable, FFmpeg, ffprobe, native libraries mapped while loading SQLite and both TLS implementations, the system trust bundle, and installed Debian/Python package names and versions. It records SQLite's source identifier and FFmpeg's configuration.

The canonical export pins the BuildKit engine to a multiarchitecture digest, takes the build context from Git, passes the UTC epoch of the Debian snapshot to the frontend and compiler, and rewrites exporter timestamps. It uses fixed gzip settings and normalizes the outer tar headers with GNU tar. The image build omits pip bytecode, transient package-install logs and the host-specific ldconfig auxiliary cache. Attestations and qualification evidence are separate from the canonical architecture payload. CI also runs the standard `docker compose build --pull` command and compares its `rebuild-compose.json` runtime manifest against the canonical build. Ordinary Compose builds use the host's default exporter. Their image IDs can differ. [Docker reproducible builds](https://docs.docker.com/build/ci/github-actions/reproducible-builds/) · [BuildKit reproducibility](https://github.com/moby/buildkit/blob/master/docs/build-repro.md) · [Native results](CONTAINER-TEST-RESULTS.md)

## Export and transfer a canonical image

On a native AMD64 or ARM64 Linux host with Git, Docker Buildx, jq, GNU tar and coreutils, check out the exact reviewed commit and choose a fresh directory outside the checkout. The script exports committed sources from HEAD. It pulls the pinned builder and upstream build inputs. Copy the resulting `zoom-capture.oci.tar` to the same architecture. Obtain the expected archive and config digests through the release record.

```sh
bash docker/export-oci.sh /path/to/new-export
```

On the destination host, set `EXPECTED_ARCHIVE_SHA256` to the 64-character hex digest and `EXPECTED_CONFIG_DIGEST` to the full `sha256:...` image config digest. In the directory holding the archive, verify the bytes and import them using Skopeo. Set the printed tag as `ZOOM_CAPTURE_IMAGE` in the deployment environment and start Compose with `--no-build`.

```sh
(
  set -eu
  printf '%s  zoom-capture.oci.tar\n' "$EXPECTED_ARCHIVE_SHA256" | sha256sum -c -
  tag="zoom-capture:verified-${EXPECTED_CONFIG_DIGEST#sha256:}"
  skopeo copy oci-archive:zoom-capture.oci.tar "docker-daemon:$tag"
  test "$(docker image inspect --format '{{.Id}}' "$tag")" = "$EXPECTED_CONFIG_DIGEST"
  printf 'Verified %s\n' "$tag"
)
```

The transfer archive is platform-specific. Preserve it with the deployment record for exact-image rollback. The operator guide also covers saving an already running Compose image. [Exact image preservation](UPDATES-AND-ROLLBACK.md) · [Skopeo transports](https://github.com/containers/image/blob/main/docs/containers-transports.5.md)

## Database and media qualification

The Python extension names the exact shared library under `/opt/zoom-capture/lib`. The build reads the running process's library map and checks its SQLite version. This avoids architecture-specific search precedence in the system dynamic loader. Other distribution programs retain their distribution library bindings.

The build imports Python's `sqlite3` module after dynamic library installation. The runtime command records `sqlite_source_id()`, commits a transaction to a disposable file, reopens it and observes WAL. It also reads the bound application's actual journal when the database exists. The guard applies to the library loaded by Python. The distribution's packaged library version is reported separately for OS inventory. SQLite's documented WAL-reset fix is present from 3.51.3 onward; this image uses that fixed branch lineage. [SQLite WAL advisory](https://sqlite.org/wal.html#the_wal_reset_bug) · [Upstream SQLite release files](https://sqlite.org/download.html)

The archive integrity suite decodes every audio track and rejects error-level decoder diagnostics. The build disables network support and automatic third-party library detection. The Debian distribution build used in the initial qualification installed video, display and other libraries outside these workflows. The upstream release tarball's signature verified against the official FFmpeg release key, fingerprint `FCF9 86EA 15E6 E293 A564 4F10 B432 2F04 D676 58D8`. Review new advisories against the actual compiled codec list and the deployed image before acceptance. [FFmpeg release verification](https://ffmpeg.org/download.html#verify) · [FFmpeg security](https://ffmpeg.org/security.html) · [Image scan evidence](IMAGE-SCAN.md)

## Runtime package decisions

The build uses the signed snapshot's package relationships and dpkg's dependency checks for the purge. It preserves the fixed service account, the Debian package database, package file lists, OS release data, licenses, CA certificates, Python distributions and native library files. A final stage copies this whole prepared filesystem so removed programs do not occupy earlier image layers. Compare `debian_packages` in the two revisions' `rebuild-first.json` artifacts for the installed delta. In `runtime.json`, `native_dependencies` records the dynamic loader's resolution for the interpreter, its TLS and SQLite extensions, the PyCA extension, ffmpeg and ffprobe. CI exercises the normal administration, restore and recording paths on each platform.

| Component | Decision and dependency |
| --- | --- |
| Package and account administration | Purge APT, libapt-pkg7.0, sqv, debian-archive-keyring, libhogweed6t64, libnettle8t64, libseccomp2, liblz4-1, libxxhash0, adduser, passwd, libsemanage2, libsemanage-common and libsepol2 after creating the user. Their package downloads, signature verification and user management happen during the build. Docker Engine installs the seccomp filter on the host. dpkg-query still supports runtime inventory. |
| Mount and login tools | Purge the standalone mount package. The host manages mounts. Debian marks login protected and util-linux essential. Retain their dependencies, including libsystemd0, libudev1 and liblastlog2-2. The last of these requires Debian's libsqlite3-0. The application always checks its separate SQLite mapping. [util-linux dependencies](https://packages.debian.org/trixie/util-linux) · [liblastlog2 dependencies](https://packages.debian.org/trixie/liblastlog2-2) |
| Perl, terminal and ACL | Debian marks perl-base and ncurses-bin essential. Keep them and the terminal libraries used by Python's console. The SBOM includes libacl1, required by coreutils. It contains no standalone acl package or full Perl distribution. [perl-base](https://packages.debian.org/trixie/perl-base) · [ncurses-bin](https://packages.debian.org/trixie/ncurses-bin) · [coreutils](https://packages.debian.org/trixie/coreutils) |
| Network, shell and media | Keep the two trust bundles, OpenSSL CLI required by ca-certificates, the libc loader and Debian shell essentials. Recovery uses find and df. Build stages isolate compilers, patchelf, make and nasm. FFmpeg disables network protocols and third-party autodetection. curl, wget, an SSH server and the distribution FFmpeg stack are absent from the baseline SBOM. |

Debian slim retains the ABI used by the locked manylinux wheels on AMD64 and ARM64. Alpine uses musl, requiring a separate two-architecture wheel and native validation exercise. Distroless Debian removes shell utilities and has a different Python distribution. Migrating would require replacing the documented diagnostics and requalifying the Python extension and recovery tooling. Copying a manually selected set of libraries into an empty root also risks losing package identity, load-on-demand modules and CA data. Keep the managed Debian filesystem and compare future alternatives on measured reliability, size and reachability. [Official Python variants](https://hub.docker.com/_/python) · [Distroless images](https://github.com/GoogleContainerTools/distroless)

## TLS qualification on December 2, 2026

The [independent OpenSSL reachability assessment](OPENSSL-REACHABILITY.md) maps the affected API to the two qualified libraries, reviews the full 3.5.10 release and records a time-limited exception proposal for operator decision.

| Loaded library | Maintained package evidence | Decision |
|---|---|---|
| CPython `_ssl`, used for all provider HTTPS | Debian trixie lists `libssl3t64 3.5.9-1~deb13u1`. Its changelog imports upstream 3.5.9. The older security-pocket build, `3.5.7-1~deb13u3`, backports September fixes. The tracker still marks November issues and CVE-2026-120666 open on trixie. The snapshot source index had no 3.5.10 trixie build at review. | Keep the signed Debian snapshot. Preserve the upstream review flag for `python_tls` and restrict its offline exception to the measured 3.5.9 runtime and exact reviewed Debian package. |
| PyCA, used to encrypt and decrypt stored grants | PyCA 51.0.0 publishes CPython-compatible manylinux wheels for x86_64 and aarch64 built with OpenSSL 4.1.1. The lock records the official wheel SHA-256 hashes. | Upgrade from 50.0.2 / 4.0.3. Remove the previous PyCA staging exception. Both native jobs require the loaded 4.1.1 backend. |

[Debian package status](https://security-tracker.debian.org/tracker/source-package/openssl) · [Debian changelog](https://metadata.ftp-master.debian.org/changelogs/main/o/openssl/openssl_3.5.9-1~deb13u1_changelog) · [Snapshot versions](https://snapshot.debian.org/package/openssl/) · [PyCA release](https://cryptography.io/en/latest/changelog/#v51-0-0) · [Official wheels](https://pypi.org/project/cryptography/51.0.0/#files)

The December 1 bulletin covers three Moderate issues in 4.0/4.1 (ECH client name validation, re-encoding large ASN.1 objects and TLS server memory growth) and one Low AES-SIV issue that also affects 3.5. OpenSSL released 3.5.10, 4.0.4 and 4.1.1. The updated PyCA wheel contains the fixes. The provider transport uses the 3.5 library, which upstream excludes from all three Moderate issues. Neither the provider TLS client nor Fernet uses the affected AES-SIV calling convention. Media is streamed to disk and checked with the existing offline FFmpeg decoder. [December bulletin](https://openssl-library.org/news/secadv/20261201.txt) · [Individual advisory dispositions](VULNERABILITY-DISPOSITIONS.md#december-1-2026-upstream-review)

The November reachability assessment below still applies to provider TLS. TLS peers supply certificates to CPython, so certificate and hostname validation are an actual trust boundary. The client uses a private Requests session and conventional HTTPS over TCP. The reviewed DANE, QUIC, DTLS, CMS, server-only and caller-supplied PEM-stack prerequisites have no identified path in these calls. The two separately tracked DTLS and base64 issues also remain open in Debian. A source-level prerequisite assessment cannot certify every native code path or substitute for an installed vendor correction. [Provider transport](../../provider_http.py) · [Zoom](../../zoom_transport.py) · [Dropbox](../../dropbox_api.py) · [Independent HTTPS fixtures](../../tests/test_dashboard_proxy.py)

**Decision for both providers: keep the VPS in offline inspection.** The patched wheel closes the credential-storage dependency item. Live Zoom or Dropbox would send bearer credentials over the remaining Debian TLS path. The release requirement for that path is still open. Recheck when trixie publishes a maintained fix or a documented backport covering the relevant advisories. Pin its dated snapshot, measure the loaded library on both architectures and repeat the qualification. Ubuntu host updates cannot replace the Debian library inside the immutable image. [Release blockers](RELEASE-BLOCKERS.md)

The upgrade rehearsal rebuilds the administrator's original commit with its own pinned dependencies, then opens its enrolled synthetic state with the candidate. It verifies the existing password, key bytes, decrypted grants, installation identity, job history, archive hashes and queue receipts, followed by restoration into separate storage. The original schema migration rehearsal also runs. [Upgrade and rollback tests](../../tests/container/upgrade.py)

## Historical TLS staging disposition, November 30 and December 1

The hardened candidate measured **OpenSSL 3.5.9 for CPython and OpenSSL 4.0.3 for PyCA on both architectures**, with 113 trusted CA certificates in the Requests context, peer certificates required and hostname checks active. Both jobs loaded private SQLite 3.54.1, observed WAL and exercised FFmpeg 9.1 on synthetic recordings. The installed-package delta, dynamic dependencies, image sizes and raw evidence are linked from the scan record. [Native run](https://github.com/payown/Zoom-Capture/actions/runs/46576645011) · [Image scan](IMAGE-SCAN.md)

The starting image's AMD64 and ARM64 runtime reports separately measured CPython's `ssl.OPENSSL_VERSION` as **3.5.9** and the PyCA backend's `openssl_version_text()` as **4.0.3**. The latter comes from the cryptography 50.0.2 wheel. A rebuilt image must repeat both measurements. OpenSSL released 3.5.10, 4.0.4 and 4.1.1 on December 1, 2026. At review that day, the Debian tracker listed trixie 3.5.9-1~deb13u1 and the Python package index listed cryptography 50.0.2. The immutable image predates the upstream releases. [OpenSSL timeline](https://openssl-library.org/news/timeline/) · [Official release files](https://openssl-library.org/source/) · [Debian OpenSSL status](https://security-tracker.debian.org/tracker/source-package/openssl) · [PyCA changelog](https://cryptography.io/en/latest/changelog/#v50-0-2)

The Zoom API, OAuth and media requests and Dropbox's OAuth, metadata and upload requests use Requests over TCP with CPython's TLS library. An allowed Zoom redirect starts another HTTPS request with certificate and hostname checks. Provider-controlled certificate chains therefore do reach X.509 verification. The clients disable ambient proxy/netrc configuration. Qualification loads the Requests CA file and records the trust store count, required peer verification and hostname checking. The local HTTPS fixture exercises rejection of untrusted provider certificates. PyCA protects stored credentials with Fernet, which uses AES-CBC and HMAC-SHA256. FFmpeg reads locally staged media with networking disabled. Waitress accepts HTTP behind the loopback port published by Compose. SSH provides transport encryption for the initial dashboard. If an administrator adds an HTTPS proxy, its TLS build and configuration need their own review. [Zoom transport](../../zoom_transport.py) · [Media requests](../../zoom_api.py) · [Dropbox client](../../dropbox_api.py) · [TLS fixtures](../../tests/test_dashboard_proxy.py) · [PyCA Fernet](https://cryptography.io/en/latest/fernet/#implementation)

### November advisory review

OpenSSL rates the twelve November bulletin entries Low. All twelve have vendor-published fixes for the affected branches. The table records the condition that matters for this application. Neither service-user privileges nor authenticated access changes the protocol and algorithm choices in these paths. [November 10 bulletin](https://openssl-library.org/news/secadv/20261110.txt) · [November 17 bulletin](https://openssl-library.org/news/secadv/20261117.txt) · [November 24 bulletin](https://openssl-library.org/news/secadv/20261124.txt)

| Bulletin | Advisory | Function and application assessment |
| --- | --- | --- |
| Nov 10 | CVE-2026-88822 | QUIC peer-address detection. Provider HTTPS uses TCP. |
| Nov 10 | CVE-2026-88823 | AES-GCM-SIV incremental authenticated-data handling. Fernet uses CBC/HMAC and provider TLS uses TLS cipher suites. |
| Nov 10 | CVE-2026-95691 | QUIC handshake retransmission. The application has no QUIC endpoint. |
| Nov 10 | CVE-2026-95692 | AES-GCM-SIV initialization with an unusual nonce length. Provider responses cannot select this API. |
| Nov 10 | CVE-2026-107496 | CMS encryption to an EC recipient certificate. Neither credential storage nor provider certificate verification encrypts CMS messages. |
| Nov 17 | CVE-2026-35190 | TLS 1.3 server configured with a particular Suite B certificate flag. Provider calls have the client role. The dashboard serves HTTP. |
| Nov 17 | CVE-2026-107493 | PEM parsing with an existing caller-supplied information stack. OpenSSL's own TLS trust-store loading passes a null stack. No application code supplies one or imports provider PEM bundles. |
| Nov 17 | CVE-2026-124709 | QUIC server handling rejected streams. There is no such listener. |
| Nov 24 | CVE-2026-84786 | DANE/TLSA client validation. All provider hosts, including redirect targets, use conventional CA and hostname verification. |
| Nov 24 | CVE-2026-107494 | QUIC connection-ID retirement. Requests/urllib3 use HTTP over a stream socket. |
| Nov 24 | CVE-2026-121482 | Signed CMS/PKCS#7 verification with CRL checking. The service does not accept signed messages or enable CRL checking. A TLS peer cannot supply the local CRL store. |
| Nov 24 | CVE-2026-84785 | QUIC receive-stream fragment reassembly. Media reaches the file demuxer over ordinary HTTPS downloads. |

Debian also tracks CVE-2026-95690 for DTLS handshakes and CVE-2026-121481 for large caller-supplied inputs to OpenSSL's base64 API. The providers and dashboard use stream sockets. Application base64 operations use Python's base64 module. Recording bytes are streamed and do not enter that OpenSSL encoding interface. The referenced upstream changes for these two additional entries were still open pull requests at review. Recheck their merge and release status independently. [DTLS tracker and proposed changes](https://security-tracker.debian.org/tracker/CVE-2026-95690) · [Base64 tracker and proposed change](https://security-tracker.debian.org/tracker/CVE-2026-121481)

### Backports and acceptance

The upstream vulnerability register links branch-specific commits for each November entry. For example, the published CVE-2026-107494 corrections are `734c6cd7444b` for 3.5 and `c94e74a0d627` for 4.0. Applying only that correction leaves the other entries open. A local backport would require qualifying a Debian-compatible shared OpenSSL and building a separate two-architecture PyCA wheel with its own reproducible toolchain. The December 1 source releases are available. Qualification of both maintained distribution inputs remains open. Keep the exact vendor pins for synthetic staging. [Upstream vulnerability register](https://openssl-library.org/news/vulnerabilities/) · [3.5 correction](https://github.com/openssl/openssl/commit/734c6cd7444bdbf589bfec917e47598c1b21ddd3) · [4.0 correction](https://github.com/openssl/openssl/commit/c94e74a0d6273109ac86ad98ce42354c60499d1d)

The staging gate identifies only the exact 3.5.9 and 4.0.3 exceptions and preserves both upstream review flags. Production and live-provider acceptance require a dated review of the then-current advisories, signed Debian backport or patched package evidence for the CPython library, and a separately qualified PyCA wheel or documented maintainer decision on its residual risk. Rebuild both architectures, retain the complete scans and check loaded versions, CA validation, authentication, Fernet decryption of existing credentials, recording integrity and recovery before approval. [Release blockers](RELEASE-BLOCKERS.md)
