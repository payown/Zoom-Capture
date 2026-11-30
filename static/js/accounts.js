'use strict';

const accountForm = document.getElementById('accountForm');
const accountDialog = document.getElementById('accountDialog');
const deleteDialog = document.getElementById('deleteDialog');
const list = document.getElementById('accountsBody');
const addButton = document.getElementById('addAccount');
let opener = addButton;
let editing = null;
let originalAccount = null;
let deleting = null;
let dialogGeneration = 0;

function closeDialog(dialog) {
    // close() restores focus before the native close event. Invalidate outstanding
    // work now so that event cannot discard an account action the user starts next.
    dialogGeneration++;
    dialog.querySelector('[data-session-recovery]').hidden = true;
    if (dialog === accountDialog) accountForm.elements.client_secret.value = '';
    const returnTo = opener.isConnected ? opener : addButton;
    dialog.close();
    returnTo.focus();
}

for (const dialog of [accountDialog, deleteDialog]) {
    dialog.querySelector('[data-dismiss]').addEventListener('click', () => closeDialog(dialog));
    dialog.addEventListener('cancel', event => {
        event.preventDefault();
        closeDialog(dialog);
    });
}
function coverageFields() {
    const selected = accountForm.elements.host_mode.value === 'selected';
    document.getElementById('hostList').hidden = !selected;
    accountForm.elements.host_ids.required = selected;
}
accountForm.elements.host_mode.addEventListener('change', coverageFields);

function fieldError(field, message) {
    document.getElementById(field.id + 'Error').textContent = message;
    field.setAttribute('aria-invalid', message ? 'true' : 'false');
}
accountForm.addEventListener('input', event => {
    if (event.target.id && document.getElementById(event.target.id + 'Error')) {
        fieldError(event.target, '');
    }
});
function recoverSession(dialog, error, alertElement) {
    if (error.status !== 401) return false;
    const recovery = dialog.querySelector('[data-session-recovery]');
    let explanation = 'Session expired. Sign in in a new tab, then return here.';
    if (dialog === accountDialog) {
        explanation += ' Your other entries are still in this form.';
        const secret = accountForm.elements.client_secret;
        if (secret.value || secret.required) {
            secret.value = '';
            secret.required = true;
            document.getElementById('secretRequirement').textContent = '(required)';
            document.getElementById('secretHint').textContent = 'Reenter the client secret after signing in.';
            explanation += ' Reenter the client secret before saving.';
        }
    }
    recovery.hidden = false;
    alertElement.textContent = explanation;
    recovery.querySelector('a').focus();
    return true;
}
function openAccount(button, data) {
    dialogGeneration++;
    opener = button;
    editing = data?.id || null;
    originalAccount = data;
    accountForm.reset();
    for (const field of accountForm.querySelectorAll('input,select,textarea')) {
        fieldError(field, '');
    }
    for (const key of ['custom_name','account_id','client_id','host_mode']) {
        accountForm.elements[key].value = data?.[key] || '';
    }
    accountForm.elements.host_ids.value = (data?.host_ids || []).join('\n');
    accountForm.elements.account_id.readOnly = Boolean(editing);
    accountForm.elements.client_secret.required = !editing;
    document.getElementById('secretRequirement').textContent = editing ? '(optional)' : '(required)';
    document.getElementById('secretHint').textContent = editing ? 'Leave blank to keep the current secret.' : '';
    document.getElementById('accountFormError').textContent = '';
    document.getElementById('accountDialogTitle').textContent = editing ? 'Edit Account' : 'Add Account';
    coverageFields();
    accountDialog.showModal();
    accountForm.elements.custom_name.focus();
}

addButton.addEventListener('click', () => openAccount(addButton, null));

function endpoint(id) {
    return '/api/accounts/' + encodeURIComponent(id);
}
list.addEventListener('change', async event => {
    const toggle = event.target;
    if (toggle.dataset.action !== 'enable') return;
    const row = toggle.closest('[data-account]');
    const enabled = toggle.checked;
    toggle.setAttribute('aria-disabled','true');
    try {
        const saved = await apiFetch(endpoint(row.dataset.account) + '/toggle',
            {method: 'PATCH', body: JSON.stringify({enabled})});
        toggle.checked = saved.enabled;
        showToast(saved.custom_name + (saved.enabled ? ' enabled.' : ' disabled.'));
    } catch (error) {
        toggle.checked = !enabled;
        showToast(error.message, 'danger');
    } finally {
        toggle.removeAttribute('aria-disabled');
    }
});

list.addEventListener('click', async event => {
    if (event.target.closest('[aria-disabled="true"]')) {
        event.preventDefault();
        return;
    }
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const row = button.closest('[data-account]');
    const id = row.dataset.account;
    const name = row.querySelector('[data-field="name"]').textContent;
    const generation = dialogGeneration;
    button.setAttribute('aria-disabled','true');
    try {
        if (button.dataset.action === 'edit') {
            const data = await apiFetch(endpoint(id));
            if (generation === dialogGeneration && !accountDialog.open && !deleteDialog.open) openAccount(button, data);
        } else if (button.dataset.action === 'delete') {
            dialogGeneration++;
            opener = button;
            deleting = row;
            document.getElementById('deleteName').textContent = name;
            document.getElementById('deleteError').textContent = '';
            deleteDialog.showModal();
        } else {
            const testCell = row.querySelector('[data-field="test"]');
            testCell.textContent = 'Testing authentication and recording access…';
            const result = await apiFetch(endpoint(id) + '/test', {method: 'POST'});
            const details = result.errors?.length ? ' ' + result.errors.join(' ') : '';
            let message = result.authenticated
                ? 'Authenticated. Recording discovery ' + result.discovery + '. Hosts checked: ' + result.hosts_checked + '.' + details
                : (result.error || 'Authentication failed.');
            testCell.textContent = message;
            showToast(name + '. ' + message, result.success ? 'success' : 'danger');
        }
    } catch (error) {
        if (button.dataset.action === 'test') row.querySelector('[data-field="test"]').textContent = error.message;
        showToast(error.message, 'danger');
    } finally {
        button.removeAttribute('aria-disabled');
    }
});

async function refreshSavedRow(id) {
    // Render with the same escaped server template as the initial page.
    const response = await fetch('/accounts', {headers: {Accept: 'text/html'}, cache: 'no-store', signal: AbortSignal.timeout(15000)});
    if (!response.ok || response.redirected) throw new Error('Refresh Accounts to view the saved change.');
    const page = new DOMParser().parseFromString(await response.text(), 'text/html');
    const incoming = [...page.querySelectorAll('#accountsBody [data-account]')].find(row => row.dataset.account === id);
    if (!incoming) throw new Error('Refresh Accounts to view the current list.');
    const row = document.importNode(incoming, true);
    const current = [...list.rows].find(item => item.dataset.account === id);
    if (current) current.replaceWith(row);
    else list.appendChild(row);
    document.getElementById('noAccounts').hidden = true;
    return row.querySelector('button[data-action="edit"]');
}

accountForm.addEventListener('submit', async event => {
    event.preventDefault();
    const summary = document.getElementById('accountFormError');
    let first;
    for (const field of accountForm.querySelectorAll('input,textarea,select')) {
        const invalid = field.required && !field.value.trim();
        fieldError(field, invalid ? 'This field is required.' : '');
        if (invalid && !first) first = field;
    }
    if (first) {
        summary.textContent = 'Complete the required fields.';
        first.focus();
        return;
    }
    const body = Object.fromEntries(new FormData(accountForm));
    body.host_ids = body.host_mode === 'selected' ? body.host_ids.split(/\r?\n/).map(x => x.trim()).filter(Boolean) : [];
    if (editing) {
        delete body.account_id;
        if (!body.client_secret) delete body.client_secret;
        for (const field of ['custom_name', 'client_id', 'host_mode', 'host_ids']) {
            if (JSON.stringify(body[field]) === JSON.stringify(originalAccount[field])) delete body[field];
        }
        // Coverage mode and its selected host list form one configuration change.
        if ('host_ids' in body || 'host_mode' in body) {
            body.host_mode = accountForm.elements.host_mode.value;
            body.host_ids = body.host_mode === 'selected' ? accountForm.elements.host_ids.value.split(/\r?\n/).map(x => x.trim()).filter(Boolean) : [];
        }
        body.revision = originalAccount.revision;
    }
    const save = accountForm.querySelector('[type="submit"]');
    if (save.hasAttribute('aria-disabled')) return;
    save.setAttribute('aria-disabled','true');
    const generation = dialogGeneration;
    try {
        const data = await apiFetch(editing ? endpoint(editing) : '/api/accounts',
            {method: editing ? 'PUT' : 'POST', body: JSON.stringify(body)});
        let message = 'Saved ' + data.custom_name + '.';
        try {
            const savedControl = await refreshSavedRow(data.id);
            if (generation === dialogGeneration) opener = savedControl;
        } catch (refreshError) {
            message += ' ' + refreshError.message;
        }
        if (generation === dialogGeneration) closeDialog(accountDialog);
        showToast(message);
    } catch (error) {
        if (generation !== dialogGeneration) {
            showToast(error.message, 'danger');
            return;
        }
        if (recoverSession(accountDialog, error, summary)) return;
        summary.textContent = error.message;
        if (error.status === 409 && error.message.includes('Account name')) {
            fieldError(accountForm.elements.custom_name, error.message);
            accountForm.elements.custom_name.focus();
        }
    } finally {
        save.removeAttribute('aria-disabled');
    }
});

document.getElementById('deleteConfirm').addEventListener('click', async event => {
    if (!deleting) return;
    const button = event.currentTarget;
    if (button.hasAttribute('aria-disabled')) return;
    button.setAttribute('aria-disabled','true');
    const row = deleting;
    const generation = dialogGeneration;
    try {
        await apiFetch(endpoint(row.dataset.account), {method: 'DELETE'});
        const next = (row.nextElementSibling || row.previousElementSibling)?.querySelector('button') || addButton;
        row.remove();
        document.getElementById('noAccounts').hidden = Boolean(list.rows.length);
        if (generation === dialogGeneration) {
            opener = next;
            deleting = null;
            closeDialog(deleteDialog);
        }
        showToast('Account removed from future runs.');
    } catch (error) {
        if (generation === dialogGeneration) {
            const alertElement = document.getElementById('deleteError');
            if (!recoverSession(deleteDialog, error, alertElement)) alertElement.textContent = error.message;
        } else showToast(error.message, 'danger');
    } finally {
        button.removeAttribute('aria-disabled');
    }
});
