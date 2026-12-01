# Qualifying a Zoom Capture image

Run these commands on each architecture and on the intended storage before supplying credentials. Save the JSON and image ID with the deployment record. The JSON contains versions, features and checksums. It does not read or print credentials, recording names or download locations.

```sh
docker compose --env-file deployment.env images
docker compose --env-file deployment.env exec -T zoom-capture python service.py check-runtime
docker compose --env-file deployment.env exec -T zoom-capture python container_runtime.py health
```

A zero runtime exit status means the image meets the **staging** checks. A nonempty `blockers` array fails the check and prevents service startup. Review `upstream_version_review` and `staging_tls_disposition` separately before approving production. Run qualification for each replacement image, including a rebuild from the same application revision.

## Build inputs

| Component | Pinned input or check |
| --- | --- |
| Base | Official `python:3.13.18-slim-trixie` multi-architecture manifest `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`. The index includes Linux AMD64 and ARM64. See the [test results](CONTAINER-TEST-RESULTS.md) for executed targets. |
| Operating system | Debian 13. OS installation upgrades the base packages from signed Debian and Debian Security snapshots dated 2026-11-30 23:00 UTC. Package signature verification remains enabled. Historical index expiry is disabled only for those snapshot sources. |
| Python application packages | Binary wheels exclusively, exact pins and SHA-256 from `requirements-wheels.txt`. The build runs `pip check`, then removes pip and ensurepip, including their bundled dependencies. Waitress uses one process and multiple HTTP threads. |
| SQLite | Build stage compiles the official 3.54.1 amalgamation. SHA-256 `0a9c8e34352dad46006aa82836d5383bff9dc6bc9ce5a60553c05aa30e6ad1f9`; vendor SHA3-256 `92281c86e2957f9b9305890f9ac04204caa7b677cc868dc326d942689df28e30`. Runtime contains the shared library and excludes the build compiler. Python must load exactly 3.54.1 with serialized threading. |
| FFmpeg | Official 9.1 signed source distribution, SHA-256 `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433`. Limited MOV demuxing, audio decoding, sample generation and hashing. The runtime includes `ffmpeg` and `ffprobe`. Qualification inventories the binary digest, build flags and audio decoders and checks for AAC, ALAC, MOV input, PCM output and streamhash. |
| TLS | Inventory reports CPython's loaded OpenSSL and the separate OpenSSL embedded in the pinned PyCA wheel. Both must be checked for each image. |

The base digest, signed repository snapshot and locked wheels fix the dependency inputs. Security updates require a new reviewed build. The application image is built locally by default. Preserve the exact image ID for rollback. Docker's recommendations distinguish immutable digest pins from tags, which can change. [Docker build practices](https://docs.docker.com/build/building/best-practices/) · [Debian snapshots](https://snapshot.debian.org/) · [Debian 13 lifecycle](https://www.debian.org/releases/trixie/) · [Python support status](https://devguide.python.org/versions/) · [Waitress deployment](https://flask.palletsprojects.com/en/stable/deploying/waitress/)

## Rebuild evidence

Each native CI job builds the same revision twice with `docker compose build --pull --no-cache` and distinct local image tags. A nonzero comparison fails that architecture's job. Its artifacts contain `rebuild-first.json` and `rebuild-second.json`, plus the two image configuration IDs and root filesystem layer digests in `rebuild-images.json`.

The comparison covers bytes, ownership, permissions and link targets in the installed application and Python package directories. It also covers the Python executable, FFmpeg, ffprobe, native libraries mapped while loading SQLite and both TLS implementations, the system trust bundle, and installed Debian/Python package names and versions. It records SQLite's source identifier and FFmpeg's configuration. The builder passes the UTC epoch of the pinned package snapshot to compilation, skips pip bytecode generation and removes transient apt installation logs.

A passing comparison establishes matching runtime contents for those two builds on the same architecture and hosted runner. OCI timestamps, attestations, layer compression and container configuration serialization can vary between builders. Git SHA tags identify the reviewed application source. An existing registry manifest digest identifies the published image bytes. For local distribution and rollback, preserve the tested image archive and verify its image ID on load. [Docker reproducible builds](https://docs.docker.com/build/ci/github-actions/reproducible-builds/) · [BuildKit reproducibility](https://github.com/moby/buildkit/blob/master/docs/build-repro.md) · [Exact image preservation](UPDATES-AND-ROLLBACK.md)

## Database and media qualification

The Python extension names the exact shared library under `/opt/zoom-capture/lib`. The build reads the running process's library map and checks its SQLite version. This avoids architecture-specific search precedence in the system dynamic loader. Other distribution programs retain their distribution library bindings.

The build imports Python's `sqlite3` module after dynamic library installation. The runtime command records `sqlite_source_id()`, commits a transaction to a disposable file, reopens it and observes WAL. It also reads the bound application's actual journal when the database exists. The guard applies to the library loaded by Python. The distribution's packaged library version is reported separately for OS inventory. SQLite's documented WAL-reset fix is present from 3.51.3 onward; this image uses that fixed branch lineage. [SQLite WAL advisory](https://sqlite.org/wal.html#the_wal_reset_bug) · [Upstream SQLite release files](https://sqlite.org/download.html)

The archive integrity suite decodes every audio track and rejects error-level decoder diagnostics. The build disables network support and automatic third-party library detection. The Debian distribution build used in the initial qualification installed video, display and other libraries outside these workflows. The upstream release tarball's signature verified against the official FFmpeg release key, fingerprint `FCF9 86EA 15E6 E293 A564 4F10 B432 2F04 D676 58D8`. Review new advisories against the actual compiled codec list and the deployed image before acceptance. [FFmpeg release verification](https://ffmpeg.org/download.html#verify) · [FFmpeg security](https://ffmpeg.org/security.html) · [Image scan evidence](IMAGE-SCAN.md)

## TLS staging disposition, 2026-11-30

The upstream version thresholds include OpenSSL 3.5.10 and 4.0.4. The November 24 upstream advisory schedules those releases for December 1. This image's staging gate recognizes exactly CPython OpenSSL 3.5.9 and PyCA OpenSSL 4.0.3 as explicit exceptions when the numeric threshold flags them. The raw findings remain in the inventory. The application uses ordinary HTTPS with certificate validation and Fernet. The four issues in that advisory require DANE-enabled client verification, affected QUIC handling, or CMS/PKCS#7 verification with CRL checking. Those paths are outside these application interfaces. This assessment is limited to the named advisory and the current application code.

Production acceptance remains open pending review of both loaded libraries, newly published advisories, the final-image OS scan and the availability of patched distributions and wheels. Recheck the pinned image and PyCA release after the vendor release. Updating the system OpenSSL package alone leaves the PyCA wheel's bundled OpenSSL untouched. [November 24 OpenSSL advisory](https://openssl-library.org/news/secadv/20261124.txt) · [Debian OpenSSL tracker](https://security-tracker.debian.org/tracker/source-package/openssl) · [PyCA 50.0.2 release](https://cryptography.io/en/latest/changelog/#v50-0-2) · [OpenSSL release downloads](https://openssl-library.org/source/)
