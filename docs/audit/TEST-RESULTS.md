# Test results and reproducibility

**Baseline.** November 30, 2026, `main` tracking `origin/main`, commit `06e75871020704d6efad4c58185082f2449f0a04`. The working tree is the audit target. Baseline status showed unstaged modifications to `.gitignore`, `app.py`, `scheduler.py`, `templates/base.html`, `templates/dashboard.html` and `zoom_api.py`; untracked source was `stats_collector.py`, `stats_manager.py` and `templates/stats.html`. No staged changes were reported. Five commits were reachable and the checkout was not shallow. Fingerprints of all 25 baseline project files and the two private configuration files were retained for comparison, without printing private contents or their checksums.

**Environment.** Windows NT 10.0 build 26300, AMD64, PowerShell, CPython 3.13.3, SQLite 3.49.1, Git 2.56.1.windows.1, Node 26.13.1, pip 25.3 in the host environment. Available tools included pytest 8.3.2, coverage 7.10.4, Ruff 0.12.9, Bandit 1.9.4, pip-audit, FFmpeg/ffprobe 7.1.1. The OS version came from .NET because the sandbox denied CIM access. The OS version string does not establish the Windows marketing edition. Only CPython 3.13 was executed. [Dependency and scanner details](SECURITY-REVIEW.md)

## Executed functional checks

| Execution | Result | Interpretation |
|---|---|---|
| Original project tests | 0 collected | No project tests or CI workflows existed at baseline. No baseline test passed or failed. |
| Offline recording suite, installed packages | 29/29, 0 failed or skipped; 1.859 s uninstrumented | Real synthetic AAC, independent FFmpeg decode, Mutagen validation, HTTP fixtures, SQLite, clock/date boundaries, filesystem errors and isolated child termination. |
| Offline operations suite, installed packages | 18/18, 0 failed or skipped; 1.761 s instrumented | Real Flask test client and scheduler callbacks, actual file locks, SQLite, scheduling control flow, concurrent mutation, DST and migration. |
| Fresh Windows Python 3.13 install from requirements | pip check reported no broken requirements | 32 resolved distributions. Exact freeze and installed-environment inventory are separate evidence. [Fresh freeze](evidence/fresh-environment.txt) |
| Recheck on fresh dependencies | Same 18/18 operations cases (1.259 s) and 29/29 recording cases (2.396 s) | Includes fresh APScheduler 3.11.3, Flask 3.1.3, Requests 2.34.2 and Mutagen 1.48.1. These are repetitions of 47 distinct cases. |
| Performance and independent controls | Completed | Measured 1,000, 10,000 and 20,000 files, 1/5/10/20 accounts, paginated results, large logs, SQLite and generated media. A second process independently confirmed the config lost update; a fresh scheduler was the working control for the stopped executor. [Measurements](PERFORMANCE-REVIEW.md) |
| Static checks | Ruff 14 diagnostics; Bandit 6 alerts | See triage below. Warnings and benign source patterns are counted separately from confirmed findings. |
| Accessibility template and JS fixtures | 5/5 Python cases and 3/3 JavaScript cases | Eight rendered pages, form names, contrast calculations, account selection and stale polling; eight additional distinct cases. [UI evidence](ACCESSIBILITY-REVIEW.md) |
| Headless browser with axe | 8 pages + 3 dialogs; 3 affected elements in 2 views | Contrast on two Statistics controls and one Logs paragraph. Keyboard test confirmed missing Edit/Delete focus restoration. One Statistics rule was inconclusive; no screen reader was run. [Browser evidence](evidence/browser-observations.json) |
| Public dependency metadata | 33 installed packages and 32 fresh packages checked | PyPI/OSV date-scoped, alias-deduplicated matches: installed 27 across 10 packages; fresh 19 across two. Published affected builds are separate from application reachability. [Advisory evidence](evidence/dependency-advisories.json) |
| Reachable Git history | Five commits, 37 distinct blobs | The count-only scan found zero matches for the checked credential patterns. This cannot certify absence of all historical secrets. [Security methodology](SECURITY-REVIEW.md) |

A passed characterization means actual behavior matched the observation. Several observations assert that the application lost a file, accepted invalid media, or showed incorrect health. The critical acceptance tests in the remediation plan must invert those assertions before release.

### Defects and controls observed

- **Completeness.** A delayed eligible file and multi-day outage fell outside subsequent queries; sparse months ended “all” before an older meeting. A partial page failure discarded prior results; an unexpected object treated as empty succeeded. Fully paginated healthy results, token-cache reuse and one failing account with another succeeding provided controls.
- **Integrity.** Two distinct files of the same size shared a name and one was skipped. Different-sized files generated two successful completions and one surviving artifact. A failed incoming transfer could delete an earlier verified artifact. Removing the audio payload from a real M4A left parseable metadata; independent decoding returned zero samples, yet the worker counted success. The intact control decoded to audio.
- **Recovery.** Mid-stream exceptions, simulated disk-full/permission errors, abrupt process exit, interruption before validation, missing media and a changed archive root exercised different recovery paths. Ordinary stream exceptions cleaned their temporary file; hard exit left an unowned stage. A matching-size invalid final path survived a subsequent run.
- **Run ownership.** Manual and scheduled work entered simultaneously and the UI-facing flag returned idle too early. Same-instance Stop/Start advertised active while an actual scheduler job could not dispatch. A brand-new service object dispatched successfully.
- **Configuration.** A failed atomic replace preserved original bytes; two successful writers lost one change. Missing/empty/malformed JSON, unexpected structure, valid windows/times and a failed time update were distinguished. Partial migration removed unaccepted entries; an existing database row could prevent importing a legacy completion.
- **Reporting.** Partial failure advanced the account success date while a clean empty run left it unchanged. The latest job vanished across service reconstruction. A new log directory received no entry on the same day; final log failure occurred after success publication. Stats showed 90 overall minutes and 30 daily minutes for the same true 60 minutes, and one true 60-second attendance became 240 seconds.
- **Calendar.** Frozen March 1 2024 confirmed contiguous months through leap day and the year boundary. Fixed 2026 spring/fall transitions in Eastern and Pacific zones showed normalized spring time and both fall folds. UTC meeting date differed from both local dates near New Year.

### Coverage

Instrumented recording cases executed 584/934 production statements (62.5%) across six modules in the parent process. Instrumented operations cases executed 861/1,397 statements (61.6%) in all seven production modules, with combined line/branch coverage of 57% across 376 branch destinations. Operations combined percentages by module were app 48%, configuration 71%, files 46%, scheduler 78%, stats collector 87%, stats manager 73% and Zoom API 19%. The two suites overlap. Neither percentage measures the original project's test coverage, and neither includes a full browser or a live tenant. [Recording command and per-module coverage](RECORDING-RELIABILITY.md)

## Commands

The audit used the repository root as the PowerShell working directory. Discovery and tool probes included the following commands. Shell formatting/grouping below omits output-only formatting and temporary-path randomness.

```powershell
git status --short --branch
git rev-parse HEAD
git rev-parse --is-shallow-repository
git ls-files --cached --others --exclude-standard
git log -12 --pretty=format:'%h %as %s'
git diff --stat HEAD
python --version
python -m pip --version
git --version
node --version
[System.Environment]::OSVersion.VersionString
```

The operational and recording suites copy source into a temporary directory before importing the application, use generated keys/configurations and synthetic fixtures, and block or substitute HTTP transport. Flask test clients do not open a listening port. The performance script has its own disposable archive and database. Never import the real `app.py` merely to inspect its routes because initialization may write or migrate data.

```powershell
$venvPath = Join-Path ([IO.Path]::GetTempPath()) 'zoom-capture-isolated'
python -m venv --without-pip --system-site-packages $venvPath
$auditPy = Join-Path $venvPath 'Scripts/python.exe'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
& $auditPy -B -m pytest --collect-only -q -p no:cacheprovider --ignore=docs --ignore=emails --ignore=.claude
& $auditPy -I -B docs/audit/tests/operations.py --coverage
& $auditPy -I -B docs/audit/tests/recording_probes.py
& $auditPy -I -B docs/audit/tests/recording_probes.py --coverage
& $auditPy -I -B docs/audit/tests/performance.py
& $auditPy -I -B docs/audit/tests/performance.py --media-only
```

The smoke install used a newly generated temp directory, the public PyPI index and no project credentials. A sandbox DNS failure preceded a permitted network retry. All archive and web-client tests remained offline after installation.

```powershell
$clean = Join-Path ([IO.Path]::GetTempPath()) ('zoom-capture-clean-' + [guid]::NewGuid().ToString('N'))
python -m venv $clean
$cleanPy = Join-Path $clean 'Scripts/python.exe'
& $cleanPy -m pip --disable-pip-version-check install --no-cache-dir --retries 1 --timeout 10 --quiet --index-url https://pypi.org/simple -r requirements.txt
& $cleanPy -m pip check
& $cleanPy -m pip freeze
& $cleanPy -I -B docs/audit/tests/operations.py
& $cleanPy -I -B docs/audit/tests/recording_probes.py
```

```powershell
ruff check --no-cache --output-format concise app.py config_manager.py scheduler.py file_manager.py zoom_api.py stats_manager.py stats_collector.py
& $auditPy -B -m bandit -f json -q app.py config_manager.py scheduler.py file_manager.py zoom_api.py stats_manager.py stats_collector.py
```

**Ruff.** Eight E402 diagnostics follow early `load_dotenv()`. Other diagnostics were an unused caught exception and ambiguous variable in app, unused log path in scheduler, unused Optional in stats collector, and unused json/date imports in stats manager. Changing import order requires preserving key-loading behavior. These are maintenance observations.

**Bandit.** One medium B104 matched the public bind at app line 792. Five low alerts were the rejected default secret sentinel (B105, app 32), the dashboard's catch-and-ignore (B110, app 261), non-cryptographic retry jitter (B311, zoom_api 128), and two empty pagination token initializers (B105, zoom_api 176/298). The latter initializers contain no credentials. Dashboard errors showing zeros and the network bind receive separate impact analysis. Static scanner output establishes neither exposure in production nor the absence of other issues.

**Tool limitations and recovered setup issues.** Temporary venv paths changed across sandbox command invocations. Creating and using each such interpreter in the same invocation resolved it. The Ruff Python launcher looked for a venv-local executable; invoking the installed read-only Ruff binary worked. An intermediate fresh-install 15-case run satisfied assertions but emitted a scheduler-thread exception while the probe was being removed during cleanup. The probe now synchronizes using job lookup; the subsequent 18-case fresh run reported no such exception. Preliminary harness attempts and repeated runs are excluded from distinct-case totals.

The 47 archive/operations cases plus eight UI cases make **55 distinct characterization tests, all passing**. Benchmarks, browser scans, repeated executions and static reviews are counted separately.

**Missing release evidence.** Native Linux/macOS services and Windows ACLs, Python 3.10 and other claimed minors, authenticated multi-host Zoom scopes, actual remote redirect/expiry behavior, WAN/NAS durability and mount boundaries, protected production configuration/backup recovery, large real recordings and physical power failure were not exercised. Test NVDA, JAWS and VoiceOver with blind operators using the separate checklists. Add invariant-based CI before relying on any remediation. [Coverage by workflow](COVERAGE-CHECKLIST.md)

## Preservation verification

At completion, HEAD and branch matched the baseline. All 25 original project files, including the previously untracked source, and the two private configuration files had identical before/after SHA-256 fingerprints. The Git index remained unchanged. The only additional working-tree directory was `docs/audit/`. Application imports, archiving, downloads, scheduler controls and mutation tests targeted disposable copies. No request was sent to Zoom, no production archive was opened, no production service control was invoked, and no commit, push or release was made. Archive and service preservation is attested by the isolation of the actions taken; the audit did not enumerate confidential production files or query live service state.
