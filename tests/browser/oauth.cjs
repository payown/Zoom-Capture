"use strict";

const assert = require("node:assert/strict");
const net = require("node:net");
const { once } = require("node:events");
const axe = require("axe-core");

// A local TCP forward preserves the original Host header, as ssh -L does.
// The browser has separate sites for consent and the callback, and normal cookie rules.
module.exports = async function browserAuthorization(browser, backendOrigin, password, scan) {
  const origin = "http://localhost:5500";
  const callback = origin + "/oauth/dropbox/callback";
  const backend = new URL(backendOrigin);
  const forward = net.createServer(browserSocket => {
    const backendSocket = net.connect(Number(backend.port), backend.hostname);
    browserSocket.on("error", () => backendSocket.destroy());
    backendSocket.on("error", () => browserSocket.destroy());
    browserSocket.once("close", () => backendSocket.destroy());
    browserSocket.pipe(backendSocket).pipe(browserSocket);
  });
  forward.listen(5500, "127.0.0.1");
  await once(forward, "listening");
  let context;
  try {
    context = await browser.newContext({serviceWorkers: "block"});
    const page = await context.newPage();
    let decision;
    const unexpected = [];
    const callbackCookies = [];
    await context.route("**/*", async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin === origin) {
        if (url.pathname === "/__browser_test__/axe.js")
          return route.fulfill({contentType: "application/javascript", body: axe.source});
        if (url.pathname === "/oauth/dropbox/callback" && url.search)
          callbackCookies.push(Boolean((await request.allHeaders()).cookie));
        return route.continue();
      }
      if (url.origin === "https://www.dropbox.com" && url.pathname === "/oauth2/authorize") {
        const p = url.searchParams;
        assert.equal(p.get("redirect_uri"), callback);
        assert.equal(p.get("token_access_type"), "offline");
        assert.equal(p.get("code_challenge_method"), "S256");
        assert.equal(p.get("client_id"), "browserFixture");
        assert.ok(p.get("state")?.length >= 32);
        const response = new URL(callback);
        response.searchParams.set("state", p.get("state"));
        if (decision === "approve") response.searchParams.set("code", "fixture-" + p.get("code_challenge"));
        else response.searchParams.set("error", "access_denied");
        const href = response.href.replaceAll("&", "&amp;");
        // An actual cross-site link activation exercises the browser's Strict-cookie policy.
        return route.fulfill({contentType: "text/html", body:
          '<!doctype html><title>Fixture consent</title><a href="' + href + '">Return with decision</a>'});
      }
      unexpected.push(url.origin);
      return route.abort();
    });
    await page.goto(origin + "/login");
    await page.getByLabel("Dashboard password").fill(password);
    await page.getByRole("button", {name: "Sign in"}).press("Enter");
    await page.waitForURL(origin + "/");
    for (decision of ["deny", "approve"]) {
      await page.goto(origin + "/dropbox");
      await page.locator("#dropboxKey").fill("browserFixture");
      await page.locator("#connectDropboxBrowser").press("Enter");
      await page.getByRole("link", {name: "Return with decision"}).press("Enter");
      const outcome = page.locator(decision === "approve" ? "#formStatus" : "#formError");
      await outcome.filter({hasText: decision === "approve" ? /Dropbox connected/i : /denied|cancel|declin/i}).waitFor();
      assert.equal(page.url(), callback);
      await scan(page, "Dropbox browser return / " + decision);
      await page.locator("#returnDropbox").press("Enter");
      await page.waitForURL(origin + "/dropbox");
      assert.match(await page.locator("#connectionState").innerText(),
        decision === "approve" ? /Grant saved for Dropbox account\s+synthetic-browser-account/i : /disconnected/i);
      const debug = await context.newCDPSession(page);
      try {
        const history = await debug.send("Page.getNavigationHistory");
        assert.ok(!history.entries.some(e => e.url.startsWith(callback + "?")),
          "Browser history retained callback parameters");
      } finally { await debug.detach(); }
    }
    assert.deepEqual(callbackCookies, [false, false], "Unexpected session cookie on the cross-site return");
    const exchanges = [];
    page.on("request", request => {
      if (new URL(request.url()).pathname === "/api/dropbox/connect") exchanges.push(request.method());
    });
    await page.goto(callback + "?code=synthetic-one&code=synthetic-two&state=synthetic-state");
    await page.getByRole("alert").filter({hasText:/Incomplete Dropbox return/}).waitFor();
    assert.equal(page.url(), callback);
    await scan(page, "Malformed Dropbox browser return");
    await page.getByRole("link", {name:"Return to Dropbox settings"}).press("Enter");
    await page.waitForURL(origin + "/dropbox");
    assert.deepEqual(exchanges, [], "A malformed return initiated an exchange");
    assert.deepEqual(unexpected, [], "Unexpected browser network destinations");
  } finally {
    if (context) await context.close();
    await new Promise(resolve => forward.close(resolve));
  }
};
