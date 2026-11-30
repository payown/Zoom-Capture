"use strict";
const el = id => document.getElementById(id);
const hours = mins => (mins/60).toLocaleString(undefined,{maximumFractionDigits:1});
function table(id,rows) {
    const target = el(id);
    if (!rows.length) {
        const cell = document.createElement("td");
        cell.colSpan = target.tHead.rows[0].cells.length; cell.textContent = "No matching records.";
        const row = document.createElement("tr"); row.append(cell); target.tBodies[0].replaceChildren(row); return;
    }
    target.tBodies[0].replaceChildren(...rows.map(values => {
        const row = document.createElement("tr");
        for (const value of values) { const cell = document.createElement("td"); cell.textContent = value ?? "Unknown"; row.append(cell); }
        return row;
    }));
}
function chart(id,points) {
    const max = points.reduce((v,p) => Math.max(v,p[1]),1);
    el(id).replaceChildren(...points.map(([label,value,description]) => {
        const row = document.createElement("div"); row.className = "chart-row";
        const text = document.createElement("span"); text.textContent = label;
        const bar = document.createElement("meter"); bar.min=0;bar.max=max;bar.value=value;
        bar.setAttribute("aria-label",label + " meetings");
        const amount = document.createElement("span"); amount.textContent = description;
        row.append(text,bar,amount); return row;
    }));
    if (!points.length) el(id).textContent = "No matching records.";
}
for (const [section,title] of [["daily","daily meetings"],["types","meeting types"]]) {
    const button = el(section+"Toggle");
    button.addEventListener("click",() => {
        const expanded = button.getAttribute("aria-expanded") !== "true";
        el(section+"TableContainer").hidden = !expanded; el(section+"Chart").hidden = expanded;
        button.setAttribute("aria-expanded",String(expanded));
        button.textContent = (expanded ? "Show "+title+" chart" : "Show "+title+" table");
    });
}
async function loadTotals() {
    const [summary,accounts,topics,types] = await Promise.all(["summary","by-account","topics","meeting-types"].map(endpoint => apiFetch("/api/stats/"+endpoint)));
    el("totalMeetings").textContent = summary.total_meetings; el("totalHours").textContent = hours(summary.total_duration_minutes);
    el("totalStorage").textContent = formatBytes(summary.total_file_size); el("activeAccounts").textContent = summary.active_accounts;
    table("accountTable",accounts.map(a => [a.account_name,a.meeting_count,hours(a.total_minutes),formatBytes(a.total_size)]));
    table("topicsTable",topics.map(t => [t.meeting_topic,t.meeting_count,t.total_minutes]));
    table("typesTable",types.map(t => [t.type,t.count]));
    chart("typesChart",types.map(t => [t.type,t.count,String(t.count)]));
}
let applied = null, generation = 0;
function exportLink() {
    if (!applied) { el("exportLink").removeAttribute("href"); return; }
    const params = new URLSearchParams(applied);
    params.set("format",el("exportFormat").value); params.set("type",el("exportType").value);
    el("exportLink").href = "/api/stats/export?" + params;
}
async function filter() {
    const form = el("filters");
    el("dateTo").setCustomValidity(el("dateTo").value < el("dateFrom").value ? "End date must follow the start date." : "");
    if (!form.reportValidity()) return;
    const current = ++generation;
    const next = new URLSearchParams(new FormData(form));
    const accountName = el("accountFilter").selectedOptions[0].textContent;
    try {
        const [days,participants] = await Promise.all(["daily","participants"].map(key => apiFetch("/api/stats/"+key+"?"+next)));
        if (current !== generation) return;
        table("dailyTable",days.map(d => [d.stat_date,d.meetings,d.recordings,d.duration_minutes,formatBytes(d.total_size)]));
        chart("dailyChart",days.map(d => [d.stat_date,d.meetings,d.meetings+" meetings · "+d.duration_minutes+" min"]));
        table("participantsTable",participants.map(p => [p.participant_name,p.participant_email,p.meetings_attended,hours(p.total_seconds/60)]));
        applied = next; exportLink();
        el("appliedScope").textContent = accountName + ", " + next.get("from") + " through " + next.get("to") + " UTC.";
    } catch (error) { if (current === generation) showToast("Statistics could not be updated. " + error.message,"error"); }
}
el("dateTo").value = new Date().toISOString().slice(0,10);
el("dateFrom").value = new Date(Date.now()-90*86400000).toISOString().slice(0,10);
el("filters").addEventListener("input",() => el("dateTo").setCustomValidity(""));
el("filters").addEventListener("submit",event => {event.preventDefault();filter();});
for (const id of ["exportType","exportFormat"]) el(id).addEventListener("change",exportLink);
loadTotals().catch(error => showToast(error.message,"error")); filter();
