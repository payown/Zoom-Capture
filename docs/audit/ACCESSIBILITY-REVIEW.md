# Accessibility and administrative visibility

**Release decision.** The pages expose labeled forms and scheduler state as text. The interface does not reliably announce a failed sign-in, path-test result or finished manual job. A normally operating service can also show stale progress. Independent NVDA, JAWS and VoiceOver operation remains unverified. Treat accessible completion and recovery as release gates. [Finding records and acceptance criteria](evidence/access.json)

## Page and interaction coverage

| Page | What works in the source or rendered template | What needs attention |
| --- | --- | --- |
| Setup | Unique title, English language, native masked fields with explicit labels, minimum length and submit control. | The mismatch and service-error message is outside a live region. The minimum-length hint is visually adjacent but lacks a programmatic association. Focus starts on password. |
| Login | Unique title, required password and keyboard submit. Paste/password-manager use is not blocked by the template. | Invalid credentials and connection failures reveal an ordinary alert-styled div. The standalone login and setup pages have no main landmark and start headings at h4. |
| Shared navigation | Authenticated pages have main, nav and footer. Collapsed menu has an accessible name, target and expanded attribute. Buttons and links are native. | No keyboard skip link and active link styling has no aria-current. A main landmark supplies a bypass method for landmark users. Each page starts at h2; dashboard jumps to h6. Improve the outline without changing visual sizes. |
| Dashboard | Running/Stopped has text in addition to a colored dot. Next run is readable when supplied. Last Run shows attempted counts, error count and start time. Recent Errors is a table with headers. | Idle pages do not discover new work. Changes to the current account/operation lie outside the spinner status. An in-progress page reloads on completion and can displace focus. Last-run details disappear on restart. Only ten errors and 100 characters per message are shown. |
| Accounts | Table column headers, named on/off switches, row-specific names on edit/test/delete, masked secret input and titled dialogs. Add uses Bootstrap’s data API. Credential/directions tabs use tab roles and associations. | Programmatic Edit/Delete cancellation lacks the return-focus path provided by Add. Validation only restyles the form. Editing then adding misstates secret requirements. Confirming changes reloads immediately after showing a toast; speech delivery before navigation is unverified. Connection status is a transient toast, without persistent row health. |
| Settings | Labeled path and time fields, named browse controls, typed paths as a fallback. | Path-test output has no status semantics. Browse starts a native folder dialog on the server’s desktop. Remote/headless users must type a service-host path. No time zone is named beside the run time. A successful settings response can follow a failed reschedule. See CFG-02 and OPS-06. |
| Manual Run | Labeled dates, native radio/checkbox controls, confirmation prompt and separate human-readable completion/error text. | Individual exclusions may be ignored. The spinner announces generic running text; changing operation and terminal summaries do not share that status region. A failed poll silently preserves the last display. Download All’s scope claim exceeds actual discovery (ARC-01 and ARC-07). |
| Logs | Date picker, errors-only filter, Load, Download and optional 30-second refresh have names. A log landmark/live role exposes log updates, which include literal severity text. | Auto-refresh replaces the entire log with a loading message and a new preformatted block. Actual repeated speech and keyboard scroll behavior need manual checks. Empty content and missing path can both render “No log file found.” Download sends the full day, including when Errors Only is checked; label the scope. Muted text misses minimum contrast. |
| Statistics | Both charts have equivalent-data table sections, explicitly scoped headers, and native date/select/export controls. There are no user-driven sorting controls to audit. | Both chart/table buttons have identical spoken names and unchanged state. Table filling occurs after chart construction, so loss of Chart.js also prevents the associated fallback rows from populating. Several load failures reach only the console. Filter and export scope disagree in UI-06. |
| Recording browser | Dashboard reports archive counts; Statistics displays metadata and supports exports. | No route presents a browsable list of archived media or lets a user confirm a particular local file. Storage access and any future searchable index need an explicit access policy. See ENH-01. |

## Findings

Eight findings are specific to the dashboard review, including three P1 and five P2. The shared P2 finding SEC-10 is counted in the security inventory.

| ID | Severity | Evidence and action |
| --- | --- | --- |
| UI-01 | P1 | Eight progress/error/result targets in rendered pages lack status semantics. Give critical transitions a concise announcement and retain details in the page. WCAG 4.1.3. |
| UI-02 | P1 | A synthetic idle dashboard never schedules another status check. A rejected manual poll leaves the button disabled and old progress visible. Apply backoff, track freshness and identify the requested job across reloads. |
| UI-03 | P1 | An unchecked child account is omitted from the request’s selection logic when the master remains checked. Build requests from actual row states and reflect partial selections. |
| UI-04 | P2 | Four fields have unassociated error feedback. Add and Edit can communicate conflicting secret requirements. Identify the affected field and move focus or announce a linked error summary. WCAG 1.3.1, 3.3.1 and 3.3.2. |
| UI-05 | P2 | Spoken names for Recording Date, All Enabled Accounts and View as Table omit their visible labels. Two table toggles lack section-specific names and state updates. Prefer native names and expose each choice. WCAG 2.5.3 and 4.1.2. |
| UI-06 | P2 | Global filters leave portions of the page unfiltered; participant/rollup exports ignore selected account, meeting exports can omit timestamps on the end date, and JSON rollup gives daily rows. Fix scope and label global totals. |
| UI-07 | P2 | The Bootstrap data API restores focus on Add dismissal; custom Edit/Delete launchers bypass its focus handler. Capture and restore the invoker; after deletion choose a surviving control. WCAG 2.4.3. |
| UI-09 | P2 | Default cyan icon/outline against white gives 1.96:1. Small muted log status text gives 4.22:1. Improve contrast and check interactive states. WCAG 1.4.11 and 1.4.3. |
| SEC-10 | P2 | After the first successful write with a token older than one hour, later writes from a previously rendered page can fail. Coordinate token refresh and preserve unsaved form values. [Security finding](SECURITY-REVIEW.md#sec-10--p2--csrf-rotation-invalidates-further-actions-on-a-long-lived-page) |

The inventories document source lines, conditions, impacts, tests, mitigations and acceptance criteria. UI-02, UI-03, UI-06 and SEC-10 also affect sighted users. Accurate status and per-account selection are prerequisites for accessible administration. [Dashboard records](evidence/access.json) · [Canonical SEC-10 record](evidence/security.json) · [WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [WAI form feedback](https://www.w3.org/WAI/tutorials/forms/notifications/) · [Accessible modal dialogs](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/)

## What can the administrator establish?

| Question | Available evidence | Limit |
| --- | --- | --- |
| Is scheduling active, and when is the next run? | Dashboard reads text plus a timestamp or “No scheduled run.” | Status represents an in-memory flag; executor failure can coexist with a future timestamp (OPS-01). Dashboard snapshots grow stale. |
| When did a job run and did it succeed? | Last Run time and counts; manual completion distinguishes errors by words and color. | One process-local result, no persistent run identity, attempted/successful run history or reliable partial-discovery indicator (OPS-03, ARC-08). |
| Which accounts are enabled and authenticated? | Native switch state per account, enabled/total count and user-triggered connection test. | Row date is labeled Last Run; no durable last attempt/authentication result, recording scope test or per-account terminal state. |
| What is downloading, pending, skipped or failed? | Current account/operation and last-run aggregate counts, with a limited recent error list. | No durable per-file waiting/retry view, current job ID or confirmed coverage window. An idle dashboard may miss an entire run, and a blind user has no reliable terminal announcement. |
| How much media and storage are available? | File count and byte size from a filesystem scan; metadata-based Statistics totals. | An archive scan exception can leave zero values in the dashboard; free disk capacity, mount health and actions required are absent. Source metadata totals do not establish that bytes have been verified on local storage. |
| What action resolves a failure? | Manual rerun by date or broad backfill; logs by day, including severity filtering. | No durable failed-file retry, job-to-recording linkage or positive reconciliation result. Optional notifications can follow durable state. |

## Executed tests and boundaries

Two offline probes exercise synthetic data. Neither imports the running application or contacts a Zoom account. Five Python unittest methods rendered eight pages with two invented accounts using Jinja 3.1.6, parsed them using Beautiful Soup 4.13.4 and calculated three source-color pairs. All five passed. Three Node 26.13.1 tests evaluated the repository’s inline JavaScript against DOM, API and timer doubles; all three passed. A passing defect assertion records the observed defect. The Python/JS commands ran from the repository root. [Python checks](tests/accessibility.py) · [JavaScript checks](tests/dashboard-behavior.cjs)

```powershell
$auditEnv = Join-Path ([IO.Path]::GetTempPath()) 'zoom-capture-ui-env'
python -m venv --system-site-packages --without-pip $auditEnv
$auditPython = Join-Path $auditEnv 'Scripts/python.exe'
& $auditPython -B docs/audit/tests/accessibility.py
node --test docs/audit/tests/dashboard-behavior.cjs
```

Positive controls included unique titles and language on every page, a native or explicit accessible name on every rendered non-hidden input/select, a log region, and an explicit-selection POST when the master was unchecked. A #6c757d table heading on white measured 4.69:1. Color calculations use specified CSS colors; they do not measure actual pixels, hover/focus styling, forced colors or chart contrast. [Contrast minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [Bootstrap 5.3.3 variables](https://raw.githubusercontent.com/twbs/bootstrap/v5.3.3/scss/_variables.scss)

An initial attempt to install browser tools from npm failed DNS resolution. The completed browser check used the bundled Playwright 1.62.1, a fresh headless Chrome 158.0.8127.89 profile and pinned public copies of the production front-end assets and axe-core 4.10.3. All app pages, account rows and responses were synthetic. Only the fixed public assets were fetched; browser requests were served by the fixture. WCAG 2 A/AA, 2.1 A/AA and 2.2 AA axe tags were selected. Test execution and scanner rules do not assess spoken output.

| Stable desktop view | axe result |
|---|---|
| Login, Setup, Dashboard, Accounts, Settings, Manual Run | Zero rule violations in each tested state. |
| Accounts Add, Edit and Delete dialogs | Zero rule violations after focus moved into each dialog. |
| Statistics | Color contrast flagged both chart/table toggle buttons; one rule required manual review. |
| Logs | Color contrast flagged one status paragraph. |

Across **11 views**, there were **three flagged elements** under the same contrast rule in two views. Keyboard activation and Escape closed all three dialogs. After Bootstrap emitted its hidden event, focus returned to Add, but did not return to the originating Edit or Delete controls. In a real browser, unchecking one account left the outgoing request without an explicit subset. At a 320 CSS-pixel viewport, seven pages settled at a document width of 320; Statistics settled at 329 with its type chart extending beyond the viewport. A graph can require two-dimensional layout, so qualify the control and equivalent table separately in manual reflow testing. An earlier transient width during resizing and a transient contrast report during modal animation were excluded. The final artifact records the settled observations. [Browser observations](evidence/browser-observations.json) · [Executable browser check](tests/browser_probe.cjs)

PowerShell command used from the repository root, with the module path pointing at the bundled runtime:

```powershell
$env:NODE_PATH='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules'
node docs/audit/tests/browser_probe.cjs
```

NVDA, JAWS and VoiceOver were not run. Complete the keyboard-only focus, 200% zoom, narrow reflow, 24 CSS-pixel target, forced-color and toast-obstruction checks below on real devices. Check the footer with wrapped text, mobile actions, skip/bypass experience, chart/table access and the terminal announcement. [WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [Reflow guidance](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)

## Blind administrator acceptance procedure

Arrange an isolated fixture before testing. Supply an enabled account A, enabled B, disabled C, known date and timezone, one successful and one failed file, a mock 429 or lost connection, a log with info and error lines, plus statistics with different values per account. Use temporary storage. Ask the facilitator to switch the mock outcome on cue. Record OS, browser, screen-reader versions, verbosity, foreground control, expected/actual announcement and result for each step. Use ordinary keyboard activation. Mark blocked steps explicitly.

1. **AT-common-1 · Enter and orient.** Open Setup. Find the page title, main region and password rules. Intentionally mismatch passwords; hear what failed and which field needs correction. Correct the pair and submit. Log out and attempt an invalid login, then sign in. Walk to Dashboard and find scheduler status, next run, last attempted run time and result. An absent value should have a reason.
2. **AT-common-2 · Manage accounts.** Find A by row, confirm enabled state, open Edit, visit both tabs, Tab and Shift+Tab through the dialog, and dismiss using Escape. Verify exact return focus. Open Add, save with required fields blank, correct each error using its label, then cancel. Open Delete for B and cancel without changing any account. Verify that input focus returns to B and that no state changes. Test success and failure of the connection mock; record what is spoken and what can be revisited. Verify that the edit form says a blank secret keeps the existing value.
3. **AT-common-3 · Configure.** Enter a synthetic archive path manually, set a known run time, and test paths against success and failure stubs. Expect immediate specific feedback while focus stays predictable. Save and check the next scheduled time matches the fixture timezone. Check a form left open through simulated token expiry and a second tab. Verify unsaved values survive recovery.
4. **AT-common-4 · Run and diagnose.** On Manual Run select A but exclude B, confirm the date and accepted account names. Cancel one confirmation, then start. Listen without navigating during completion. Expect the actual account, useful progress transitions, terminal success/partial/error counts and a route to details. Disconnect status, reconnect, then switch browser tabs and return. Expect last update time, stale state and recovery. Start one run from another session with the dashboard idle. Compare A/B results with the fixture; no unselected account should have run.
5. **AT-common-5 · Read evidence.** Navigate to Logs. Load the date, filter errors, toggle auto-refresh and turn it off; navigate multiline content without losing reading position. Verify the Download control names the scope. In Stats apply an account/date filter, read each chart as a table with header associations, switch back, and compare a participant/meeting export to known rows. Record absent or duplicate announcements. A missing media browser should be logged as unavailable.
6. **AT-common-6 · Low vision and keyboard.** Repeat key actions with only Tab, Shift+Tab, arrow keys, Enter, Space and Escape. Identify location visually at each step. At 200% zoom and approximately 320 CSS-pixel layout width, open navigation and dialogs; ensure controls can be reached, focused and read without a fixed footer covering them. Check OS high contrast or forced colors, reduced motion, error text and icon-only actions. The result should remain understandable without color, animation or pointer hover.

### NVDA on Windows

Use Firefox or Chrome; record which was used. Enable Speech Viewer if a transcript will help (fixtures only). From the top in browse mode use H for headings, D for landmarks, T for tables and F for form controls. Use NVDA+F7 for Elements List to compare visible and spoken names. Switch browse/focus modes with NVDA+Space as necessary. Run AT-common-1 through 6, checking the selected role/state on controls and exactly what is spoken while idle at completion. After Escape on Edit/Delete use NVDA+Tab to report current focus. [NVDA User Guide](https://download.nvaccess.org/documentation/userGuide.html)

### JAWS on Windows

Use Edge or Chrome and record version/layout. In the virtual PC cursor use H to find headings, R to find regions and T to find tables. Use Tab to each action, enter Forms Mode when needed and use normal dialog keys. Run AT-common-1 through 6. After dismissing each modal, use Insert+Tab with the desktop layout to identify focus. Check that a terminal run result is spoken without virtual-cursor rereading and that refresh does not interrupt reading a previous line. [Freedom Scientific navigation quick keys](https://support.freedomscientific.com/SurfsUp/QuickKeys.htm)

### VoiceOver on macOS

Use Safari with keyboard navigation enabled. With the default Control+Option modifier, open the web rotor with VO+U and examine headings, landmarks, form controls and tables. Use VO+Right/Left to read and VO+Space to activate; interact with tables/groups as needed using VO+Shift+Down and stop using VO+Shift+Up. Run AT-common-1 through 6. Track both keyboard focus and the VoiceOver cursor when a dialog closes or a page reloads. Confirm the terminal status can be heard while attention remains elsewhere. [Apple VoiceOver rotor guide](https://support.apple.com/guide/voiceover/voiceover-rotor-mchlp2719/mac)

Treat a missing announcement, wrong filtered result, lost focus, unobtainable run status or false success as a failed workflow. Save fixture-only observations with the affected finding ID. Use both passing controls and failing cases after remediation. [Full findings](evidence/access.json) · [WAI tutorials](https://www.w3.org/WAI/tutorials/) · [ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/)
