"use strict";

async function finishDropbox() {
    const query = new URLSearchParams(location.search);
    history.replaceState(null, "", "/oauth/dropbox/callback");
    const allowed = ["state", "code", "error", "error_description", "error_uri"];
    const malformed = [...query.keys()].some(key => !allowed.includes(key) || query.getAll(key).length !== 1);
    if (malformed || !query.has("state") || query.has("code") === query.has("error")) {
        showToast("Incomplete Dropbox return. Start a new connection from Dropbox settings.", "error");
        return;
    }
    const field = query.has("error") ? "error" : "code";
    try {
        const csrf = await apiFetch("/api/csrf");
        document.querySelector('meta[name="csrf-token"]').content = csrf.token;
        const result = await apiFetch("/api/dropbox/connect", {
            method: "POST",
            body: JSON.stringify({mode: "browser", state: query.get("state"), [field]: query.get(field)})
        });
        showToast(result.message);
    } catch (error) {
        const message = error.status === 401 ? "Your sign-in expired. Sign in at Dropbox settings and start a new connection."
            : error.status ? error.message : "The connection result is unavailable. Review Dropbox settings before retrying.";
        showToast(message, "error");
    }
}

finishDropbox();
