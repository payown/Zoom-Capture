// Run the page's actual JavaScript in a VM with isolated DOM and API doubles.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const tick = () => new Promise(resolve => setImmediate(resolve));

function page(name, reply) {
    const source = fs.readFileSync(path.join(__dirname, '../../../templates', name + '.html'), 'utf8');
    const script = source.match(/<script>([\s\S]*?)<\/script>/)[1];
    const nodes = new Map();
    const calls = [];
    const intervals = [];
    const children = [{ checked: true, value: 'one' }, { checked: false, value: 'two' }];
    function element(id) {
        if (!nodes.has(id)) {
            const classes = new Set();
            nodes.set(id, { value: '', checked: false, classList: {
                add: name => classes.add(name), remove: name => classes.delete(name),
                contains: name => classes.has(name),
            }});
        }
        return nodes.get(id);
    }
    const context = {
        document: { getElementById: element, querySelectorAll: selector =>
            selector.includes(':checked') ? children.filter(child => child.checked) : children },
        confirm: () => true, setInterval: (fn, ms) => { intervals.push(ms); return 1; },
        clearInterval: () => {}, location: { reload() {} }, showToast() {},
        apiFetch: async (url, options) => { calls.push([url, options]); return reply(url); },
    };
    vm.createContext(context);
    vm.runInContext(script, context);
    return { element, calls, intervals, context };
}

test('child exclusion is omitted from the manual request when master stays checked', async () => {
    const ui = page('manual_run', () => ({}));
    ui.element('selectAll').checked = true;
    ui.element('targetDate').value = '2026-01-01';
    ui.context.startRun();
    await tick();
    assert.deepEqual(JSON.parse(ui.calls[0][1].body), { date: '2026-01-01' });
    assert.deepEqual(ui.intervals, [2000]);
    ui.element('selectAll').checked = false;
    ui.context.startRun();
    await tick();
    assert.deepEqual(JSON.parse(ui.calls[1][1].body).account_ids, ['one']);
});

test('idle dashboard takes one status sample without scheduling a later check', async () => {
    const ui = page('dashboard', url => url === '/api/status' ? { is_running: false } :
        { total_meetings: 1, total_duration_minutes: 60, total_downloaded: 1 });
    await tick();
    assert.equal(ui.calls.filter(([url]) => url === '/api/status').length, 1);
    assert.deepEqual(ui.intervals, []);
});

test('manual polling failure leaves prior progress visible and Start disabled', async () => {
    const ui = page('manual_run', () => { throw new Error('temporarily unavailable'); });
    ui.element('startBtn').disabled = true;
    ui.element('progressAccount').textContent = 'Previously observed';
    ui.context.checkProgress();
    await tick();
    assert.equal(ui.element('startBtn').disabled, true);
    assert.equal(ui.element('progressAccount').textContent, 'Previously observed');
    assert.equal(ui.element('progressCard').classList.contains('d-none'), false);
});
