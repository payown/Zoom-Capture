"use strict";
async function apiFetch(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const mutates = !["GET", "HEAD"].includes(method);
    const meta = document.querySelector('meta[name="csrf-token"]');
    const headers = new Headers(options.headers || {});
    if (options.body && typeof options.body === "string") headers.set("Content-Type", "application/json");
    for (let attempt = 0; attempt < 2; attempt++) {
        if (mutates) headers.set("X-CSRF-Token", meta.content);
        const response = await fetch(url, {...options, headers, credentials:"same-origin", cache:"no-store",
            signal: options.signal || AbortSignal.timeout(90000)});
        if (response.status === 204) return null;
        const body = response.headers.get("content-type")?.includes("application/json")
            ? await response.json() : null;
        if (response.ok && body !== null) {
            const login = document.getElementById("sessionLogin");
            if (login && url !== "/api/csrf") login.hidden = true;
            return body;
        }
        if (mutates && attempt === 0 && response.status === 403 && body?.code === "csrf") {
            // Only replay after the server expressly rejected the request before mutation.
            const fresh = await apiFetch("/api/csrf");
            meta.content = fresh.token;
            document.querySelectorAll('input[name="csrf_token"]').forEach(input => {input.value=fresh.token;});
            continue;
        }
        const error = new Error(body?.error || ("Request failed (HTTP " + response.status + ")."));
        error.status = response.status;
        error.field = body?.field;
        if (response.status === 401 && !["/login","/setup"].includes(location.pathname)) {
            const link = document.getElementById("sessionLogin");
            if (link) link.hidden = false;
        }
        throw error;
    }
}

function showToast(message, type = "success") {
    const failed = ["error", "danger", "warning"].includes(type);
    document.getElementById(failed ? "formStatus" : "formError").textContent = "";
    document.getElementById(failed ? "formError" : "formStatus").textContent = message;
}

function formatBytes(value) {
    const bytes = Number(value || 0);
    const units = ["B", "KiB", "MiB", "GiB", "TiB"];
    const i = bytes > 0 ? Math.min(4,Math.max(0,Math.floor(Math.log(bytes)/Math.log(1024)))) : 0;
    return (bytes / 1024**i).toLocaleString(undefined,{maximumFractionDigits:1}) + " " + units[i];
}

const signOut = document.querySelector('form[action="/logout"]');
if (signOut) signOut.addEventListener("submit",async event => {
    event.preventDefault();
    try {
        signOut.elements.csrf_token.value = (await apiFetch("/api/csrf")).token;
        signOut.submit();
    } catch (error) { showToast(error.message,"error"); }
});
