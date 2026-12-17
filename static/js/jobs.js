"use strict";
const byId = id => document.getElementById(id);
const manual = byId("manualRunForm");
const offlineInspection = Boolean(byId("offlineInspection"));
const coveragePage = Number(byId("coverage")?.dataset.page || 1);
const available = Array.from(document.querySelectorAll(".account-checkbox:not(:disabled)"));
const master = byId("selectAll");
let tracked = manual ? new URLSearchParams(location.search).get("job_id") : null;
let detailFingerprint = null, previousAccounts = "";
let coverageFingerprint = null;
let busy = true, submitting = false, timer, generation = 0, previousState = null, lastSeen = null;
const outcomes = {success:"Successful in this job's scope", no_recordings:"No eligible recordings in this job's scope", running:"Running",
    partial:"Partially successful", failed:"Failed", awaiting_retry:"Awaiting retry", unknown:"Coverage unknown",
    no_accounts:"No accounts selected", queued:"Queued"};
const stateText = value => outcomes[value] || value || "Unknown";
function setUnavailable(button, unavailable) {
    // Disabling the focused native button sends keyboard focus back to the page.
    button.disabled = unavailable && button !== document.activeElement;
    if (unavailable) button.setAttribute("aria-disabled","true");
    else button.removeAttribute("aria-disabled");
}
function choose() {
    if (!manual) return;
    const selected = available.filter(el => el.checked).length;
    master.checked = available.length > 0 && selected === available.length;
    master.indeterminate = selected > 0 && selected < available.length;
    master.disabled = available.length === 0;
    setUnavailable(byId("startBtn"), offlineInspection || busy || submitting || !selected);
}
function node(tag, message) {
    const element = document.createElement(tag); element.textContent = message; return element;
}
function dateText(raw) {
    if (!raw) return "None";
    const time = new Date(raw); return Number.isNaN(time.getTime()) ? raw : time.toLocaleString();
}
function counts(item) {
    return [[item.recordings_discovered,"discovered"],[item.recordings_downloaded,"archived"],
        [item.recordings_skipped,"already verified"],[item.awaiting_availability,"awaiting availability"],
        [item.retry_required,"require retry"],[item.action_required,"require administrator action"]]
        .map(([n,label]) => (n || 0) + " " + label).join(", ");
}
function showCoverage(status) {
    const entries = status.coverage_gaps;
    const total = status.coverage_gap_count ?? entries?.length;
    const fingerprint = JSON.stringify([entries, total]);
    if (fingerprint === coverageFingerprint) return;
    coverageFingerprint = fingerprint;
    const summary = !Array.isArray(entries) ? "Coverage information is unavailable." :
        total === 0 ? "No unresolved gaps have been recorded for the configured coverage." :
        total + " unresolved coverage " + (total === 1 ? "gap" : "gaps") +
        (entries.length < total ? ". Page " + coveragePage + " shows " + entries.length + "." : ".");
    byId("nextCoverage").hidden = !Array.isArray(entries) || coveragePage * 100 >= total;
    if (byId("coverageStatus").textContent !== summary) byId("coverageStatus").textContent = summary;
    byId("coverageList").replaceChildren(...(entries || []).map(gap => {
        const scope = gap.host ? "Host " + gap.host : "Account-wide";
        const interval = [gap.first_day, gap.last_day].filter(Boolean).join(" through ");
        const retry = gap.retry_at ? "Next retry " + dateText(gap.retry_at) : "";
        return node("li",[gap.account_name || gap.account,scope,interval,gap.status?.replaceAll("_"," "),
            gap.meeting && "Meeting " + gap.meeting, gap.file && "File " + gap.file,
            gap.reason,retry].filter(Boolean).join(" · "));
    }));
}
function display(status) {
    busy = Boolean(status.is_running); choose();
    const job = status.selected_run || (!tracked ? status.last_attempted_run || status.last_run : null);
    if (byId("schedulerHealth")) {
        byId("schedulerHealth").textContent = status.scheduler_state || (status.scheduler_active ? "Active" : "Unavailable");
        byId("nextRun").textContent = dateText(status.next_run_time);
        byId("clockFault").textContent = status.scheduler_error || "";
        const pending = status.pending_schedule;
        const waiting = pending ? ["Scheduled work pending", pending.first_day + " through " + pending.through_day,
            pending.fault, pending.retry_at ? "Next attempt " + dateText(pending.retry_at * 1000) : "Waiting for the worker"].filter(Boolean).join(" · ") : "";
        if (byId("pendingSchedule").textContent !== waiting) byId("pendingSchedule").textContent = waiting;
        const maintenance = status.attendance_maintenance;
        byId("retentionState").textContent = maintenance?.fault ||
            (maintenance?.last_success ? "Last check for attendance records past their retention period: " + dateText(maintenance.last_success) + "." :
                "No check for expired attendance records has been recorded.");
        showCoverage(status);
        setUnavailable(byId("startClock"), offlineInspection || Boolean(status.scheduler_active));
        setUnavailable(byId("stopClock"), offlineInspection || (!status.scheduler_active && !status.scheduler_error));
    }
    const key = job ? job.job_id + "/" + job.state : "";
    const activeAccounts = job?.current_account || status.current_account || "";
    if (job && previousState !== key) {
        const lead = job.state === "running" ? "Job started." : "Job finished.";
        byId("jobAnnouncement").textContent = lead + " " + stateText(job.state) + ". " + counts(job) + "."
            + (job.state === "running" && activeAccounts ? " Processing " + activeAccounts + "." : "");
    } else if (job?.state === "running" && activeAccounts && activeAccounts !== previousAccounts) {
        byId("jobAnnouncement").textContent = "Processing " + activeAccounts + ". " + counts(job) + ".";
    }
    previousAccounts = activeAccounts;
    previousState = key;
    byId("jobSummary").textContent = job ? [stateText(job.state), job.kind, job.scope?.replaceAll("_"," "),
        job.target_date, job.current_operation, counts(job)].filter(Boolean).join(" · ") :
        (tracked ? "The requested job could not be found." : "No job has been attempted.");
    lastSeen = new Date().toLocaleTimeString();
    byId("pollStatus").textContent = "Last status update " + lastSeen + ".";
    byId("statusSignIn").hidden = true;
    const fingerprint = JSON.stringify([job,status.last_successful_run?.end_time]);
    if (fingerprint === detailFingerprint) return;
    detailFingerprint = fingerprint;
    const details = document.createDocumentFragment();
    if (job) {
        details.append(node("p","Started " + dateText(job.start_time) + (job.end_time ? " · Finished " + dateText(job.end_time) : "")));
        for (const account of job.accounts || []) {
            details.append(node("h3",account.account + " · " + stateText(account.state)));
            details.append(node("p",(account.authenticated ? "Authenticated. " : "") + (account.coverage_note || counts(account))));
            if (account.hosts?.length) {
                const hosts = document.createElement("ul");
                for (const host of account.hosts) {
                    const intervals = (host.intervals || []).map(i => i.from + " to " + i.to + (i.complete ? " complete" : " incomplete"));
                    hosts.append(node("li",[host.host,stateText(host.state),counts(host),intervals.join(", ")].filter(Boolean).join(" · ")));
                }
                details.append(hosts);
            }
        }
        if (job.errors?.length) {
            details.append(node("h3","Errors and actions"));
            const errors = document.createElement("ul");
            for (const error of job.errors) {
                const parts = [error.account, error.host, error.meeting && "Meeting " + error.meeting,
                    error.file && "File " + error.file, error.type, error.error];
                errors.append(node("li",parts.filter(Boolean).join(" · ")));
            }
            details.append(errors);
        }
    }
    if (byId("schedulerHealth")) details.append(node("p","Last fully successful job: " + dateText(status.last_successful_run?.end_time)));
    byId("jobDetails").replaceChildren(details);
}
let stale = false;
async function poll() {
    clearTimeout(timer);
    const current = ++generation;
    try {
        const query = new URLSearchParams();
        if (tracked) query.set("job_id",tracked);
        if (coveragePage > 1) query.set("coverage_page",String(coveragePage));
        const data = await apiFetch("/api/status" + (query.size ? "?" + query : ""), {signal:AbortSignal.timeout(10000)});
        if (current !== generation) return;
        if (stale) byId("jobAnnouncement").textContent = "Status connection restored.";
        stale = false;
        display(data);
    } catch (error) {
        if (current !== generation) return;
        busy = true; choose();
        const msg = error.status === 401 ? "Session expired. Sign in again to see current status." :
            "Status unavailable. Displayed progress may be stale. Retrying automatically.";
        if (!stale) byId("jobAnnouncement").textContent = msg;
        stale = true;
        byId("pollStatus").textContent = msg + (lastSeen ? " Last update " + lastSeen + "." : "");
        byId("statusSignIn").hidden = error.status !== 401;
    } finally {
        if (current === generation) timer = setTimeout(poll, (busy || stale) ? 3000 : 8000);
    }
}
byId("refreshStatus").addEventListener("click", poll);
if (manual) {
    master.addEventListener("change", () => { for (const el of available) el.checked = master.checked; choose(); });
    manual.addEventListener("change", () => {
        const single = manual.elements.mode.value === "single";
        byId("dateField").hidden = !single; byId("targetDate").disabled = !single; choose();
    });
    manual.addEventListener("submit", async event => {
        event.preventDefault(); if (offlineInspection || busy || submitting) return;
        const ids = available.filter(el => el.checked).map(el => el.value);
        if (!ids.length) return;
        const mode = manual.elements.mode.value;
        const body = {account_ids:ids, download_all:mode === "history"};
        if (mode === "single") body.date = byId("targetDate").value;
        submitting = true; choose();
        try {
            const response = await apiFetch("/api/manual-run",{method:"POST",body:JSON.stringify(body)});
            tracked = response.job_id; previousState = null;
            history.replaceState(null,"","?job_id=" + encodeURIComponent(tracked));
            showToast("Download requested for " + ids.length + " selected account(s).");
            await poll();
        } catch (error) { showToast(error.message,"error"); await poll(); }
        finally { submitting = false; choose(); }
    });
} else {
    for (const [id,action] of [["startClock","start"],["stopClock","stop"]]) {
        byId(id).addEventListener("click",async () => {
            if (byId(id).hasAttribute("aria-disabled")) return;
            setUnavailable(byId(id), true);
            try { await apiFetch("/api/scheduler/" + action,{method:"POST"}); showToast(action === "start" ? "Scheduling started." : "Scheduling stopped. Current work can finish."); }
            catch(error) { showToast(error.message,"error"); }
            await poll();
        });
    }
    apiFetch("/api/stats/summary").then(s => {
        byId("quickStats").textContent = s.total_meetings + " meetings · " + (s.total_duration_minutes/60).toFixed(1) + " hours · " + s.total_downloaded + " verified recordings";
    }).catch(() => { byId("quickStats").textContent = "Recording statistics are unavailable."; });
}
choose(); poll();
