# Release blockers for this installation

**December 17 candidate. Keep live credentials on hold.** Both AMD64 and ARM64 Debian security indexes for the December 16 snapshot list [the fixed libssl3t64 package](https://security-tracker.debian.org/tracker/CVE-2026-120666) at `3.5.10-1~deb13u1`. The build requires that package and checks the OpenSSL loaded by Python. [SQLite 3.55.0](https://sqlite.org/releaselog/3_55_0.html) adds query limits and restricts concurrent schema changes on a connection. Verify migrations, WAL and restore behavior with the rebuilt library. Require fresh scans and runtime reports on both architectures, then verify the approved image on the VPS in offline mode. Earlier results below apply to older images.

**December 2 decision: update in offline inspection mode. Hold live Zoom and Dropbox credentials, including narrowly scoped test grants.** PyCA 51.0.0 carries the December OpenSSL fixes. CPython's outbound HTTPS still uses Debian trixie OpenSSL 3.5.9. A supported 3.5.10 package or equivalent documented trixie backport remains outstanding. Both providers depend on that same transport. [TLS evidence and criteria to reopen](RUNTIME-QUALIFICATION.md#tls-qualification-on-december-2-2026) · [In-place update commands](UPDATES-AND-ROLLBACK.md#racknerd-offline-update-from-0491d0c)

The [independent AES-SIV assessment](OPENSSL-REACHABILITY.md) documents exposure, the other fixes in 3.5.10 and conditions for an operator-reviewed exception limited to CVE-2026-120666. Live credentials and provider operations remain on hold.

The administrator reports that revision `0491d0c2770f05a634f7cd118529e982c0d6b520` runs on a dedicated RackNerd Ubuntu 26.04.1 LTS VPS with six cores, 6 GB RAM and 100 GB storage. Docker startup, runtime verification, SSH key authentication, the private tunnel, enrollment, public access restrictions, unauthorized-access checks and initial screen-reader navigation passed there. No live grants have been entered. Target-host evidence for the updated image, an encrypted backup/restore drill, storage and reboot recovery, and broader accessibility acceptance remains outstanding. [VPS checklist](VPS-DEPLOYMENT.md)

Production remains on hold. The original nine external findings still need at least one of the following pieces of evidence. Tests use synthetic local providers and isolated storage. Each release decision must reference the actual [image qualification results](CONTAINER-TEST-RESULTS.md).

| Original finding | Engineering evidence and outstanding acceptance |
|---|---|
| DEP-01 | The final image inventories CPython, the library loaded by Python for SQLite, two distinct TLS libraries, the actual journal, decoder features and OS packages. Confirm vendor dispositions, current image scan and target image digest. |
| ARC-01 | Offline multi-host, multi-account and delayed discovery are regression-tested. Match the granted hosts and recording IDs to an independent tenant inventory. |
| ARC-09 | Fixtures cover expired media URLs, refreshed credentials, durable retry and provider backoff. Verify fresh locator recovery, a 120-second Retry-After and visible unrecoverable identities against the authorized tenant. |
| SEC-11 | Tests scope bearer credentials to approved HTTPS origins. Verify actual regional/CDN delivery and redirect policy without logging credentials or signed locators. |
| OPS-05 | Compose owns the service restart policy, scheduler and filesystem locks. Prove reboot, power/storage interruption, real free-space alerts and recovery on the target machine. |
| SEC-02 | Enrollment requires the owner code. For SSH-only deployment verify host keys, loopback binding, closed public IPv4/IPv6 dashboard port and owner sign-in through the tunnel. For an optional HTTPS proxy also verify its TLS chain, HSTS, trusted peer and origin isolation externally. |
| SEC-04 | Path confinement and exclusive write probes protect pre-existing files in tests. Verify actual mount identities, symlink rejection, parallel path tests, ACLs and independent backup/restore on the target volume. |
| UI-01 | Browser keyboard, focus, reauthentication and Dropbox setup are exercised. Complete real NVDA, JAWS and VoiceOver workflows including failures and restoration. |
| SEC-08 | Automated export protections and private downloads have fixture coverage. Import the synthetic CSV using the administrator's intended spreadsheet applications and locale. |

Dropbox has a separate acceptance gate for the actual OAuth app, namespace, large upload, quota handling, stable-ID reconciliation, remote hashes and approved cleanup. Until independently verified, keep all local media and retain the provider originals under the site's policy. [Dropbox acceptance](DROPBOX-ACCEPTANCE.md) · [Staging checklist](PRODUCTION-CHECKLIST.md) · [Historical tracker](../remediation-round-2/FINDINGS.json)
