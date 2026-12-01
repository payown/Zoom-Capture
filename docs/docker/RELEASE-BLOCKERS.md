# Release blockers for this installation

Production remains on hold. The original nine external findings still need at least one of the following pieces of evidence. Tests use synthetic local providers and isolated storage. Each release decision must reference the actual [image qualification results](CONTAINER-TEST-RESULTS.md).

| Original finding | Engineering evidence and outstanding acceptance |
|---|---|
| DEP-01 | The final image inventories CPython, the library loaded by Python for SQLite, two distinct TLS libraries, the actual journal, decoder features and OS packages. Confirm vendor dispositions, current image scan and target image digest. |
| ARC-01 | Offline multi-host, multi-account and delayed discovery are regression-tested. Match the granted hosts and recording IDs to an independent tenant inventory. |
| ARC-09 | Fixtures cover expired media URLs, refreshed credentials, durable retry and provider backoff. Verify fresh locator recovery, a 120-second Retry-After and visible unrecoverable identities against the authorized tenant. |
| SEC-11 | Tests scope bearer credentials to approved HTTPS origins. Verify actual regional/CDN delivery and redirect policy without logging credentials or signed locators. |
| OPS-05 | Compose owns the service restart policy, scheduler and filesystem locks. Prove reboot, power/storage interruption, real free-space alerts and recovery on the target machine. |
| SEC-02 | Enrollment requires the owner code. Loopback publishing, exact proxy peer, Host controls, HTTPS/CSRF and Secure cookies have application tests. Verify the deployed TLS chain, HSTS and isolation of the origin externally. |
| SEC-04 | Path confinement and exclusive write probes protect pre-existing files in tests. Verify actual mount identities, symlink rejection, parallel path tests, ACLs and independent backup/restore on the target volume. |
| UI-01 | Browser keyboard, focus, reauthentication and Dropbox setup are exercised. Complete real NVDA, JAWS and VoiceOver workflows including failures and restoration. |
| SEC-08 | Automated export protections and private downloads have fixture coverage. Import the synthetic CSV using the administrator's intended spreadsheet applications and locale. |

Dropbox has a separate acceptance gate for the actual OAuth app, namespace, large upload, quota handling, stable-ID reconciliation, remote hashes and approved cleanup. Until independently verified, keep all local media and retain the provider originals under the site's policy. [Dropbox acceptance](DROPBOX-ACCEPTANCE.md) · [Staging checklist](PRODUCTION-CHECKLIST.md) · [Historical tracker](../remediation-round-2/FINDINGS.json)
