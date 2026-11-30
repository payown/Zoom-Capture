"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");

async function signInFromDialog(page, context, dialog, password) {
    const recovery = dialog.getByRole("link",{name:"Sign in in a new tab"});
    await recovery.waitFor();
    assert.ok(await recovery.evaluate(el => el === document.activeElement));
    const cdp = await context.newCDPSession(page);
    const {nodes} = await cdp.send("Accessibility.getFullAXTree");
    assert.ok(nodes.some(node => !node.ignored && node.role?.value === "link" &&
        node.name?.value === "Sign in in a new tab"));
    await cdp.detach();
    const opened = context.waitForEvent("page");
    await recovery.press("Enter");
    const login = await opened;
    await login.getByLabel("Dashboard password").fill(password);
    await login.getByRole("button",{name:"Sign in",exact:true}).press("Enter");
    await login.getByRole("heading",{name:"Dashboard",exact:true}).waitFor();
    await login.close();
    await page.bringToFront();
    assert.ok(await dialog.isVisible());
}

async function accountRecovery(page, context, origin, password, scan) {
    await page.goto(origin+"/accounts");
    const dialog = page.locator("#accountDialog");
    const committed = [];
    page.on("response", response => {
        const method = response.request().method();
        if (["PUT","POST","DELETE"].includes(method) && response.ok() &&
            new URL(response.url()).pathname.startsWith("/api/accounts")) committed.push(method);
    });
    for (const add of [true,false]) {
        const opener = add ? "Add Account" : "Edit Resume fixture";
        await page.getByRole("button",{name:opener,exact:true}).press("Enter");
        await dialog.waitFor();
        const name = add ? "Resume fixture" : "Renamed fixture";
        await dialog.locator("#accountName").fill(name);
        if (add) {
            await dialog.locator("#zoomAccountId").fill("fixture-resume-id");
            await dialog.locator("#zoomClientId").fill("fixture-resume-client");
            await dialog.locator("#hostMode").selectOption("selected");
            await dialog.locator("#hostIds").fill("fixture-host");
        }
        await dialog.locator("#zoomClientSecret").fill("temporary fixture input");
        await context.clearCookies();
        await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
        await dialog.getByRole("alert").getByText(/Session expired.*Reenter the client secret/).waitFor();
        assert.equal(await dialog.locator("#zoomClientSecret").inputValue(),"");
        await scan(page, "Accounts / expired " + (add ? "Add" : "Edit") + " dialog");
        await signInFromDialog(page,context,dialog,password);
        assert.equal(await dialog.locator("#accountName").inputValue(),name);
        assert.equal(await dialog.locator("#hostIds").inputValue(),"fixture-host");
        assert.equal(await dialog.locator("#zoomClientId").inputValue(),"fixture-resume-client");
        assert.deepEqual(committed,add ? [] : ["POST"]);
        await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
        assert.ok(await dialog.locator("#zoomClientSecret").evaluate(el => el === document.activeElement));
        await dialog.locator("#zoomClientSecret").fill("reentered disposable input");
        await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
        await dialog.waitFor({state:"hidden"});
        await page.waitForFunction(n => document.activeElement.getAttribute("aria-label") === "Edit " + n, name);
        assert.equal(await page.locator("#zoomClientSecret").inputValue(),"");
    }
    const remove = page.getByRole("button",{name:"Delete Renamed fixture",exact:true});
    await remove.press("Enter");
    const deletion = page.locator("#deleteDialog");
    await context.clearCookies();
    await deletion.getByRole("button",{name:"Delete",exact:true}).press("Enter");
    await deletion.getByRole("alert").getByText(/Session expired/).waitFor();
    await scan(page, "Accounts / expired Delete dialog");
    await signInFromDialog(page,context,deletion,password);
    await deletion.getByRole("button",{name:"Cancel",exact:true}).press("Enter");
    await page.waitForFunction(() => document.activeElement.getAttribute("aria-label") === "Delete Renamed fixture");
    assert.deepEqual(committed,["POST","PUT"]);
    await page.getByRole("button",{name:"Edit Renamed fixture",exact:true}).press("Enter");
    await dialog.locator("#zoomClientSecret").fill("discard this fixture value");
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
    assert.equal(await page.locator("#zoomClientSecret").inputValue(),"");

    // A second account action can start after focus returns and before the browser
    // delivers the previous dialog's native close event. Complete the Edit fetch last.
    await remove.press("Enter");
    await deletion.waitFor();
    const edit = page.getByRole("button",{name:"Edit Renamed fixture",exact:true});
    const account = await edit.evaluate(button => button.closest("[data-account]").dataset.account);
    await edit.evaluate(button => {
        const previous = document.querySelector("#deleteDialog");
        window.previousDialogClosed = new Promise(resolve =>
            previous.addEventListener("close",() => resolve(),{once:true}));
        previous.querySelector("[data-dismiss]").addEventListener("click",() => button.click(),{once:true});
    });
    await page.route(origin + "/api/accounts/" + encodeURIComponent(account), async route => {
        await page.evaluate(() => window.previousDialogClosed);
        await route.continue();
    },{times:1});
    await deletion.getByRole("button",{name:"Cancel",exact:true}).press("Enter");
    await dialog.waitFor();
    assert.ok(await dialog.locator("#accountName").evaluate(el => el === document.activeElement));
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
}

async function logAndExport(page, origin, first) {
    await page.clock.install();
    await page.goto(origin+"/logs");
    await page.locator("#logSummary").getByText(/Latest entries loaded/).waitFor();
    const content = page.locator("#logContent");
    const original = await content.textContent();
    assert.match(original,/ERROR fixture/);
    assert.ok(await page.locator("#older").isEnabled());
    const refresh = page.getByLabel("Refresh every 30 seconds");
    await refresh.press("Space");
    for (let attempt=0; attempt<2; attempt++) {
        await page.route("**/api/logs/*", route => route.abort("failed"),{times:1});
        const failed = page.waitForEvent("requestfailed", {predicate:r => r.url().includes("/api/logs/")});
        await page.clock.fastForward(30001);
        await failed;
        await page.locator("#logSummary").getByText(/Log unavailable.*last successful read/).waitFor();
        assert.equal(await content.textContent(),original);
    }
    await page.clock.fastForward(30001);
    await page.locator("#logSummary").getByText(/Log connection restored/).waitFor();
    assert.equal(await content.textContent(),original);
    assert.ok(await page.locator("#older").isEnabled());
    assert.ok(await page.locator("#downloadLog").isVisible());
    assert.ok(await refresh.evaluate(el => el === document.activeElement));
    await page.goto(origin+"/stats");
    await page.locator("#accountFilter").selectOption({label:"First fixture"});
    await page.getByRole("button",{name:"Apply filter"}).press("Enter");
    await page.locator("#appliedScope").getByText(/First fixture/).waitFor();
    const link = page.getByRole("link",{name:"Download export"});
    for (const format of ["csv","json"]) {
        await page.locator("#exportFormat").selectOption(format);
        const ready = page.waitForEvent("download");
        await link.press("Enter");
        const download = await ready;
        assert.ok(download.suggestedFilename().endsWith("."+format));
        const data = await fs.readFile(await download.path(),"utf8");
        if (format === "json") assert.deepEqual(JSON.parse(data).map(row => row.account_id),[first]);
        else assert.match(data,/Synthetic meeting/);
        assert.equal(new URL(page.url()).pathname,"/stats");
        assert.ok(await link.evaluate(el => el === document.activeElement));
    }
}

module.exports = async function checkRoundTwo(page, context, origin, password, first, scan) {
    await page.goto(origin+"/");
    await page.locator("#coverageStatus").getByText(/101 unresolved coverage gaps.*Page 1 shows 100/).waitFor();
    assert.equal(await page.locator("#coverageList li").count(),100);
    await page.getByRole("link",{name:"Next coverage gaps"}).press("Enter");
    await page.locator("#coverageStatus").getByText(/Page 2 shows 1/).waitFor();
    const departure = await page.locator("#coverageList li").innerText();
    await scan(page, "Dashboard / paged departed-host coverage");
    for (const needed of ["First fixture","departed-fixture","Meeting old-occurrence","File waiting-audio","Confirm"]) {
        assert.ok(departure.includes(needed));
    }
    await page.getByRole("link",{name:"Previous coverage gaps"}).press("Enter");
    await page.getByRole("link",{name:"Browse archive inventory"}).press("Enter");
    const candidates = page.getByRole("heading",{name:"Private recovery candidates"}).locator("..");
    await candidates.getByText(/\.part/).waitFor();
    assert.match(await candidates.innerText(),/outside verified totals/);
    await accountRecovery(page,context,origin,password,scan);
    await logAndExport(page,origin,first);
    console.log("Round-two coverage pagination, private inventory, keyboard sign-in, explicit resubmission, secret clearing, log recovery and real filtered downloads passed.");
};
