"use strict";

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const readline = require("node:readline");
const path = require("node:path");
const { chromium } = require("playwright");
const axe = require("axe-core");

const root = path.resolve(__dirname, "../..");
const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa"];
const findings = [];
const pagesScanned = [];
const externalRequests = [];
const pageErrors = [];

function startFixture(...options) {
  const image = process.env.BROWSER_TEST_IMAGE;
  const command = image ? "docker" : process.env.BROWSER_TEST_PYTHON || process.env.PYTHON || "python";
  const args = image ? ["run", "--rm", "-i", "--network", "host", "--entrypoint", "python",
    "--mount", `type=bind,src=${__dirname},dst=/app/tests/browser,readonly`, image,
    "-I", "-B", "-u", "/app/tests/browser/fixture.py"] : ["-I", "-B", "-u", path.join(__dirname, "fixture.py")];
  const backend = spawn(command, [...args, ...options],
    { cwd: root, stdio: ["pipe", "pipe", "inherit"], windowsHide: true });
  const stopped = new Promise(resolve => backend.once("close", resolve));
  const ready = new Promise((resolve, reject) => {
    const lines = readline.createInterface({ input: backend.stdout });
    const timeout = setTimeout(() => reject(new Error("Fixture startup timed out")), 20000);
    backend.once("error", reject);
    backend.once("exit", code => { clearTimeout(timeout); reject(new Error("Fixture exited: " + code)); });
    lines.once("line", line => {
      clearTimeout(timeout);
      try { resolve(JSON.parse(line)); } catch (err) { reject(err); }
    });
  });
  return { ready, async stop() {
    backend.stdin.end();
    assert.equal(await stopped, 0, "Fixture exited with errors");
  } };
}

async function hasText(page, selector, pattern) {
  await page.waitForFunction(([s, p]) =>
    new RegExp(p,"i").test(document.querySelector(s)?.textContent || ""), [selector, pattern]);
}

async function keyboardActivate(locator) {
  await locator.focus();
  await locator.press("Enter");
}

async function scan(page, name) {
  await page.evaluate(() => document.fonts.ready);
  await page.addScriptTag({url:new URL("/__browser_test__/axe.js",page.url()).href});
  const result = await page.evaluate(async runTags => {
    const r = await window.axe.run(document, { runOnly: { type: "tag", values: runTags } });
    return {
      violations:r.violations.map(v => ({id:v.id, nodes:v.nodes.map(n => n.target)})),
      incomplete:r.incomplete.map(v => ({id:v.id, nodes:v.nodes.map(n => n.target)})), passes:r.passes.length
    };
  }, tags);
  pagesScanned.push(name);
  console.log(JSON.stringify({view:name, ...result}));
  if (result.violations.length) findings.push({view:name, violations:result.violations});
  await page.setViewportSize({width:320, height:720});
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const widths = await page.evaluate(() => ({
    client: document.documentElement.clientWidth, scroll:document.documentElement.scrollWidth
  }));
  if (widths.scroll > widths.client + 1) findings.push({view:name,reflow:widths});
  await page.setViewportSize({width:1280, height:800});
}

async function main() {
  const fixture = startFixture();
  let browser;
  try {
    const {origin, setup_code, first} = await fixture.ready;
    const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || process.env.AUDIT_CHROME;
    browser = await chromium.launch({headless:true, executablePath, args:["--disable-background-networking"]});
    const context = await browser.newContext({
      viewport:{width:1280,height:800}, reducedMotion:"reduce", serviceWorkers:"block"
    });
    // Browser requests may only reach the disposable Flask instance. The Python fixture separately
    // blocks all requests.Session sends and replaces the real worker entry point.
    await context.route("**/*", route => {
      if (route.request().url() === origin + "/__browser_test__/axe.js") {
        return route.fulfill({contentType:"application/javascript",body:axe.source});
      }
      if (new URL(route.request().url()).origin === origin) return route.continue();
      externalRequests.push(new URL(route.request().url()).origin);
      return route.abort();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    page.on("pageerror", e => pageErrors.push(e.message));
    console.log(JSON.stringify({browser:browser.version(),playwright:require("playwright/package.json").version,
      axe:axe.version, tags}));
    const go = async url => { await page.goto(origin + url); await page.locator("main h1").waitFor(); };
    const password = "Only a disposable fixture password";
    await go("/setup");
    await scan(page,"Setup");
    await page.keyboard.press("Tab");
    assert.equal(await page.locator("a.skip").evaluate(e => e === document.activeElement), true);
    await page.keyboard.press("Enter");
    assert.equal(await page.locator("main").evaluate(e => e === document.activeElement),true);
    await page.locator("#setupCode").fill("invalid synthetic owner code");
    await page.locator("#password").fill(password);
    await page.locator("#confirmPassword").fill(password);
    await page.getByRole("button",{name:"Create administrator account"}).press("Enter");
    await hasText(page, '#formError[role="alert"]', ".+");
    await page.locator("#setupCode").fill(setup_code);
    await page.getByRole("button",{name:"Create administrator account"}).press("Enter");
    await page.waitForURL(origin + "/");
    await page.getByRole("button",{name:"Sign out"}).press("Enter");
    await page.waitForURL(origin + "/login");
    await scan(page,"Sign In");
    await page.locator("#password").fill("wrong fixture passphrase");
    await page.locator("#password").press("Enter");
    await hasText(page,'#formError[role="alert"]',"invalid");
    await page.locator("#password").fill(password);
    await page.locator("#password").press("Enter");
    await page.waitForURL(origin + "/");

    for (const [url,name] of [["/","Dashboard"],["/getting-started","Getting Started"],["/accounts","Accounts"],["/settings","Settings"],
      ["/manual-run","Manual Run"],["/logs","Logs"],["/stats","Statistics"],["/archive","Archive"],
      ["/dropbox","Dropbox archive"]]) {
      await go(url);
      assert.equal(await page.locator('nav [aria-current="page"]').count(),1);
      if (url === "/stats") {
        await hasText(page,"#accountTable tbody","First fixture");
        await hasText(page,"#topicsTable tbody","Synthetic meeting");
        await hasText(page,"#appliedScope","UTC");
      }
      await scan(page,name);
      if (url === "/getting-started") {
        const steps = page.getByRole("main").getByRole("listitem");
        assert.equal(await steps.count(),12);
        await steps.filter({has:page.getByRole("heading",{name:"Zoom accounts and recording hosts"})})
          .getByRole("link").press("Enter");
        const guide = page.locator("#zoomGuide");
        await guide.locator("summary").press("Enter");
        assert.ok(await guide.getByRole("heading",{name:"Scopes used by Zoom Capture"}).isVisible());
        await scan(page,"Zoom setup guide expanded");
        await page.getByRole("navigation").getByRole("link",{name:"Getting Started"}).press("Enter");
        await hasText(page,"main","2 of 2 enabled accounts have recording hosts selected");
      }
      if (url === "/dropbox") {
        await page.getByLabel("Dropbox app key").fill("fixtureappkey");
        await keyboardActivate(page.getByText("Use a one-time code instead", {exact:true}));
        await page.getByRole("button",{name:"Prepare authorization"}).press("Enter");
        await page.getByLabel("One-time Dropbox authorization code").waitFor();
        const link = new URL(await page.locator("#authorizeDropbox").getAttribute("href"));
        assert.equal(link.origin + link.pathname, "https://www.dropbox.com/oauth2/authorize");
        await scan(page, "Dropbox authorization");
      }
      if (url === "/accounts") {
        const tester = page.getByRole("button",{name:"Test connection for First fixture"});
        const row = page.getByRole("row").filter({has:tester});
        for (const success of [true,false]) {
          let release;
          const allowResponse = new Promise(resolve => { release = resolve; });
          await page.route("**/api/accounts/*/test",async route => {
            await allowResponse;
            await route.fulfill({status:success ? 200 : 403, json:success ?
              {success:true,authenticated:true,discovery:"complete",hosts_checked:2,errors:[]} :
              {error:"Synthetic permission denied."}});
          },{times:1});
          await keyboardActivate(tester);
          try {
            await row.getByText(/Testing authentication/).waitFor();
            assert.ok(await tester.evaluate(el => document.activeElement === el),"Busy credential test lost focus");
          } finally { release(); }
          await row.getByText(success ? /Hosts checked: 2/ : /Synthetic permission denied/).waitFor();
          assert.ok(await tester.evaluate(el => document.activeElement === el),"Finished credential test lost focus");
        }
        for (const label of ["Add Account","Edit First fixture","Delete First fixture"]) {
          const opener=page.getByRole("button",{name:label,exact:true});
          await keyboardActivate(opener);
          const dialog=page.getByRole("dialog");
          await dialog.waitFor();
          await page.waitForFunction(() => document.activeElement.closest("dialog[open]"));
          await scan(page,"Accounts / " + label.split(" ")[0] + " dialog");
          const selectors = label.startsWith("Edit") ? ["#credentialHelp", "#secretHint", "#hostIds"] :
            label.startsWith("Delete") ? ["#deleteName"] : ["#credentialHelp"];
          for (const selector of selectors) {
            const contrast = await dialog.locator(selector).evaluate(node => {
              const rgb = css => css.match(/[\d.]+/g).slice(0,3).map(Number).map(c => {
                const value = c / 255;
                return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;
              }).reduce((sum, value, i) => sum + value * [.2126,.7152,.0722][i], 0);
              let surface = node;
              while (getComputedStyle(surface).backgroundColor === "rgba(0, 0, 0, 0)") surface = surface.parentElement;
              const fg = rgb(getComputedStyle(node).color), bg = rgb(getComputedStyle(surface).backgroundColor);
              return (Math.max(fg,bg) + .05) / (Math.min(fg,bg) + .05);
            });
            assert.ok(contrast >= 4.5, selector + " text contrast below 4.5:1");
            console.log(selector + " computed foreground/background contrast " + contrast.toFixed(2) + ":1");
          }
          if (label === "Add Account") {
            await dialog.getByRole("button",{name:"Save",exact:true}).press("Enter");
            await hasText(page,'#accountFormError[role="alert"]',".+");
            assert.equal(await page.locator("#accountName").getAttribute("aria-invalid"),"true");
          }
          await page.keyboard.press("Tab");
          assert.ok(await dialog.evaluate(el => el.contains(document.activeElement)));
          await page.keyboard.press("Escape");
          await dialog.waitFor({state:"hidden"});
          assert.equal(await opener.evaluate(el => el === document.activeElement),true);
        }
      }
      if (url === "/settings") {
        await keyboardActivate(page.getByRole("button",{name:"Test Paths"}));
        await hasText(page,'#pathTestResult[role="status"]',".+");
        const zone = page.getByLabel("Time zone",{exact:true});
        await zone.fill("Not-A-Zone");
        await page.getByRole("button",{name:"Save Settings"}).press("Enter");
        await hasText(page,"#timezoneError","Enter a time zone");
        assert.ok(await zone.evaluate(el => el === document.activeElement && el.getAttribute("aria-invalid") === "true"));
        await zone.fill("UTC");
        assert.equal(await zone.getAttribute("aria-invalid"),null);
      }
      if (url === "/logs") {
        await hasText(page,"#logContent","INFO fixture started");
        await page.getByLabel("Show errors and warnings only").press("Space");
        await page.waitForFunction(() => !document.querySelector("#logContent").textContent.includes("INFO"));
        await hasText(page,"#logContent","ERROR fixture needs attention");
        await page.locator("#rotation").selectOption("1");
        await hasText(page,"#logContent","WARNING prior synthetic entry");
        assert.ok((await page.locator("#downloadLog").getAttribute("href")).endsWith("rotation=1"));
      }
      if (url === "/stats") {
        for (const id of ["typesToggle","dailyToggle"]) {
          const button = page.locator("#"+id);
          const controlled = page.locator("#"+await button.getAttribute("aria-controls"));
          assert.equal(await button.getAttribute("aria-expanded"),"false");
          await keyboardActivate(button);
          assert.equal(await button.getAttribute("aria-expanded"),"true");
          assert.ok(await controlled.getByRole("table").isVisible());
          assert.ok(await controlled.getByRole("columnheader").count() > 0);
          await button.press("Enter");
          assert.equal(await button.getAttribute("aria-expanded"),"false");
        }
      }
      if (url === "/archive") await page.getByText(/unidentified-fixture\.m4a/).waitFor();
    }

    await go("/manual-run");
    await page.waitForFunction(() => !document.querySelector("#startBtn").disabled);
    await page.getByLabel("Second fixture",{exact:true}).press("Space");
    assert.equal(await page.locator("#selectAll").evaluate(el => el.indeterminate),true);
    assert.ok(await page.getByLabel(/Disabled fixture/).isDisabled());

    const job = {
      job_id:"browser-fixture-job",kind:"manual",state:"running",accounts_processed:0,
      current_account:"First fixture",current_operation:"Discovering",recordings_discovered:1,
      recordings_downloaded:0,recordings_skipped:0,accounts:[],errors:[]
    };
    let statusMode = "running";
    await page.route("**/api/status?job_id=browser-fixture-job", route => {
      if (statusMode === "offline") return route.abort("failed");
      if (statusMode === "unauthorized") return route.fulfill({status:401,json:{error:"Sign in to continue."}});
      const selected = statusMode==="complete" ? {...job,state:"partial",recordings_downloaded:1,
        retry_required:1,errors:[{type:"TRANSFER_FAILURE",account:"First fixture",meeting:"sample-meeting",
          file:"sample-file",error:"Fixture transfer pending."}]} : job;
      return route.fulfill({json:{is_running:statusMode!=="complete",selected_run:selected,
        last_attempted_run:selected,current_account:selected.current_account}});
    });
    const posted = page.waitForRequest(r => r.url() === origin+"/api/manual-run" && r.method()==="POST");
    await keyboardActivate(page.getByRole("button",{name:"Start download"}));
    assert.deepEqual((await posted).postDataJSON().account_ids,[first]);
    await hasText(page,'#jobAnnouncement[role="status"]',"job started");
    assert.ok(await page.locator("#startBtn").evaluate(el => document.activeElement === el),
      "Starting the job moved keyboard focus");
    assert.equal(new URL(page.url()).searchParams.get("job_id"),job.job_id);
    const refresh=page.getByRole("button",{name:"Refresh status"});
    statusMode="offline";
    await keyboardActivate(refresh);
    await hasText(page,"#pollStatus","stale");
    await hasText(page,'#jobAnnouncement[role="status"]',"unavailable");
    statusMode="running";
    await refresh.press("Enter");
    await hasText(page,"#jobAnnouncement","restored");
    statusMode="unauthorized";
    await refresh.press("Enter");
    await hasText(page,"#pollStatus","session expired");
    await page.locator("#statusSignIn").waitFor();
    statusMode="complete";
    await refresh.press("Enter");
    await hasText(page,'#jobAnnouncement[role="status"]',"job finished.*partially successful");
    await hasText(page,"#jobDetails","Fixture transfer pending");
    await hasText(page,"#jobDetails","Meeting sample-meeting");
    await hasText(page,"#jobDetails","File sample-file");
    assert.doesNotMatch(await page.locator("#jobAnnouncement").textContent(),/sample-meeting|sample-file/);
    assert.ok(await refresh.evaluate(el => document.activeElement === el));
    await page.reload();
    await hasText(page,"#jobSummary","partially successful");
    await scan(page,"Manual Run / terminal partial result");
    await require("./round2.cjs")(page,context,origin,password,first,scan);
    await require("./oauth.cjs")(browser, origin, password, scan);
    const offline = startFixture("--fresh-offline");
    try {
      await require("./offline.cjs")(browser, await offline.ready, password, scan);
    } finally { await offline.stop(); }
    assert.deepEqual(externalRequests, [], "Unexpected external browser requests");
    assert.deepEqual(pageErrors, [], "Application JavaScript errors");
    assert.deepEqual(findings, [], "WCAG rule or narrow viewport regressions");
    console.log("Passed keyboard, error, status, selection, archive and table workflows. " +
      pagesScanned.length + " WCAG and 320px views checked.");
  } finally {
    try { if (browser) await browser.close(); }
    finally { await fixture.stop(); }
  }
}
main().catch(error => { console.error(error); process.exitCode=1; });
