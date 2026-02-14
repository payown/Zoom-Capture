/**
 * Zoom Capture - Core JavaScript
 * Plain vanilla JS + Fetch API
 */

// --- CSRF Token ---
function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
}

/**
 * Wrapper around fetch() that handles CSRF, JSON, and errors.
 */
async function apiFetch(url, options = {}) {
    const defaults = {
        headers: {
            'X-CSRF-Token': getCsrfToken(),
        },
    };

    // Set Content-Type for JSON bodies
    if (options.body && typeof options.body === 'string') {
        defaults.headers['Content-Type'] = 'application/json';
    }

    const merged = {
        ...defaults,
        ...options,
        headers: { ...defaults.headers, ...(options.headers || {}) },
    };

    const response = await fetch(url, merged);

    if (!response.ok) {
        let errorMsg;
        try {
            const errData = await response.json();
            errorMsg = errData.error || errData.message || response.statusText;
        } catch {
            errorMsg = response.statusText;
        }
        throw new Error(errorMsg);
    }

    // Handle 204 No Content
    if (response.status === 204) {
        return null;
    }

    const contentType = response.headers.get('content-type');
    if (contentType && contentType.includes('application/json')) {
        return response.json();
    }
    return response.text();
}

// --- Toast Notifications ---
function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    if (!container) return;

    const bgClass = {
        success: 'bg-success',
        danger: 'bg-danger',
        warning: 'bg-warning text-dark',
        info: 'bg-info',
    }[type] || 'bg-success';

    const toastId = 'toast-' + Date.now();
    const toastHtml = `
        <div id="${toastId}" class="toast align-items-center ${bgClass} text-white border-0"
             role="alert" aria-live="assertive" aria-atomic="true">
            <div class="d-flex">
                <div class="toast-body">${escapeHtmlGlobal(message)}</div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto"
                        data-bs-dismiss="toast" aria-label="Close"></button>
            </div>
        </div>
    `;

    container.insertAdjacentHTML('beforeend', toastHtml);
    const toastEl = document.getElementById(toastId);
    const toast = new bootstrap.Toast(toastEl, { delay: 5000 });
    toast.show();

    // Clean up after hidden
    toastEl.addEventListener('hidden.bs.toast', () => {
        toastEl.remove();
    });
}

function escapeHtmlGlobal(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
