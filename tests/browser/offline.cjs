"use strict";

const assert = require("node:assert/strict");
const axe = require("axe-core");

async function tabTo(page, target) {
  for (let i = 0; i < 70; i++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate(el => el === document.activeElement)) return;
  }
  throw new Error("Keyboard could not reach " + await target.textContent());
}

async function activate(page, target) {
  await tabTo(page, target);
  await page.keyboard.press("Enter");
}

async function checkDisabled(page, names) {
  for (const name of names) {
    const control = page.getByRole("button", {name, exact:true});
    assert.ok(await control.isDisabled(), name + " should be disabled");
    const descriptions = (await control.getAttribute("aria-describedby") || "").split(/\s+/);
    assert.ok(descriptions.includes("offlineInspection"), name + " lacks the offline explanation");
    assert.ok(await page.locator("#offlineInspection").isVisible());
    assert.match(await page.locator("#offlineInspection").innerText(), /paused.*operator approval/i);
  }
}

module.exports = async function freshOffline(browser, {origin, setup_code}, password, scan) {
  const context = await browser.newContext({serviceWorkers:"block", reducedMotion:"reduce"});
  const unexpected = [];
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on("pageerror", error => unexpected.push(error.message));
  try {
    await context.route("**/*", route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin === origin && url.pathname === "/__browser_test__/axe.js")
        return route.fulfill({contentType:"application/javascript", body:axe.source});
      if (url.origin === origin && (req.method() === "GET" || (req.method() === "POST" && url.pathname === "/api/setup")))
        return route.continue();
      unexpected.push(req.method() + " " + url.origin + url.pathname);
      return route.abort();
    });
    await page.goto(origin + "/setup");
    await page.locator("#setupCode").fill(setup_code);
    await page.locator("#password").fill(password);
    await page.locator("#confirmPassword").fill(password);
    await activate(page, page.getByRole("button", {name:"Create administrator account"}));
    await page.waitForURL(origin + "/");
    await page.locator("#quickStats").filter({hasText:"0 meetings"}).waitFor();
    await checkDisabled(page, ["Start scheduling", "Stop scheduling"]);
    await scan(page, "Fresh offline dashboard");
    await activate(page, page.getByRole("link", {name:"Open the Getting Started checklist"}));
    await page.waitForURL(origin + "/getting-started");
    await page.getByRole("heading", {level:1, name:"Getting Started"}).waitFor();
    const steps = page.locator("main ol > li");
    assert.equal(await steps.count(), 12);
    for (const [heading, status] of [
      ["Administrator account", "Enrolled and signed in"], ["Runtime readiness", "Offline inspection"],
      ["Local archive", "Archive directory needs attention"], ["Backup and restoration", "Restore drill requires operator verification"],
      ["Zoom accounts and recording hosts", "0 of 0 enabled accounts"], ["Dropbox destination", "Disconnected"],
      ["Provider connection tests", "Tests are paused during offline inspection"],
      ["First controlled download", "No manual single-date download recorded"],
      ["Local archive integrity", "0 verified local recordings"],
      ["Dropbox upload verification", "0 verified upload receipts"], ["Scheduled runs", "Paused for offline inspection"],
      ["Production readiness", "Operator review required"],
    ]) {
      const step = steps.filter({has:page.getByRole("heading",{name:heading,exact:true})});
      assert.ok((await step.innerText()).includes(status), heading + " should report " + status);
    }
    await scan(page, "Fresh offline Getting Started");
    const firstDownload = steps.filter({has:page.getByRole("heading", {name:"First controlled download"})});
    await activate(page, firstDownload.getByRole("link"));
    await page.getByRole("heading", {level:1,name:"Manual Run"}).waitFor();
    await checkDisabled(page, ["Start download"]);
    assert.ok(await page.getByRole("link", {name:"Add an account"}).isVisible());
    await activate(page, page.getByText("Which recording window should I use?", {exact:true}));
    await scan(page, "Fresh offline Manual Run with help");
    await activate(page, page.getByRole("navigation").getByRole("link", {name:"Dropbox"}));
    assert.equal(await page.locator("#connectionState").innerText(), "Disconnected");
    await activate(page, page.getByText("Register a Dropbox application for this installation", {exact:true}));
    await activate(page, page.getByText("Use a one-time code instead", {exact:true}));
    await checkDisabled(page, ["Connect to Dropbox", "Prepare authorization", "Check connection, folder and space",
      "Verify write access with a test file", "Retry failed uploads", "Check Dropbox receipts and folder inventory"]);
    await scan(page, "Fresh offline Dropbox setup with help");
    await tabTo(page, page.getByLabel("Dropbox archive folder"));
    assert.deepEqual(unexpected, [], "Fresh offline workflow attempted a write, an external request or a JavaScript error");
  } finally { await context.close(); }
};
