"use strict";

const dropboxControls = document.getElementById("dropboxControls");
const dropboxPolicy = document.getElementById("dropboxSettings");
const dropboxReport = document.getElementById("dropboxReport");
const dropboxFollow = document.getElementById("followDropbox");
const dropboxCode = document.getElementById("dropboxCode");
const steps = document.getElementById("authorizationSteps");
let changingDropbox = false;
let refreshingDropbox = false;

async function dropboxPost(action, data = {}) {
    const response = await apiFetch("/api/dropbox/" + action, {
        method: "POST",
        body: JSON.stringify({...data, revision: dropboxControls.dataset.revision})
    });
    if (response.revision) dropboxControls.dataset.revision = response.revision;
    return response;
}

function handleDropbox(id, action) {
    const element = document.getElementById(id);
    const eventName = element.tagName === "FORM" ? "submit" : "click";
    element.addEventListener(eventName, async event => {
        event.preventDefault();
        if (changingDropbox) return;
        changingDropbox = true;
        showToast("Processing Dropbox request…");
        try {
            await action(event);
        } catch (error) {
            if (id === "connectDropbox") document.getElementById("restartDropbox").hidden = false;
            const expired = error.status === 401;
            if (expired) {
                dropboxCode.value = "";
                steps.hidden = true;
                document.getElementById("authorizeDropbox").removeAttribute("href");
            }
            showToast(expired ? "Sign in in another tab, then retry. Prepare a new authorization if you were connecting Dropbox." : error.message, "error");
        } finally {
            changingDropbox = false;
        }
    });
}

handleDropbox("prepareDropbox", async event => {
    document.getElementById("restartDropbox").hidden = true;
    const manual = event.submitter?.id === "prepareManual";
    const response = await dropboxPost("authorization", {
        app_key: document.getElementById("dropboxKey").value.trim(), mode: manual ? "manual" : "browser"
    });
    dropboxCode.value = "";
    if (!manual) {
        location.assign(response.authorization_url);
        return;
    }
    const link = document.getElementById("authorizeDropbox");
    link.href = response.authorization_url;
    steps.hidden = false;
    showToast("Authorization prepared. Open Dropbox and return with the one-time code.");
    link.focus();
});

handleDropbox("connectDropbox", async () => {
    const code = dropboxCode.value;
    dropboxCode.value = "";
    const response = await dropboxPost("connect", {code});
    steps.hidden = true;
    document.getElementById("connectionState").textContent = "Grant saved for Dropbox account " + response.account_id + ".";
    document.getElementById("connectDropboxBrowser").textContent = "Reauthorize Dropbox";
    document.getElementById("disconnectDropbox").disabled = false;
    document.getElementById("dropboxRoot").focus();
    showToast(response.message);
});

handleDropbox("disconnectDropbox", async () => {
    const response = await dropboxPost("disconnect");
    document.getElementById("connectionState").textContent = "Disconnected";
    document.getElementById("connectDropboxBrowser").textContent = "Connect to Dropbox";
    document.getElementById("disconnectDropbox").disabled = true;
    dropboxPolicy.elements.enabled.checked = false;
    dropboxPolicy.elements.retention.value = "keep";
    dropboxPolicy.elements.delete_authorized.checked = false;
    steps.hidden = true;
    dropboxCode.value = "";
    document.getElementById("dropboxKey").focus();
    showToast(response.message);
});

for (const [id, write] of [["testDropbox", false], ["writeDropbox", true]]) {
    handleDropbox(id, async () => {
        const info = await dropboxPost("test", {root: dropboxPolicy.elements.root.value, write});
        const usage = info.used == null ? "" : " Used " + formatBytes(info.used) + ".";
        const total = info.allocated == null ? "" : " Allocated " + formatBytes(info.allocated) + ".";
        const email = info.verified_email ? " Verified email " + info.verified_email + "." : "";
        showToast(info.message + email + " Account ID " + info.account_id + ". Destination " + info.destination + "." + usage + total);
    });
}

handleDropbox("dropboxSettings", async () => {
    const f = dropboxPolicy.elements;
    const response = await dropboxPost("settings", {
        enabled: f.enabled.checked, root: f.root.value,
        retention: f.retention.value, retention_days: Number(f.retention_days.value),
        delete_authorized: f.delete_authorized.checked
    });
    f.delete_authorized.checked = false;
    showToast(response.message);
});

for (const [id, action] of [["retryDropbox", "retry"], ["reconcileDropbox", "reconcile"]]) {
    handleDropbox(id, async () => showToast((await dropboxPost(action)).message));
}

async function refreshDropbox(manual) {
    if (refreshingDropbox || changingDropbox) return;
    if (!manual && dropboxReport.contains(document.activeElement)) return;
    refreshingDropbox = true;
    try {
        const result = await apiFetch("/api/dropbox/status?page=" + dropboxReport.dataset.page);
        let message = "Dropbox status refreshed.";
        const previous = JSON.parse(dropboxReport.dataset.counts);
        let changed = false;
        for (const [key, label] of [
            ["queued", "queued"], ["uploading", "uploading"], ["awaiting_verification", "awaiting verification"],
            ["verified", "verified in Dropbox"], ["upload_failed", "failed uploads"],
            ["verification_failed", "failed verifications"], ["moved", "moved"], ["action_required", "requiring action"]
        ]) {
            const count = result.counts[key] || 0;
            if (count !== (previous[key] || 0)) {
                message += " " + count + " " + label + ".";
                changed = true;
            }
        }
        if (result.pending_bytes > Number(dropboxReport.dataset.pending)) {
            message += " Backlog increased to " + formatBytes(result.pending_bytes) + ".";
            changed = true;
        }
        // The authenticated server renders the report with Jinja autoescaping.
        if (dropboxReport.innerHTML.trim() !== result.report.trim()) dropboxReport.innerHTML = result.report;
        dropboxReport.dataset.counts = JSON.stringify(result.counts);
        dropboxReport.dataset.pending = String(result.pending_bytes);
        if (manual || changed) showToast(message);
    } catch (error) {
        dropboxFollow.checked = false;
        showToast("Dropbox status is stale. " + error.message + " Refresh status to try again.", "error");
    } finally {
        refreshingDropbox = false;
    }
}

document.getElementById("refreshDropbox").addEventListener("click", () => refreshDropbox(true));
dropboxReport.addEventListener("submit", async event => {
    const form = event.target;
    if (!form.matches(".ambiguousUpload")) return;
    event.preventDefault();
    if (changingDropbox) return;
    changingDropbox = true;
    try {
        const result = await dropboxPost("retry-ambiguous", {
            object_key: form.elements.object_key.value, confirm: form.elements.confirm.checked
        });
        form.elements.confirm.checked = false;
        showToast(result.message + " Refresh status to check progress.");
    } catch (error) {
        form.elements.confirm.checked = false;
        showToast(error.message + " Review this recording again before retrying.", "error");
    } finally {
        changingDropbox = false;
    }
});
setInterval(() => {
    if (dropboxFollow.checked && !document.hidden) refreshDropbox(false);
}, 15000);
