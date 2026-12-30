import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");
const script = resource("problem-bookmarks.js");
const bookmark = (code, saved = false) => `<button class="btn-ghost bookmark" form="bookmark-form" name="${saved ? "remove" : "save"}"
  id="bookmark-${code}" value="${code}" aria-pressed="${saved}" aria-label="Save problem · ${code}">
  <i class="ui-icon fa fa-bookmark-o" aria-hidden="true"></i></button>`;
const form = `<form id="bookmark-form" action="/problems/bookmark/?order=code" method="post" data-save="Save problem"
  data-remove="Remove" data-undo="Undo" data-saved="Saved" data-removed="Removed" data-error="Try again"
  data-missing="Unavailable" data-expired="Reload" data-offline="Offline">
  <input type="hidden" name="csrfmiddlewaretoken" value="csrf-value">
  <input type="hidden" name="owner" value="10"><span role="status" class="visually-hidden" aria-atomic="true"></span>
  <template><i class="ui-icon fa fa-undo" aria-hidden="true"></i></template>
</form>`;
const fixture = `<!doctype html><html lang="en">${form}
<table><tr><td class="problem-name">Ranges</td><td>${bookmark("ranges")}</td></tr></table>
<div class="problem-title">${bookmark("routes")}</div></html>`;

for (const engine of [chromium, firefox]) {
  test(`bookmark confirmation, undo, retries and keyboard focus in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    const requests = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const origin = "http://practice.test";
    let resolveFirst;
    const gate = new Promise((resolve) => { resolveFirst = resolve; });
    let response = { json: { saved: true, code: "ranges" } };
    await page.route("**/*", async (route) => {
      const request = route.request();
      if (request.url() === origin + "/") return route.fulfill({ contentType: "text/html", body: fixture });
      if (request.url() !== origin + "/problems/bookmark/?order=code") return route.abort();
      requests.push(request);
      if (requests.length === 1) await gate;
      return response ? route.fulfill(response) : route.abort();
    });
    await page.goto(origin);
    await page.addScriptTag({ content: script });
    const button = page.locator("#bookmark-ranges");
    const changed = async (value) => {
      await page.locator(`#bookmark-ranges[aria-pressed="${value}"]:not([aria-busy])`).waitFor();
      assert.equal(await button.getAttribute("name"), value ? "remove" : "save");
      assert.equal(await button.getAttribute("aria-disabled"), null);
      assert(await button.evaluate((node) => node === document.activeElement));
    };
    const status = page.getByRole("status");
    await page.keyboard.press("Tab");
    const sent = page.waitForRequest((request) => request.method() === "POST");
    await page.keyboard.press("Enter");
    const request = await sent;
    assert.equal(request.headers()["x-requested-with"], "XMLHttpRequest");
    assert.match(request.postData(), /name="csrfmiddlewaretoken"\s+csrf-value/);
    assert.match(request.postData(), /name="owner"\s+10/);
    assert.match(request.postData(), /name="save"\s+ranges/);
    assert.equal(await button.getAttribute("aria-busy"), "true");
    assert.equal(await button.getAttribute("aria-disabled"), "true");
    await page.keyboard.press("Space");
    resolveFirst();
    await changed(true);
    assert.equal(requests.length, 1);
    assert.equal(await status.textContent(), "ranges · Saved");

    response = { json: { saved: false, code: "ranges" } };
    await page.keyboard.press("Space");
    await changed(false);
    assert.equal(await button.getAttribute("title"), "Undo");
    assert.equal(await button.locator(".bookmark-undo").count(), 1);
    assert.match(requests[1].postData(), /name="remove"\s+ranges/);
    response = { json: { saved: true, code: "ranges" } };
    await page.keyboard.press("Enter");
    await changed(true);
    assert.equal(await button.locator(".bookmark-undo").count(), 0);

    await page.context().setOffline(true);
    await page.keyboard.press("Enter");
    await page.locator(".problem-name [role=alert]").waitFor();
    assert.equal(await page.getByRole("alert").textContent(), "Offline");
    assert.equal(requests.length, 3);
    await page.context().setOffline(false);
    for (const [failure, message] of [
      [{ status: 401 }, "Reload"], [{ status: 403 }, "Reload"], [{ status: 404 }, "Unavailable"],
      [{ status: 500 }, "Try again"], [{ body: "<html>Sign in</html>" }, "Try again"],
      [{ json: { code: "other", saved: false } }, "Try again"], [{ json: { code: "ranges", saved: true } }, "Try again"],
      [null, "Try again"],
    ]) {
      response = failure;
      await page.keyboard.press("Enter");
      await page.locator(".problem-name [role=alert]").waitFor();
      assert.equal(await page.getByRole("alert").textContent(), message);
      assert.equal(await button.getAttribute("aria-describedby"), "bookmark-ranges-error");
      await changed(true);
    }
    response = { json: { saved: false, code: "ranges" } };
    await page.keyboard.press("Enter");
    await changed(false);
    assert.equal(await button.getAttribute("aria-describedby"), null);
    assert.equal(await page.getByRole("alert").count(), 0);

    response = { status: 403 };
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await page.locator(".problem-title [role=alert]").waitFor();
    assert.equal(await page.getByRole("alert").textContent(), "Reload");
    assert.equal(await page.locator("#bookmark-routes").getAttribute("aria-pressed"), "false");
    assert.deepEqual(errors, []);
  });

  test(`saved problems keep the count and position honest through undo in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const row = (code) => `<tr><td class="solved">WA</td><td class="problem-name"><a href="/problem/${code}">Ranges
      <span class="saved-meta"><span class="problem-meta"><code>${code.padEnd(32, "x")}</code></span>
      <span class="problem-removed" hidden>Removed</span></span></a></td>
      <td class="save-column">${bookmark(code, true)}</td></tr>`;
    const list = `<style>${resource("style.css")}${resource("pages/problem.css")}html { font-size: 200% }</style>
      <main id="content-body"><form id="filter-form"></form><span id="problem-count">2</span>
      <table class="table" id="problem-table" data-saved data-practice>${row("ranges")}${row("routes")}</table></main>`;
    const statement = `<nav class="problem-navigation" data-saved><span class="problem-position">2 / 2</span>
      <span class="problem-removed" hidden>Removed</span></nav><div class="problem-title">${bookmark("routes", true)}</div>`;
    await page.route("http://practice.test/**", (route) => {
      const request = route.request();
      if (request.resourceType() === "font") return route.abort();
      if (request.method() === "GET") {
        const content = request.url().endsWith("/saved") ? list : statement;
        return route.fulfill({ contentType: "text/html; charset=utf-8", body: `<!doctype html>${form}${content}<script>${script}</script>` });
      }
      const [, action, code] = request.postData().match(/name="(remove|save)"\s+(\w+)/);
      return route.fulfill({ json: { code, saved: action === "save" } });
    });
    const toggle = async (code, saved) => {
      const button = page.locator(`#bookmark-${code}`);
      await button.press("Enter");
      await page.locator(`#bookmark-${code}[aria-pressed="${saved}"]:not([aria-busy])`).waitFor();
      assert(await button.evaluate((node) => document.activeElement === node));
    };
    await page.goto("http://practice.test/saved");
    const nextRow = page.locator("#bookmark-routes");
    const y = (await nextRow.boundingBox()).y;
    for (const [code, saved, count] of [["routes", false, 1], ["ranges", false, 0], ["routes", true, 1], ["ranges", true, 2]]) {
      await toggle(code, saved);
      assert.equal(await page.locator("#problem-count").innerText(), String(count));
      assert.equal(await page.locator(".problem-removed:visible").count(), 2 - count);
      assert.equal((await nextRow.boundingBox()).y, y);
    }
    await page.goto("http://practice.test/problem/routes?list=2&saved=1");
    for (const saved of [false, true, false]) {
      await toggle("routes", saved);
      assert.equal(await page.locator(".problem-position").isVisible(), saved);
      assert.equal(await page.locator(".problem-removed").isVisible(), !saved);
    }
    await page.locator("nav").evaluate((nav) => {
      nav.innerHTML = '<span class="problem-list-change">No longer in the list</span>';
    });
    await toggle("routes", true);
    assert.equal(await page.locator("nav").innerText(), "Saved");
    assert.deepEqual(errors, []);
  });
}
