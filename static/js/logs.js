"use strict";
const el = id => document.getElementById(id);
let older = 0, version = null, generation = 0, timer = null, stale = false, displayed = null;
function configureRefresh() {
    clearInterval(timer);
    if (el("autoRefresh").checked) timer = setInterval(() => readLog({refresh:true}),30000);
}
async function readLog({before, refresh=false} = {}) {
    if (!el("logForm").reportValidity()) return;
    const current = ++generation;
    const day = el("logDate").value.replaceAll("-","");
    const rotation = el("rotation").value;
    const query = new URLSearchParams({rotation,errors_only:String(el("errorsOnly").checked)});
    const selection = day + "?" + query;
    if (before) query.set("before",before);
    if (refresh && version && displayed === selection) query.set("known",version);
    try {
        const data = await apiFetch("/api/logs/" + day + "?" + query);
        if (current !== generation || data.unchanged) return;
        version = data.version; older = data.older || 0;
        displayed = selection;
        const files = ["0", ...(data.rotations || []).map(String)];
        el("rotation").replaceChildren(...files.map(n => new Option(n === "0" ? "Current file" : "Rotation " + n,n)));
        el("rotation").value = files.includes(rotation) ? rotation : "0";
        el("older").disabled = !older;
        el("logContent").textContent = data.content || data.error || (data.content === null ?
            "No log file for this date." : "No matching entries in this portion of the log.");
        const loaded = data.content === null ? "No log file found." : (before ? "Older entries loaded." : "Latest entries loaded.");
        const summary = data.error || ((stale ? "Log connection restored. " : "") + loaded);
        stale = false;
        if (el("logSummary").textContent !== summary) el("logSummary").textContent = summary;
        el("downloadLog").hidden = data.content == null;
        el("downloadLog").href = "/api/logs/" + day + "/download?rotation=" + encodeURIComponent(rotation);
    } catch (error) {
        if (current !== generation) return;
        const retain = refresh && displayed === selection;
        // A recovered poll must return the content even if the file itself is unchanged.
        version = null;
        stale = true;
        const summary = "Log unavailable. " + error.message + (retain ? " Showing the last successful read." : "");
        if (el("logSummary").textContent !== summary) el("logSummary").textContent = summary;
        if (!retain) {
            displayed = null;
            el("logContent").textContent = "No current log data.";
            el("older").disabled = el("downloadLog").hidden = true;
        }
    }
}
el("logForm").addEventListener("submit",event => { event.preventDefault(); readLog(); });
for (const id of ["logDate","rotation","errorsOnly"]) el(id).addEventListener("change", () => readLog());
el("autoRefresh").addEventListener("change",configureRefresh);
el("older").addEventListener("click",() => { el("autoRefresh").checked = false; configureRefresh(); readLog({before:older}); });
el("latest").addEventListener("click",() => readLog());
readLog();
