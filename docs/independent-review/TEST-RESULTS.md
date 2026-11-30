# Independent test results

The subject commit passed **95/95 existing Python tests** and its browser harness passed **13 page/dialog states with zero axe violations**. Additional work ran **33 distinct independent Python checks** (15 storage, 12 discovery, five operator, one topology) and **six independent browser observation/control groups**. Several of the new tests intentionally pass when they observe the candidate's defect. Their expected release outcomes are in [New findings](NEW-FINDINGS.md). Counts of overlapping reruns are excluded.

## Revisions, isolation and repeatability

Windows, CPython 3.13.3, native SQLite 3.49.1, FFmpeg 7.1.1, local temporary storage, Chromium-based Chrome. The full regression run used only Git-tracked files from the subject. Focused fixtures supply temporary config, keys, databases, generated audio and synthetic provider responses. Only dependency metadata, published packages and official documentation needed external network access. The HTTP smoke test and browser use a disposable loopback fixture. The checkout's actual private settings, media and services were outside every test. Three reviewers covered separate areas; the primary review checked the cross-area findings against code, criteria and observed results.

```powershell
git status -sb
git rev-parse HEAD
git rev-parse 39231d0
git rev-list --count 39231d0..0067367
git rev-list --count 06e7587..0067367
git log --oneline --reverse 39231d0..0067367
git diff --stat 39231d0 0067367
git diff --check 39231d0 0067367
```

The initial tree was clean. All 74 changed files were traversed, including the 10 remediation documents. The prior audit has 29 tracked files, including its raw evidence and historical test material. Baseline `39231d0` captured the audited working copy, including nine application file changes above `06e7587`. Individual decisions include no-replace publication at `dd4a59d`, per-account discovery at `d051373`, recovery at `174f393`, UI/job feedback at `0eabf4b` and the regression matrix at `b6e8693`. [Per-file review](evidence/change_review.md)

## Existing candidate regression suite

The following PowerShell command sequence produced the full run. The first attempt had one failure in the smoke test because Windows sandbox policy rejected Waitress's private socket. All 95 ran again from a fresh temporary export with loopback enabled and passed in **34.910 seconds**. A separate preparatory export could not be reused across shell sandboxes; export and execution were performed in one process. No application modification was required.

```powershell
$reviewPython = (Resolve-Path '.venv-remediation/Scripts/python.exe').Path
$reviewTemp = Join-Path ([IO.Path]::GetTempPath()) ('zoom-independent-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $reviewTemp | Out-Null
git archive --format zip -o (Join-Path $reviewTemp 'tracked.zip') 0067367
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Expand-Archive -LiteralPath (Join-Path $reviewTemp 'tracked.zip') -DestinationPath (Join-Path $reviewTemp 'source')
Set-Location -LiteralPath (Join-Path $reviewTemp 'source')
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHON_DOTENV_DISABLED='1'
& $reviewPython -B -m unittest discover -s tests -v 2>&1 | Tee-Object -FilePath '../suite.txt' | Select-Object -Last 28
exit $LASTEXITCODE
```

The archive subsets passed 28/28, statistics 6/6, upgrade 1/1 and staging-manifest comparison 1/1. These are included in the 95. The ownership tests use threads and processes sharing one DB. The WSGI smoke test starts the actual isolated service. Unit tests that parse native service definitions or mock Waitress do not exercise boot supervision. [Focused commands and timings](evidence/preservation-review.md)

## Original working-tree characterizations

We also reran all **55 historical behavior checks** against the preserved old revision. In that fixture the 29 recording, 18 operations, five accessibility Python and three JavaScript cases passed. For example, the original lost-update and deleted-predecessor checks assert the presence of the old defect. They establish a baseline without certifying the new code. Each group ran in its own tracked-only temporary baseline export using the following setup and its listed command.

```powershell
$reviewTemp = Join-Path ([IO.Path]::GetTempPath()) ('zoom-original-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $reviewTemp | Out-Null
git archive --format zip -o (Join-Path $reviewTemp 'tracked.zip') 39231d0
if ($LASTEXITCODE) {exit $LASTEXITCODE}
Expand-Archive -LiteralPath (Join-Path $reviewTemp 'tracked.zip') -DestinationPath (Join-Path $reviewTemp 'baseline')
Set-Location -LiteralPath (Join-Path $reviewTemp 'baseline')
$env:PYTHON_DOTENV_DISABLED='1'
$env:PYTHONDONTWRITEBYTECODE='1'
python -I -B docs/audit/tests/recording_probes.py
python -I -B docs/audit/tests/operations.py
python -I -B docs/audit/tests/accessibility.py
node --test docs/audit/tests/dashboard-behavior.cjs
```

## Independent storage, discovery, operations and migration checks

Run from the repository root with both the review venv and a baseline-compatible interpreter available. The operator rehearsal uses the base interpreter with its installed legacy dependencies for the old application's imports. It imports the original Flask routes in a disposable copy and exercises its test client; dispatch and the old listener are never started. The first-start test separately starts the candidate's temporary clock with the provider mocked.

```powershell
& .\.venv-remediation\Scripts\python.exe -I -B docs/independent-review/evidence/preservation_probes.py
& .\.venv-remediation\Scripts\python.exe -I -B docs/independent-review/evidence/preservation_probes.py Preservation.test_restore_hardlinked_equal_content_can_verify_two_receipts
& .\.venv-remediation\Scripts\python.exe -I -B docs/independent-review/evidence/discovery_checks.py
& .\.venv-remediation\Scripts\python.exe -I -B docs/independent-review/evidence/change_shared_root.py
& .\.venv-remediation\Scripts\python.exe -B docs/independent-review/evidence/operator_rehearsal.py
```

| Group | Final result | What it establishes |
|---|---|---|
| Preservation | 14 passed, one sandbox hard-link skip in 15.004 s. The same hard-link case passed separately on authorized local temp storage. All 15 observed. | Repeated child exits, validated-stage/receipt gap, rollback after SQL abort, partial versus complete audio, file identity on restore, stale inventory, descriptor boundaries and incomplete history. |
| Discovery and scheduling | 12/12, 9.492 s | Actual worker and SQLite with mock provider/time. Cases cover missing participant tracks, late pages, old-date loss, cooldown gaps, ownership and a missed dispatch across midnight. |
| Independent state databases | 1/1, 0.564 s | Two writers with different state DBs could both succeed on one root, publishing equal bytes under separate names. The documented deployment assumes one owner. |
| Operator rehearsal | 5/5, 5.868 s | Real legacy login plus config, account, credential, paths, local schedule, DB history and synthetic checksum; generated key loss/wrong key/exact restore; missing-config false success; due first boot; two-process edits. |

Earlier operator-fixture runs encountered an inherited empty Git config environment entry during subprocess launch and a Windows multiprocessing Manager named-pipe error. The final fixture preserves the Git environment and uses a direct two-process barrier. Those setup errors did not demonstrate application defects. [Storage and decoder evidence](evidence/preservation-review.md) · [Discovery case details](evidence/discovery_review.md) · [Operator fixture](evidence/operator_rehearsal.py)

## Browser and accessibility

```powershell
$env:BROWSER_TEST_PYTHON=(Resolve-Path '.venv-remediation/Scripts/python.exe').Path
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH='C:\Program Files\Google\Chrome\Application\chrome.exe'
node tests/browser/check.cjs
node docs/independent-review/evidence/accessibility-workflows.cjs
```

The existing suite covered nine pages and 13 states, keyboard navigation and 320-CSS-pixel reflow. Axe found zero violations. Chrome left the Edit secret hint, Edit host input and Delete confirmation text indeterminate for contrast. The added six observation/control groups exercised first-error focus, actual account deletion, in-modal session expiry, interrupted log polling, JSON versus CSV export and a simulated 61-minute job. Three defects were observed. Test routing simulates selected responses, including expiry. The log recovery and JSON-download controls also used real fixture responses. No synthetic speech or DOM assertion establishes human auditory comprehension. [Browser commands, page inventory and observations](evidence/accessibility-review.md)

## Package and native runtime checks

```powershell
.\.venv-remediation\Scripts\python.exe -B tools/check_dependencies.py --include-dev
npm.cmd audit --registry=https://registry.npmjs.org --package-lock-only --json
.\.venv-remediation\Scripts\python.exe -m pip check
.\.venv-remediation\Scripts\python.exe -c "import sqlite3; print(sqlite3.sqlite_version); print(sqlite3.connect(':memory:').execute('select sqlite_source_id()').fetchone()[0])"
ffmpeg -version
```

On November 30, 2026, PyPI release metadata returned **zero active matches across 31 runtime and two test-only exact pins**. The npm registry returned **zero** known vulnerabilities for its four-dependency locked graph. First attempts were blocked by DNS; the read-only checks succeeded with public registry access. A separate clean installation passed `pip check` with the following commands. Its first sandboxed install could not obtain the packages. The clean online run used the public index, succeeded, and did not change the project environment. [PyPI release metadata](https://docs.pypi.org/api/json/) · [Dependency checker](../../tools/check_dependencies.py)

```powershell
$reviewInstall = Join-Path ([IO.Path]::GetTempPath()) ('zoom-clean-' + [guid]::NewGuid().ToString('N'))
python -m venv $reviewInstall
$reviewPy = Join-Path $reviewInstall 'Scripts/python.exe'
& $reviewPy -m pip --isolated install --disable-pip-version-check --retries 1 --timeout 20 -r requirements-dev.txt --index-url https://pypi.org/simple --quiet
& $reviewPy -m pip check
```

The interpreter returned SQLite 3.49.1, source ID dated February 18, 2025. This falls in the vendor's likely affected range for rare WAL-reset corruption. The program enables WAL and uses independent concurrent connections. The review established the exposure by version and use; it did not reproduce corruption. FFmpeg reported the 7.1.1 Windows essentials build. The required deployment review covers vendor patches or documented backports for the actual service interpreter and executable. [SQLite advisory](https://sqlite.org/wal.html#the_wal_reset_bug) · [FFmpeg security releases](https://ffmpeg.org/security.html)

## Test quality and release evidence still needed

- **Production invariants.** Tests that kill a child at named post-commit hooks genuinely establish recoverability there. They missed the gap between file sync and the SQLite validation record, a second interruption, and the source disappearing. A synthetic decoder fixture can pass a known complete example without proving a bounded recording was received in full.
- **Discovery.** Fixture pagination generally spends no provider time on publication or rehash. A protocol stub can accept a shape the tenant will not produce, and a two-account workload cannot saturate four workers. Compare actual independent inventory/timestamps and observe multi-page behavior under representative load.
- **State and rollback.** The preexisting upgrade test compared copies and checked SQLite integrity. It did not import old code against those files. The inventory test's manually inserted verified receipt proves query semantics without proving bytes exist. Tests restricted to known config files miss the incomplete backup case.
- **Security and accessibility.** Typed exception/assertion tests establish local guards. Operator-controlled proxy/OS logs, backup ACLs, native spreadsheet imports and speech remain external. Static defensive review covered supported network entry points, sessions, CSRF, path handling, key storage, subprocess boundaries and deletion policy. No offensive probes were part of this assessment.
- **Scale and platforms.** A local 300-second mono AAC fixture (2,650,825 bytes) decoded in 0.239 s in the final measurement. This does not size a multi-hour, multi-account job on NAS. Read timeouts bound inactivity, and the decoder has a six-hour process timeout. The fixture cannot measure actual disk-full recovery, power-loss durability, native boot, network share semantics, multi-hour load or AT on the target. [Detailed limits](evidence/preservation-review.md) · [External gates](STAGING-CHECKLIST.md)
