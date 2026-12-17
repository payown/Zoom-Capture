'use strict';

const settingsForm = document.getElementById('settingsForm');
settingsForm.addEventListener('input', event => {
    const message = document.getElementById(event.target.id + 'Error');
    if (message) {
        event.target.removeAttribute('aria-invalid');
        message.textContent = '';
    }
});
function currentSettings() {
    const data = Object.fromEntries(new FormData(settingsForm));
    for (const field of ['history_days', 'reconciliation_days', 'participant_retention_days']) {
        data[field] = Number(data[field]);
    }
    data.collect_participants = settingsForm.elements.collect_participants.checked;
    return data;
}
let originalSettings = currentSettings();
let settingsRevision = JSON.parse(settingsForm.dataset.revision);
settingsForm.addEventListener('submit', async event => {
    event.preventDefault();
    const status = document.getElementById('settingsResult');
    const current = currentSettings();
    const changed = Object.fromEntries(Object.entries(current).filter(([key,value]) => value !== originalSettings[key]));
    if (!Object.keys(changed).length) {
        status.textContent = 'Settings are already saved.';
        return;
    }
    const save = settingsForm.querySelector('[type="submit"]');
    if (save.hasAttribute('aria-disabled')) return;
    save.setAttribute('aria-disabled','true');
    try {
        const saved = await apiFetch('/api/settings', {method: 'PUT', body: JSON.stringify({...changed, revision: settingsRevision})});
        for (const key of Object.keys(changed)) {
            originalSettings[key] = saved[key];
            settingsRevision[key] = saved.revision[key];
        }
        status.textContent = 'Settings saved.';
    } catch (error) {
        const field = settingsForm.elements.namedItem(error.field || '');
        const message = field && document.getElementById(field.id + 'Error');
        if (message) {
            status.textContent = 'Review ' + field.labels[0].textContent.trim() + ' and save again.';
            field.setAttribute('aria-invalid','true');
            message.textContent = error.message;
            field.focus();
        } else {
            status.textContent = error.message;
        }
    } finally {
        save.removeAttribute('aria-disabled');
    }
});

document.getElementById('testPaths').addEventListener('click', async event => {
    const result = document.getElementById('pathTestResult');
    const button = event.currentTarget;
    if (button.hasAttribute('aria-disabled')) return;
    button.setAttribute('aria-disabled','true');
    result.textContent = 'Checking directory access…';
    try {
        const response = await apiFetch('/api/settings/test-paths', {method: 'POST',
            body: JSON.stringify({base_archive_path: settingsForm.elements.base_archive_path.value,
                log_path: settingsForm.elements.log_path.value})});
        result.textContent = response.success ? 'Entered directories are writable.' : response.error;
    } catch (error) {
        result.textContent = 'Path test failed. ' + error.message;
    } finally {
        button.removeAttribute('aria-disabled');
    }
});
