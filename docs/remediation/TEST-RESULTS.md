# Local regression evidence and readiness assessment

**Decision for this branch.** The original audit rated the application 27/100. The staging candidate earns 80/100 using the original controls and weights. The remaining evidence needs real Zoom permissions and retention behavior, the target filesystem and supervisor, and blind administrators using their screen readers. [Original assessment](../audit/EXECUTIVE-SUMMARY.md) · [External acceptance](PRODUCTION-VALIDATION.md)

## Corrected behavior

Tests ran on November 30, 2026, on Windows with CPython 3.13.3, locally generated media, temporary SQLite databases, disposable keys and fabricated provider responses. The final Python run used a separate virtual environment installed from the exact dependency pins. The browser drove the real Flask routes and JavaScript on a temporary loopback server. The HTTP service smoke test separately started the supported Waitress entry point.

**95/95 Python regressions passed**, with no failures, errors or skips (34.247 seconds on the final dependency set). The Windows loopback startup and teardown test additionally passed five consecutive isolated runs. **13/13 browser states passed** the keyboard/workflow assertions and 320 CSS-pixel reflow check. The test drove nine pages, three account dialogs, and a terminal partial-job view. It recorded no unhandled application JavaScript errors or external application requests.

Chrome 158.0.8127.89, Playwright 1.62.1 and axe-core 4.10.3 reported **zero automated violations** using WCAG 2.0, 2.1 and 2.2 level A/AA tags. Axe could not determine contrast for three elements in two modal states (the Edit Account secret hint and host textarea, and the Delete Account confirmation paragraph). Verify those visually on the target platform. The statistics table headers were initially scanned before their data arrived. A subsequent scan waited for the expected account, topic and date scope and completed with no rule flagged for review on Statistics. No human screen-reader session was performed. [Browser suite](../../tests/browser/check.cjs) · [Manual checklist](ACCESSIBILITY-VALIDATION.md)

| Area | What the permanent checks exercise |
|---|---|
| Publication and recovery | Equal-sized distinct identities, multiple segments, no-replace publication, failed incoming transfers, renamed paths, truncated and empty media, decode through EOF, stage collisions, OS process exit, competing processes, recovery before/after filesystem publication and SQLite commit, preservation of prior checksums. |
| Discovery and provider | Selected hosts and account roster, continuation pages, failed partial pages, token renewal, permission failures and cooldowns, delayed files, missed daily runs and sparse historical windows, canonical host changes, stable identities and safe handling of media URLs. All Zoom responses were controlled fixtures. |
| Worker and operations | Durable job ownership, parallel accounts, one-owner admission across threads and processes, Stop/Start, stale owners, DST gaps and folds, date boundaries, log rotation, write failures, partial/empty/unknown outcomes and account success timestamps. |
| Configuration and migration | Missing keys, invalid configuration, concurrent edits, normalized names, original encrypted credentials, disabled accounts, retained JSON and SQLite history, repeat migration, SQLite backup/restore into a separate directory and unchanged synthetic legacy file. |
| Authentication and dashboard | Owner enrollment, key isolation, CSRF, legacy password upgrade, expiry and reauthentication in a second tab, secure-cookie behavior, settings conflict detection, path probes, optional attendance retention, exact account/date scope in statistics and exports, bounded rotated log reads, indexed archive freshness. |
| Acceptance tools | Offline set and receipt comparison, independent decode and private mismatch reporting. The service and fixtures were created for these tests and shut down afterward. |

## Reproduce in an isolated checkout

Use CPython 3.12 or 3.13 with a new virtual environment. Put a supported FFmpeg build on PATH. Run from the repository root using the virtual environment's interpreter. The Node packages are development-only. The local Chrome run selected the installed executable with PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH and the virtual environment's python.exe with BROWSER_TEST_PYTHON.

```text
python -m pip install -r requirements-dev.txt
python -m pip check
python -B -m unittest discover -s tests -v
npm ci --ignore-scripts
npx playwright install chromium
npm run test:browser
npm audit
python tools/check_dependencies.py --include-dev
```

Individual phases used the same unittest discovery command with a filename pattern, including test_archive*.py, test_worker*.py, test_configuration.py, test_statistics.py, test_web.py, test_upgrade.py, test_inventory_view.py, test_staging_manifest.py and test_service*.py. JavaScript syntax was checked using node --check. Python source was checked using Ruff. The credential-free CI workflow defines Linux, macOS and Windows jobs for 3.12/3.13 and a Linux headless Chromium job. Only the local Windows execution was observed.

## Historical observations, intermediate failures and independent review

- The 55 historical characterizations include 29 recording, 18 operation and eight dashboard checks. Baseline recording and operations characterizations ran before the fixes. Several passing assertions deliberately establish loss, incorrect reporting or inaccessible behavior. Their historical results remain in the audit. Corrected tests live under tests/. [Original commands and cases](../audit/TEST-RESULTS.md)
- Before discovery expanded, 17 archive correction tests passed. Additional tests exposed an exclusive-stage name collision, stale receipts after the provider changed size, and restart/relocation behavior. The expanded archive suite passed 28 tests on Windows. Hard exits occurred in disposable child processes. Full-system power loss was outside this run.
- New transport/discovery tests initially failed on the old interfaces or behavior. Corrected cases exercised false empty results, pagination and canonical host continuity. Tests now distinguish a delayed retry, a persistent permission denial and a known empty interval.
- The configuration regressions initially found three failures among five cases. After correction, all eight passed, including transaction isolation and conflicting Unicode names. The initial statistics assertions exposed historical migration/count defects. Two test cleanup failures on Windows required closing fixture database handles. A further receipt-count test first observed a stale verified count of one where zero was expected. All six corrected statistics cases passed. A ciphertext created with the original PyCA 43.0.3 decrypted in the clean 50.0.2 environment using a generated test key.
- The early integrated run passed 84 of 86 cases. The two failures identified missing page structure and account names embedded in inline handlers. After the template changes, all 14 expanded Flask contract tests passed. The inventory-freshness regression failed against a dashboard that displayed zero counts without a completed scan and passed after the timestamp change.
- Independent review identified daily and rotated log entries that could refer to a different file. Corrected tests exercise refusal before writing and preservation of the original bytes. The reviewer also checked lock ownership, issued file identities, restart boundaries, concurrent form edits, exact-job polling, UTC log dates and archive-read cost.
- Windows sandbox socket restrictions initially prevented the real HTTP smoke test from binding its disposable loopback port. The authorized loopback test passed. One later 95-test run reported 94 passes and a Windows sharing violation while cleaning up the disposable scheduler lock. The initial rerun passed 95/95. The smoke test now launches the actual virtual-environment interpreter using CPython’s Windows multiprocessing convention, waits for its exit and explicitly verifies release of the scheduler lock. Five isolated repetitions and the final integrated run passed. A process check found no surviving service launched for that temporary state. The first real browser run rejected the test runner's inline axe script under the application's Content Security Policy. The harness was changed to serve the installed test asset from the fixture origin. The next scan found two chart containers with labels on a generic element. After the charts were given an accessible group role, both violations cleared. The final browser run also verified that credential tests and job submission retain keyboard focus, and that per-file failure details survive without flooding the live region.
- A local filesystem inventory of 1,000, 10,000 and 20,000 files took 412 ms, 5.18 s and 13.33 s respectively. Median indexed dashboard summaries over five reads took 1.59, 7.15 and 15.47 ms. These are observed local costs. Recording decode, quota behavior and production-volume scans need separate capacity checks.
- Public PyPI version metadata for all 31 pinned production distributions and both final Python test-only releases reported zero active advisories. Extending the check to the development environment found eight distinct advisories on the earlier Soup Sieve pin. It was upgraded to 4.1.3 and the final suites were rerun. pip check found no broken requirements. npm audit reported zero known vulnerabilities in the locked browser-test dependency graph. The deployment still requires a maintained system decoder. The locally installed FFmpeg 7.1.1 was used only with synthetic media. [Advisory-by-advisory review](DEPENDENCY-REVIEW.md)

## Revised score

Credits are 0, ½ or 1 per original control in the original order. The category score is the mean of its four credits, multiplied by 100. The overall score weights those means before rounding. Local and simulated checks earn credit only for the behavior they exercise.

| Category | Weight | Original | Revised | Credits | Evidence and limits |
|---|---:|---:|---:|---|---|
| Recording completeness | 19% | 12.5 | 75 | ½, 1, 1, ½ | Stable intended hosts, late files, paginated fixtures, catch-up and historical windows. Live inventory agreement and source retention remain open. |
| Download integrity | 16% | 37.5 | 87.5 | 1, 1, 1, ½ | Streaming, byte/media validation, no-replace publication and receipt recovery on the local volume. Verify the target filesystem. |
| Failure recovery | 12% | 12.5 | 87.5 | 1, 1, 1, ½ | Transient and durable retries, process death and synthetic repair. Validate restored production-storage copies. |
| Zoom API integration | 8% | 50 | 75 | 1, 1, ½, ½ | Token/page/error fixtures plus official API contracts. Tenant grants and media delivery remain staging work. |
| Scheduling reliability | 8% | 37.5 | 100 | 1, 1, 1, 1 | Local dispatch, time-zone boundaries, restart and exclusive run locks exercised with threads and processes. |
| Configuration reliability | 6% | 37.5 | 87.5 | 1, 1, 1, ½ | Atomic writes, transaction locks, synthetic old configurations and restore rehearsal. Actual backup/key recovery needs acceptance. |
| Security | 13% | 25 | 62.5 | 1, ½, ½, ½ | Local owner enrollment and session isolation. Confirm deployed TLS/proxy, storage ACLs, secret rotation and OS hardening. |
| Accessibility | 6% | 25 | 62.5 | 1, 1, ½, 0 | Browser names, structure, focus and programmatic live regions. Actual speech and independent end-to-end operation are untested. |
| Operational visibility | 4% | 25 | 100 | 1, 1, 1, 1 | Job activity, scoped counts, account success and saved reports after restart all exercised locally. |
| Performance | 2% | 50 | 75 | 1, ½, 1, ½ | Streaming, indexed summaries and bounded account concurrency. Production media I/O and provider quotas remain unmeasured. |
| Maintainability | 2% | 50 | 87.5 | 1, 1, 1, ½ | Separated worker/transport/publication logic, injectable fixtures and pinned dependencies. Native deployment remains outstanding. |
| Automated test coverage | 2% | 0 | 87.5 | 1, 1, 1, ½ | Permanent unit, integration and fault tests, plus CI definitions. The remote OS/Python matrix has not run in this session. |
| Deployment reliability | 2% | 25 | 75 | ½, 1, 1, ½ | Private service templates, clean Windows installation, live loopback WSGI and durable run ownership. Native boot and storage recovery remain outstanding. |

The weighted totals are **27.375 → 80.375**, rounded to **27 → 80**. Every critical preservation condition remains a release gate regardless of this score. [Per-finding dispositions](FINDINGS-STATUS.md) · [Screen-reader acceptance](ACCESSIBILITY-VALIDATION.md) · [Remaining risks](REMAINING-RISKS.md)
