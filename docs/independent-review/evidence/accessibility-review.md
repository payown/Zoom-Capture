# Administrative accessibility and browser evidence

Reviewed `codex/production-remediation` at `0067367c464cdb16479fdc059df1d424e613fe3e`, using `39231d0` for the original defects. Chrome successfully operated all nine pages on Windows. Thirteen automated scans found zero axe rule violations. Two workflows still failed after ordinary interruptions, and the JSON export control produced a different result from its label. No automated test measured speech or established WCAG conformance.

## Scope and page observations

| Page | Evidence and limits |
| --- | --- |
| Setup and Sign In | Native password fields, associated labels, password rules, accessible names, a main heading and a working keyboard skip link. Invalid submitted credentials updated a persistent alert. Native validation of an empty or mismatched field and actual spoken guidance still need assistive technology checks. |
| Shared navigation | A single main landmark, named navigation, page-specific titles, current-page indication, ordinary anchors and visible focus rules. The layout wraps at 320 CSS pixels. The regression checks document width, which can miss clipped content inside a control or scroll container. |
| Dashboard | The page exposes scheduler state, next run, inventory scan age, successful/attempted run and job summaries as text. Polling is independent of focused controls. Current operations can update more often than the live status. A change to the active account roster can announce the whole roster plus six counts at each three-second poll. Whether this interrupts reading depends on the AT and user settings. Fast-changing reports also replace the detail subtree, so test virtual-cursor stability. |
| Accounts | Named row actions, row headers and checkboxes. Add/Edit/Delete use named native modal dialogs. Local checks covered Edit → Cancel → Add, first-error focus and field associations, required/optional secret text, Escape restoration, retained row connection feedback and a committed fixture deletion that moved focus to a surviving row. A session expiring during account entry stranded the recovery link outside the modal. See AX-01. |
| Settings | The time field has a separate labeled IANA zone, and the retention warning describes the number input. Path tests and saves use persistent status regions. The browser fixture tested a writable path. An unwritable service-owned path, restoration after expiry with text already entered, settings conflicts and actual error speech require staging. |
| Manual Run | Native labeled dates, grouped choices, a mixed-state master and disabled account are exposed. The checked row IDs reach the manual route. A pinned job URL survives reload. A failure detail with account/meeting/file was readable after its shorter terminal announcement. Synthetic time advanced 61 minutes without losing the job. Scheduled and remote-job behavior also depends on the accuracy of the worker ledger reviewed separately. |
| Archive | The read-only route provides separate tracked and unidentified sections, scoped column headings and named pagination links. The tracked table has a focusable scroll region. The canonical browser fixture contains one unidentified file and zero tracked rows. Its scan exercises the empty tracked state. The route supplies account and occurrence IDs, but the table prints topic, host and file and does not label account or occurrence explicitly. Operators should compare the ledger and staging manifest when confirming identities. Pagination, mixed retry rows, and spoken table navigation need populated staging data. |
| Logs | Native date, rotation, filter and auto-refresh controls. A focusable named region holds the text, and a separate short status can announce loading outcomes. The file-download label refers to the selected log. The original suite tests rotation and filtering. AX-02 shows a successful reconnection can leave a previously readable log hidden. Reading position on changed content needs human testing. |
| Statistics | Clear distinction between global totals and filtered activity, labeled controls, named chart groups, equivalent scoped tables, reversible display buttons and persistent text naming the applied scope. The server supplies account-filtered reports. Actual keyboard activation of the JSON download link navigated to raw JSON. See AX-03. |

The WCAG recommendation supplies the criteria for keyboard access, focus order, bypass, reflow, contrast, accessible names, errors and status. A modal's interaction boundary must contain the recovery actions needed to complete its task. A live region's DOM text exposes a message to assistive technology. Its presence does not predict when or how users will hear it. [WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [Modal dialog pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) · [Understanding status messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)

## Original finding verification

| ID | Independent outcome | Defect, correction, test and remaining boundary |
| --- | --- | --- |
| UI-01 | External acceptance pending | The old progress/error text lacked appropriate status semantics. `templates/base.html:23`, `templates/_job_status.html:3`, settings and `static/js/jobs.js:53` now provide persistent alerts, status and separate readable details. The browser verified DOM text, a specific partial outcome, preserved focus and no file detail in the live summary. The original acceptance calls for blind testers to hear the result once. NVDA, JAWS and VoiceOver are outstanding. |
| UI-02 | Locally resolved | The idle poll and silent-disconnect defects have explicit timers, a 10-second timeout, stale status, job ID and generation checks in `static/js/jobs.js:100`. Canonical tests use a selected-job response double for reconnect and reload. The independent control kept a selected job through a 61-minute browser-clock jump, then read its own partial outcome. This did not send an hour's continuous traffic. Ledger concurrency and real network timing need their own tests. |
| UI-03 | Locally resolved | The client builds the roster from checked enabled rows, updates native mixed state, and the route validates the explicit array in `app.py:790`. Browser interception saw only the one selected fixture ID. `tests/test_web.py:165` separately asserted the argument to a stubbed worker and rejected empty, unknown and disabled selections. These verify the interface contract; actual work ownership depends on the worker. |
| UI-04 | Locally resolved | `static/js/accounts.js:39` resets the secret hint/required state on each opening. Required invalid controls have IDs, messages and aria-invalid. Both the canonical suite and independent control examined validation. The latter asserted the focus target, all current error links and the actual optional-to-required transition. Generic service failures use the dialog alert. Session-expiry recovery is AX-01. |
| UI-05 | Locally resolved | Native names now include the visible labels for recording date and the master selector. `static/js/stats.js:30` keeps the section-specific chart/table text, controlled region and expansion state in sync. Browser activation toggled both displayed tables and their states. Speech recognition on each target OS remains an acceptance check. |
| UI-06 | Locally resolved for scope | Global sections are visibly identified. `stats_manager.py:319` shares date/account predicates and uses the following day as the exclusive end. JSON/CSV rollups both use monthly aggregation. `tests/test_web.py:351` compares filtered end-day JSON and CSV, and statistics tests compare account-specific attendance. A separate test exercised filtered CSV/JSON through the real controls; file-delivery behavior is AX-03. |
| UI-07 | Locally resolved for dialog dismissal | `static/js/accounts.js:14` restores the opener on close, and the delete handler chooses an adjacent surviving button. Canonical checks exercised Escape after Add, Edit and Delete. The independent control tested explicit Cancel and a real fixture row deletion with verified resulting keyboard focus. Screen-reader virtual focus still requires native testing. |
| UI-09 | Locally resolved on original targets | The old muted-on-dark and cyan-on-white combinations are gone. `static/css/style.css` now gives named buttons and log text distinct foreground/background colors. The scans found zero violations including Statistics and Logs. Axe could not decide contrast of the Edit secret hint, host textarea and Delete explanation. Forced colors, zoom and actual rendered modal contrast remain staging checks. |

The original bounded log I/O finding PERF-03 is independently supported by the byte-range, older-page and known-version tests at `tests/test_web.py:141`, and by real rotation/filter browser checks. Its separate transient recovery regression is AX-02. The former hourly CSRF rotation can be evaluated separately from AX-01, which concerns accessible reauthentication after a real session ends.

## New findings

### AX-01 · An account draft has no accessible sign-in action after its session expires

**P2 / medium severity, high confidence.** Open Add on a disposable account page, enter its mandatory fields and let the session-expired response arrive on Save. The dialog receives the error. `static/js/app.js:26` reveals the only recovery link at `templates/base.html:24`, outside the native modal at `templates/accounts.html:25`. The normal 401 response was simulated at the browser boundary. Chrome's full accessibility tree excluded the link. Programmatically focusing it left focus in the open dialog. Escape exposes the link, but the close handler clears the secret and reopening resets the entire form at `static/js/accounts.js:19` and `static/js/accounts.js:43`. A user can open another tab independently if they already know the route.

Place a named sign-in link in the open dialog on expiry and keep the draft in memory during reauthentication. Preserve field values only for the open editing session. Accept after a keyboard user follows the link from the modal, signs in on another tab, returns, and saves the same draft exactly once. Verify Edit and Add with each target screen reader and ensure intentional dismissal still clears the secret.

### AX-02 · Log auto-refresh can report an outage after the connection has recovered

**P2 / medium severity, high confidence.** Load a populated log, enable refresh, fail one request and allow the next poll to succeed without changing the file. `static/js/logs.js:15` retains the known version and `app.py:733` correctly returns an unchanged response. The error handler at `static/js/logs.js:31` had already cleared the displayed log and hidden download. The early return at line 18 leaves the error in place. The fixture returned HTTP 200 and the error persisted. Manual Latest entries restored the content. A quiet log can keep showing the wrong state indefinitely while an operator investigates a partial run.

Retain the last good content with a stale indication or reset the version on failure and re-fetch the content. Accept after an unchanged log recovers without input on the next good poll, the error clears, download and paging recover, focus remains in place, and unchanged content produces no repeated speech.

### AX-03 · The JSON export action replaces the Statistics page

**P3 / low severity, high confidence.** Apply an account filter and activate Download export first as CSV, then as JSON. Chrome emitted a CSV download and kept the filter page open. The JSON route at `app.py:964` returned an inline document. The anchor at `templates/stats.html:22` and `static/js/stats.js:52` has no download attribute. Activating it navigated the same tab to the raw JSON. The user loses their place and must use the browser to save the file or navigate back.

Return the selected JSON report as an attachment with a meaningful filename or make the same-origin action download it. Accept when both formats fire a browser download, carry the applied scope, and leave focus and the filter page in place. Preserve JSON content and parseability.

## Executed commands and results

From the reviewed repository root, use the existing virtual environment and installed Chrome or supply equivalent paths.

```powershell
$env:BROWSER_TEST_PYTHON=(Resolve-Path '.venv-remediation/Scripts/python.exe').Path
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH='C:\Program Files\Google\Chrome\Application\chrome.exe'
node tests/browser/check.cjs
node docs/independent-review/evidence/accessibility-workflows.cjs
```

Both final commands exited 0. Chrome was 158.0.8127.89, Playwright 1.62.1, axe-core 4.10.3. The repository harness selected WCAG 2.0, 2.1 and 2.2 A/AA tags. Setup, Sign In, Dashboard, Accounts, three account dialogs, Settings, Manual Run, Logs, Statistics, Archive and terminal partial Manual Run yielded 13 scans. All passed their document-width assertions at 320 CSS pixels. The three indeterminate modal contrast nodes are listed above. No unexpected page error or external application request occurred. The independent script reported three defect observations and three successful control groups. Its exit 0 means those expected observations occurred.

The first sandboxed canonical command reached Chrome but navigation to the disposable localhost server returned ERR_NETWORK_ACCESS_DENIED. A rerun authorized for loopback completed. During development an initial independent assertion erroneously equated Playwright role matching with membership in Chromium's accessibility tree. Replacing that assertion with a real Chrome DevTools Protocol accessibility-tree query and direct focus check produced the reported result. Fixture requests were local, outbound Zoom HTTP was prohibited, worker start/stop/submission were stubbed, and all files, credentials, accounts, and database rows were disposable.

## Human acceptance

Use NVDA with Firefox or Chrome, JAWS with Edge or Chrome, and VoiceOver with Safari. Record actual speech, focus, target browser/OS/AT versions and whether the administrator completed each task independently. Use a fixture-only speech log.

1. Enroll with a mismatched confirmation, correct it, sign out, sign in after an invalid password and return to the pending form after session expiry.
2. Add, test and edit a two-host account, cancel a delete, then remove a disposable account. Traverse both directions through each dialog. Verify focus, error descriptions, credential hints, and retained row test results.
3. Save schedule/time zone and test a writable and failed path. Toggle scheduling and independently read the effective next run.
4. Submit a named account subset. Monitor a job with frequent active-account changes while reading another part of the page. Include disconnection, recovery, late file availability, partial and terminal outcomes. Verify that a final result is heard once and that account, host, occurrence and file details can be revisited.
5. Browse a populated multi-page archive including missing, retry, unidentified and verified entries. Navigate a changed and unchanged rotating log, disconnect and reconnect, then identify the concrete remediation on a partial run.
6. Compare both chart/table presentations and both export formats after setting a filter. Repeat essential controls at 200% zoom, 320 CSS pixels and in high contrast. Check focus order, clipping, legible text and the three indeterminate colors.

Suggested accessibility score using the original weights is 50/100 for the 6% category. Names and structure receive 1, keyboard/focus ½, dynamic status ½ and native assistive-technology workflow validation 0. The modal reauthentication failure explains the reduced keyboard/focus score compared with remediation. Automated successes justify credit for accessible names, structure and positive controls.
