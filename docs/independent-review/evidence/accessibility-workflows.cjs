"use strict";

// Uses only the repository's disposable Flask fixture. Expected defect observations
// are labeled separately from passing controls. No real provider or service is used.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { once } = require("node:events");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../..");

async function run() {
    const backend = spawn(process.env.BROWSER_TEST_PYTHON || "python",
        ["-I", "-B", "-u", path.join(root, "tests/browser/fixture.py")],
        { cwd: root, stdio: ["pipe", "pipe", "inherit"], windowsHide: true });
    const closed = once(backend, "close");
    let browser;
    try {
        const stream = createInterface({input:backend.stdout});
        const [firstLine] = await Promise.race([once(stream,"line"), closed.then(() => {
            throw Error("Disposable fixture exited before startup");
        })]);
        const {origin, setup_code} = JSON.parse(firstLine);
        assert.equal(new URL(origin).hostname,"127.0.0.1");
        browser = await chromium.launch({
            headless:true, executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
            args:["--disable-background-networking"]
        });
        const context = await browser.newContext({serviceWorkers:"block"});
        const outside = [];
        await context.route("**/*", route => {
            if (new URL(route.request().url()).origin === origin) return route.continue();
            outside.push(new URL(route.request().url()).origin);
            return route.abort();
        });
        const page = await context.newPage();
        page.setDefaultTimeout(7000);
        page.on("pageerror", error => {throw error;});
        await page.goto(origin + "/setup");
        await page.locator("#setupCode").fill(setup_code);
        await page.locator("#password").fill("Disposable review fixture password");
        await page.locator("#confirmPassword").fill("Disposable review fixture password");
        await page.getByRole("button",{name:"Create administrator account"}).press("Enter");
        await page.waitForURL(origin+"/");
        await page.goto(origin + "/accounts");
        const add = page.getByRole("button",{name:"Add Account",exact:true});
        const edit = page.getByRole("button",{name:"Edit First fixture",exact:true});
        const dialog = page.locator("#accountDialog");
        await edit.press("Enter");
        await dialog.waitFor();
        assert.equal(await page.locator("#zoomClientSecret").evaluate(el => el.required),false);
        assert.match(await page.locator("#secretHint").innerText(), /keep/);
        await dialog.getByRole("button",{name:"Cancel",exact:true}).press("Enter");
        await page.waitForFunction(() => document.activeElement.getAttribute("aria-label") === "Edit First fixture");
        await add.press("Enter");
        await dialog.waitFor();
        assert.equal(await page.locator("#zoomClientSecret").evaluate(el => el.required),true);
        await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
        assert.equal(await page.evaluate(() => document.activeElement.id),"accountName");
        const allLinked = await dialog.locator('[aria-invalid="true"]').evaluateAll(fields =>
            fields.every(field => field.getAttribute("aria-describedby").split(" ")
                .some(id => document.getElementById(id)?.textContent.includes("required"))));
        assert.equal(allLinked,true);
        console.log("CONTROL edit/cancel, add-after-edit, first required field focus and associated errors passed.");
        for (const [id,value] of Object.entries({
            accountName:"Temporary third enabled account", zoomAccountId:"test-operator",
            zoomClientId:"test-client", zoomClientSecret:"disposable placeholder"
        })) await page.locator("#"+id).fill(value);
        await page.locator("#hostMode").selectOption("all_active");
        // Simulate the ordinary response seen when a site session has elapsed
        // while the operator is entering credentials in the dialog.
        await page.route("**/api/accounts", route => route.fulfill({
            status:401, json:{error:"Sign in to continue."}
        }), {times:1});
        await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
        await dialog.getByText("Sign in to continue.",{exact:true}).waitFor();
        const recovery = page.locator("#sessionLogin a");
        assert.equal(await recovery.isVisible(),true);
        const cdp = await context.newCDPSession(page);
        const ax = await cdp.send("Accessibility.getFullAXTree");
        assert.equal(ax.nodes.some(node => !node.ignored && node.role?.value === "link"
            && node.name?.value === "Sign in in another tab"),false);
        await cdp.detach();
        await recovery.evaluate(el => el.focus());
        assert.equal(await page.evaluate(() => Boolean(document.activeElement.closest("dialog[open]"))),true);
        await page.keyboard.press("Escape");
        await add.press("Enter");
        await dialog.waitFor();
        assert.equal(await page.locator("#accountName").inputValue(),"");
        assert.equal(await page.locator("#zoomClientSecret").inputValue(),"");
        console.log("DEFECT expired session: recovery link is outside the modal accessibility tree, cannot receive focus, and reopening discards the draft.");
        await page.keyboard.press("Escape");
        const remove = page.getByRole("button",{name:"Delete Disabled fixture",exact:true});
        await remove.press("Enter");
        await page.locator("#deleteConfirm").press("Enter");
        await page.waitForFunction(() => document.activeElement.getAttribute("aria-label") === "Edit Second fixture");
        console.log("CONTROL delete committed on disposable data; keyboard focus transferred to surviving row.");

        await page.clock.install();
        await page.goto(origin+"/logs");
        await page.getByText(/INFO fixture started/).waitFor();
        await page.getByLabel("Refresh every 30 seconds").press("Space");
        await page.route("**/api/logs/*", route => route.abort("failed"),{times:1});
        await page.clock.fastForward(30001);
        await page.getByText("No current log data.",{exact:true}).waitFor();
        const next = page.waitForResponse(r => r.url().includes("/api/logs/") && r.url().includes("known="));
        await page.clock.fastForward(30001);
        const reply = await next;
        assert.equal(reply.status(),200);
        assert.equal((await reply.json()).unchanged,true);
        await page.evaluate(() => new Promise(resolve => queueMicrotask(resolve)));
        assert.match(await page.locator("#logSummary").innerText(),/unavailable/);
        assert.equal(await page.locator("#downloadLog").isVisible(),false);
        await page.getByRole("button",{name:"Latest entries"}).press("Enter");
        await page.getByText(/INFO fixture started/).waitFor();
        console.log("DEFECT logs: successful unchanged auto-refresh leaves error and disabled download after disruption; manual Latest entries restores content.");

        await page.goto(origin+"/stats");
        await page.getByText(/through .* UTC\./).waitFor();
        await page.locator("#accountFilter").selectOption({label:"First fixture"});
        await page.getByRole("button",{name:"Apply filter"}).press("Enter");
        await page.locator("#appliedScope").getByText(/First fixture/).waitFor();
        await page.locator("#exportFormat").selectOption("csv");
        const csv = page.waitForEvent("download");
        await page.locator("#exportLink").press("Enter");
        assert.match((await csv).suggestedFilename(),/\.csv$/);
        assert.equal(new URL(page.url()).pathname,"/stats");
        await page.locator("#exportFormat").selectOption("json");
        const jsonResponse = page.waitForResponse(r => new URL(r.url()).pathname === "/api/stats/export");
        await page.locator("#exportLink").press("Enter");
        const json = await jsonResponse;
        assert.match(json.headers()["content-type"],/application\/json/);
        assert.equal(json.headers()["content-disposition"],undefined);
        await page.waitForURL("**/api/stats/export?**");
        console.log("DEFECT JSON export: keyboard Download export replaces Statistics with a JSON document; CSV fires a browser download and preserves the filtered page.");

        await page.goto(origin+"/manual-run?job_id=fixture-hour");
        const job={job_id:"fixture-hour",kind:"manual",state:"running",current_account:"First fixture"};
        let hourPolls=0;
        await page.route("**/api/status?job_id=fixture-hour", route => {
            hourPolls++;
            return route.fulfill({json:{is_running:job.state==="running",selected_run:job}});
        });
        await page.locator("#refreshStatus").press("Enter");
        await page.locator("#jobAnnouncement").getByText(/Job started/).waitFor();
        const sameState = await page.locator("#jobAnnouncement").innerText();
        const runningPoll = page.waitForResponse(r => r.url().endsWith("/api/status?job_id=fixture-hour"));
        await page.clock.fastForward(61*60000);
        await runningPoll;
        assert.equal(await page.locator("#jobAnnouncement").innerText(),sameState);
        job.state="partial"; job.retry_required=1;
        await page.locator("#refreshStatus").press("Enter");
        await page.locator("#jobAnnouncement").getByText(/Job finished.*Partially successful.*1 require retry/).waitFor();
        assert.ok(hourPolls>=3);
        console.log("CONTROL tracked active job survived 61 simulated minutes and showed its own partial terminal state; browser clock jump, no hour-long load claim.");
        assert.deepEqual(outside,[]);
    } finally {
        if (browser) await browser.close();
        backend.stdin.end();
        await closed;
    }
}
run().catch(error => {console.error(error); process.exitCode=1;});
