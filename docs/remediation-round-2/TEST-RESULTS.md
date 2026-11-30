# Regression results

## Original revision and corrected source

| Run | Result |
|---|---|
| Baseline `892e82c`, CPython 3.13.3 / SQLite 3.49.1 / FFmpeg 7.1.1 | 95 existing regressions passed across the main run and separately permitted socket smoke. |
| Historical independent observations on baseline | 33 Python checks (15 archive, 12 discovery, 5 operator, 1 shared-root). The real Windows hard-link fixture also passed separately. Six browser observation groups and the canonical 13-view browser run completed. Several passing assertions deliberately demonstrated defects. |
| Frozen source, Windows x64 CPython 3.13.18 / SQLite 3.54.1 WAL / FFmpeg 9.1 | **164/164 passed**, no skips, 138.251 seconds. |
| Frozen source, Windows x64 CPython 3.13.3 / SQLite 3.49.1 DELETE / FFmpeg 7.1.1 | **164/164 passed**, no skips, 133.734 seconds. This runtime is used for rollback-journal compatibility regression. |
| Frozen source, Windows x64 CPython 3.12.16 / SQLite 3.54.1 WAL / FFmpeg 9.1 | **164/164 passed**, no skips, 134.872 seconds. |
| Frozen source, Windows x64 CPython 3.13.18 / SQLite 3.54.1 WAL / FFmpeg 6.1.1 | **164/164 passed**, no skips, 136.182 seconds. Independently reproduced the older decoder's misleading success exit on synthetic media. |
| Frozen Chromium integration | All 17 axe and 320-CSS-pixel states passed with zero automated violations. Three distinct indeterminate contrast targets require measurement. The browser exercised authentication loss by clearing a session cookie, then verified focus, explicit resubmission and downloads. A server test separately exercised timestamp expiry. |
| Actual historical application | Actual isolated `39231d0` authenticated and read the source account, encrypted credentials and prior history at the documented module-adjacent location. The old separate-directory control saw zero accounts and zero history. |
| Dependency, build and runtime checks | All 33 exact PyPI releases returned no active advisories; npm audit reported zero vulnerabilities; hash-locked clean installs and pip check passed. Both current Python variants flagged their two linked OpenSSLs for vendor review. |

The same Python tests are repeated across environments. The 48 archive tests, 27 discovery tests, 5 privacy-maintenance tests and 4 independent restore checks are included in the complete suite. The 14 real subprocess exits at storage boundaries and other assertions are subcases. During development two hard-link exercises needed an independently permitted NTFS temporary directory. The final full Windows runs had native access.

## Reproduce privately

```text
python -m pip install -r requirements-dev-wheels.txt
python -m pip check
python -B -m unittest discover -s tests -v
python -B tools/check_regression_controls.py
python -B -m unittest discover -s tests -p test_archive_integrity.py
python -B -m unittest discover -s tests -p test_discovery_round2.py
python -B -m unittest discover -s tests -p test_state_recovery.py
python -B -m unittest discover -s tests -p test_restore_challenge.py
python -B docs/independent-review/evidence/operator_rehearsal.py OperatorRehearsal.test_legacy_code_restores_only_from_its_actual_state_location
npm ci --ignore-scripts
npx playwright install chromium
npm run test:browser
python tools/check_dependencies.py --include-dev
npm audit
python service.py check-runtime
```

The browser uses the active Python or BROWSER_TEST_PYTHON. To use a locally installed Chromium/Chrome set PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH. The checked Chrome was 158.0.8127.89 with Playwright 1.62.1 and axe-core 4.10.3. The independent historical legacy rehearsal requires Git object 39231d0 and available matching legacy packages on the base interpreter. Use a separate test environment and key copies. The active service has no role in these tests.

## Iteration evidence

The first newer-native integration run executed 132 tests during development and had 23 failures and 27 errors, primarily due to the streamhash output change rejecting valid audio. After decoder correction 150/151 passed. The unchanged worker test exposed stale metadata incorrectly replacing fresh locators. The next Windows candidate passed 158 tests on all three initial configurations. Hosted checking then exposed R2-18 and R2-19. Four additional decoder/comparator safeguards brought the suite to 162 cases. The two permanent R2-20 upgrade regressions brought the release suite to 164. [Independent review](INDEPENDENT-VERIFICATION.md) · [Recording evidence](RECORDING-INTEGRITY.md) · [Recovery](RECOVERY-VALIDATION.md) · [Discovery](DISCOVERY-VALIDATION.md) · [Accessibility](ACCESSIBILITY-VALIDATION.md)

## Hosted checks

The committed GitHub workflow defines six Windows, Linux and macOS/Python 3.12–3.13 combinations and a separate Linux browser job. A matching wheel digest was independently identified for 198 of 198 declared package/target combinations. The recording-integrity candidate `f69d7e1` passed all seven hosted jobs. Windows and macOS each passed 162 tests per Python version. Ubuntu passed 160 per version and skipped two tests that require a case-insensitive filesystem. Hosted Chromium passed all 17 states. Target-native service, proxy, storage, real inventory and human AT remain separate acceptance work. [Hosted verification](https://github.com/payown/Zoom-Capture/actions/runs/46513451693)

The regression sensitivity check runs three existing positive fixtures with deliberately weakened, in-memory mocks for scoped identity, multi-track validation and historical-gap admission. It requires the exact expected assertion failure from each fixture and rejects unrelated errors or skipped tests. All three triggered their expected assertions on Windows and on the hosted Ubuntu 3.13 runner. [Executable controls](../../tools/check_regression_controls.py)

The first hosted browser run reached all 17 accessibility scans and then exposed a real dialog timing defect. After Delete was cancelled, native focus returned early enough for a subsequent Edit request to be discarded by the previous dialog's delayed close event. A deterministic local browser test reproduced the timeout. Synchronous dismissal and secret clearing fixed the sequence; the expanded 17-state Windows browser suite passed. [Initial hosted run](https://github.com/payown/Zoom-Capture/actions/runs/46510513189)

All six Python cells passed on the first hosted run. Windows and macOS executed all 158 cases; on Linux the two case-insensitive filesystem cases were inapplicable. The corrected hosted browser and all three Linux sensitivity controls passed on the next push. One newly assigned Ubuntu 26.04 runner exposed only a Microsoft package index and could not locate FFmpeg before tests began. CI now uses the Ubuntu 24.04 LTS image, reuses installed FFmpeg/ffprobe where present, and logs each runner's actual native inventory. [Browser fix and runner evidence](https://github.com/payown/Zoom-Capture/actions/runs/46511510042)

On the pinned Ubuntu image, FFmpeg 6.1.1 returned exit code zero while logging a damaged second audio track. The synthetic recording retained a nonempty decoded digest. The same result was reproduced with FFmpeg 6.1.1 on Windows. Both production validation and the independent per-track comparator now require an error-free decode. The Linux test passed on both Python versions after the correction. [Failing older-decoder run](https://github.com/payown/Zoom-Capture/actions/runs/46511934621) · [Hosted verification](https://github.com/payown/Zoom-Capture/actions/runs/46513451693)

The receipt-upgrade revision `407b7e8` then passed all seven hosted jobs. Each Windows and macOS job passed all 164 tests. Each Ubuntu job ran 162 and skipped two cases requiring a case-insensitive filesystem. Hosted Chromium passed all 17 states, and the three intentional regression failures occurred at the expected assertions on Ubuntu with Python 3.13. The final documentation revision uses the same application, tests, dependencies and workflow. [Receipt-upgrade regression run](https://github.com/payown/Zoom-Capture/actions/runs/46515169780)
