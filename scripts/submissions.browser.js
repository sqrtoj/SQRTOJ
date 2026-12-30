import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const script = readFileSync(new URL("../resources/submission-list.js", import.meta.url), "utf8");
const pagination = '<ul class="pagination"><li><a href="./" aria-current="page">1</a></li><li><a href="2">2</a></li></ul>';
const row = (id) => `<tr class="submission-row" id="${id}" data-handle="solver">
  <th class="sub-id"><a href="/submission/${id}?list=/contest/round/submissions/&amp;status=PA&amp;status=PENDING">#${id}</a></th><td class="sub-author">solver</td>
  <td><span class="sub-result" data-status="G" data-id="${id}">Grading</span></td></tr>`;
const snapshot = (...ids) => ({ scope: "initial", ids: ids.map(String), rows: ids.map(row).join(""), pagination: "" });
const fixture = `<!doctype html><html lang="en"><a class="rejudge-all" href="?rejudge=all">Review</a>
<main class="submission-browser">
  <form class="submission-filters"><input name="problem" value="prime">
    <div id="submission-facets">
      <details class="submission-options submission-day" data-selected>
        <summary>Date</summary>
        <label><input type="checkbox" name="since" value="start" checked>Since contest start</label>
        <input type="date" name="date">
      </details>
    </div>
  </form>
  <a data-remove-filter href="?problem=prime&since=start&status=PA">Remove pending</a>
  <details class="submission-stats"><summary>Statistics</summary>
    <strong id="total-submission-count">2</strong>
    <dl><div data-category="PENDING" data-count="2" style="--stats-pct: 100"><dt>Pending</dt><dd><span class="stats-bar" aria-hidden="true"><span class="stats-bar-fill"></span></span><span class="stats-count">2</span></dd></div></dl>
    <div class="stats-recovery" hidden><button>Retry</button></div>
  </details>
  <section class="submission-history">
    <div class="top-pagination-bar"><div class="submission-live" hidden>
      <button data-pause title="Pause" data-resume-label="Resume"><span>Pause</span><span hidden>Resume</span></button>
      <button data-refresh>Refresh</button>
    </div></div>
    <div><span data-feed-status role="status" data-paused="Paused" data-loading="Loading" data-updated="Updated"
      data-waiting="Waiting" data-disconnected="Disconnected" data-offline="Offline" data-failed="Failed" data-changed="Changed"></span>
      <a href="./" hidden>Reload</a></div>
    <table id="submissions-table" data-scope="initial" data-limit="3" data-interval="5">
      <thead><tr><th>ID</th><th>User</th><th>Status</th></tr></thead>
      <tbody>${row(12)}${row(11)}</tbody>
    </table>
    <div class="empty-state" hidden><a href="/problems/">Find problems</a></div>
  </section>
</main></html>`;

async function openFeed(t, engine, suffix = "", body = fixture) {
  const browser = await engine.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.route("**/*", (route) => route.fulfill({ contentType: "text/html", body }));
  await page.clock.install({ time: new Date("2026-01-01T12:00:00Z") });
  await page.goto("http://list.test/contest/round/submissions/?problem=prime&status=PA&status=PENDING&since=start" + suffix);
  await page.clock.pauseAt(new Date("2026-01-01T12:01:00Z"));
  await page.evaluate(() => {
    window.event_dispatcher = {
      on(channel, callback) { this[channel] = callback; },
      onconnectionchange(callback) { this.connection = callback; },
    };
    // Control the response order, including late arrivals after the client aborted.
    window.reads = [];
    window.fetch = (url, { signal }) => new Promise((resolve, reject) => {
      const query = url.searchParams;
      if (query.has("at") || query.has("paused") || query.has("relocated") || url.hash ||
          query.get("problem") !== "prime" || query.getAll("status").join() !== "PA,PENDING" ||
          query.getAll("since").join() !== "start") {
        throw new Error("A draft or missing filter changed the request");
      }
      window.reads.push({ key: query.get("updates"), resolve, reject, signal });
    });
  });
  await page.addScriptTag({ content: script });
  const send = (...ids) => page.evaluate((ids) => {
    for (const id of ids) window.event_dispatcher.submissions({ type: "update-submission", id });
  }, ids);
  const tick = (ms = 400) => page.clock.runFor(ms);
  const reads = () => page.evaluate(() => window.reads.map((r) => r.key));
  const reply = (data, index = -1) => page.evaluate(({ data, index }) => {
    const read = window.reads.at(index);
    read.resolve({ ok: true, status: 200, json: async () => data });
  }, { data, index });
  const ids = () => page.locator("tbody tr").evaluateAll((rows) => rows.map((r) => Number(r.id)));
  const state = () => page.locator("[data-feed-status]").textContent();
  const press = (selector) => page.locator(selector).press("Enter");
  const toggleStats = () => afterEvent(page, "toggle", () => press(".submission-stats > summary"));
  return { page, send, tick, reads, reply, ids, state, press, toggleStats };
}

// Network and disclosure events run as browser tasks, independently of the feed timer.
async function afterEvent(page, name, action) {
  await page.evaluate((name) => {
    window.completed = new Promise((resolve) => {
      window.addEventListener(name, () => resolve(), { capture: true, once: true });
    });
  }, name);
  await action();
  await page.evaluate(() => window.completed);
}

for (const engine of [chromium, firefox]) {
  test(`return to a paused list and refresh its report links in ${engine.name()}`, async (t) => {
    const body = fixture.replace('<div class="submission-live"', pagination + '<div class="submission-live"')
      .replace('<a href="/submission/12?', '<a id="submission-12" data-return-row="12" href="/submission/12?');
    const { page, send, tick, reads, reply, press, state } = await openFeed(t, engine,
      "&at=12&paused=1&relocated=1#submission-12", body);
    async function checkLinks(paused) {
      const pages = await page.locator(".pagination a").evaluateAll((items) => items.map((link) => link.href));
      assert(pages.length > 0);
      for (const link of pages) {
        const params = new URL(link).searchParams;
        assert.equal(params.get("paused"), paused ? "1" : null);
        assert.equal(params.has("at"), false);
      }
      assert.equal(await page.locator("#submission-12[data-return-row]").textContent(), "#12");
      const links = await page.locator(".sub-id a").evaluateAll((items) => items.map((link) => link.href));
      assert(links.length > 0);
      for (const link of links) {
        const params = new URL(link).searchParams;
        assert.equal(params.get("list"), "/contest/round/submissions/");
        assert.deepEqual(params.getAll("status"), ["PA", "PENDING"]);
        assert.equal(params.get("paused"), paused ? "1" : null);
        assert.equal(params.has("at"), false);
      }
    }
    assert.equal(await state(), "Paused");
    await checkLinks(true);
    await send(15);
    await tick();
    assert.deepEqual(await reads(), []);
    await press("[data-refresh]");
    assert.deepEqual(await reads(), ["page"]);
    await reply({ ...snapshot(15, 14, 12), pagination });
    await tick();
    assert.equal(await state(), "Paused");
    assert.equal(await page.locator(".sub-id a").first().textContent(), "#15");
    await checkLinks(true);
    await press("[data-pause]");
    assert.equal(new URL(page.url()).searchParams.has("paused"), false);
    await checkLinks(false);
    await reply({ ...snapshot(15, 14, 12), pagination });
    await press("[data-pause]");
    assert.equal(new URL(page.url()).searchParams.get("paused"), "1");
    await checkLinks(true);
  });

  test(`clear a stale notice when an attempt returns to the filter in ${engine.name()}`, async (t) => {
    const notice = '<p data-return-row="13" tabindex="-1" id="submission-13">Not on this page</p>';
    const { page, send, tick, reply } = await openFeed(t, engine, "&at=13#submission-13",
      fixture.replace("<table", notice + "<table"));
    await page.focus("#submission-13");
    await send(13);
    await tick();
    await reply(snapshot(13));
    await tick();
    assert.equal(await page.locator("p[data-return-row]").count(), 0);
    assert.equal(await page.locator(":focus").textContent(), "#13");
    assert.equal(await page.locator(":focus").getAttribute("id"), "submission-13");
  });

  test(`contest date edits keep the live scope until applied in ${engine.name()}`, async (t) => {
    const { page, press, send, tick, reads } = await openFeed(t, engine);
    const selected = () => page.locator(".submission-day").evaluate((panel) => panel.hasAttribute("data-selected"));
    await press(".submission-day summary");
    await page.keyboard.press("Tab");
    assert.equal(await page.locator(":focus").getAttribute("name"), "since");
    await page.keyboard.press("Space");
    assert.equal(await selected(), false);
    await page.fill("[name=date]", "2025-10-10");
    assert.equal(await selected(), true);
    await page.keyboard.press("Escape");
    assert(await page.locator(".submission-day summary:focus").count());
    await send(12);
    await tick();
    assert.deepEqual(await reads(), ["12"]);
    const remove = page.locator("[data-remove-filter]");
    await remove.dispatchEvent("contextmenu");
    const query = new URL(await remove.getAttribute("href")).searchParams;
    assert.equal(query.get("date"), "2025-10-10");
    assert.equal(query.has("since"), false);
    assert.deepEqual(query.getAll("status"), ["PA"]);
  });

  test(`keep selections and focus during live bursts in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, press } = await openFeed(t, engine);
    await page.fill("[name=problem]", "draft");
    await send(12, 12, 11);
    await tick();
    assert.deepEqual(await reads(), ["12,11"]);
    await page.evaluate(() => {
      document.activeElement.blur();
      getSelection().removeAllRanges();
      const range = document.createRange();
      range.selectNodeContents(document.querySelector("tbody"));
      getSelection().addRange(range);
    });
    assert.match(await page.evaluate(() => getSelection().toString()), /solver/);
    await send(13, 14);
    await reply(snapshot());
    await tick();
    assert.match(await page.evaluate(() => getSelection().toString()), /solver/);
    assert.deepEqual(await ids(), [12, 11]);
    await afterEvent(page, "selectionchange", () => page.evaluate(() => getSelection().removeAllRanges()));
    await tick();
    assert.deepEqual(await reads(), ["12,11", "page"]);
    await reply({ ...snapshot(14, 13, 12), pagination });
    assert.equal(await page.locator(".pagination").count(), 2);
    assert.equal(await page.inputValue("[name=problem]"), "draft");

    await page.focus("tbody tr:last-child a");
    await send(12, 14, 7);
    await tick();
    assert.deepEqual((await reads()).at(-1), "14,7");
    await reply(snapshot(7));
    assert.deepEqual(await ids(), [13, 12]);
    await tick();
    assert.equal(await page.locator(":focus").innerText(), "#12");
    assert.equal((await reads()).length, 3);
    await page.focus(".top-pagination-bar .pagination a");
    await tick();
    assert.equal((await reads()).length, 3);
    await page.focus("[name=problem]");
    await tick();
    assert.equal((await reads()).at(-1), "page");
    await reply(snapshot(13, 11, 10));
    assert.equal(await page.locator(".pagination").count(), 0);
    await send(9);
    await tick();
    await reply(snapshot(9));
    await tick();
    assert.deepEqual((await reads()).slice(-2), ["9", "page"]);
    await reply({ ...snapshot(13, 11, 10), pagination });
    await press("[data-refresh]");
    await reply(snapshot());
    assert(await page.locator(".empty-state").isVisible());
    assert(await page.locator(".rejudge-all").isHidden());
    await send(100001);
    await tick();
    await reply(snapshot(100001));
    assert.deepEqual(await ids(), [100001]);
    assert(await page.locator(".rejudge-all").isVisible());
  });

  test(`pause, reconnect and reconcile an interrupted page in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, state, press } = await openFeed(t, engine);
    const connection = (connected) => page.evaluate((value) => window.event_dispatcher.connection(value), connected);
    await send(13);
    await tick();
    await press("[data-pause]");
    assert.equal(await state(), "Paused");
    assert(await page.evaluate(() => window.reads[0].signal.aborted));
    await connection(false);
    await connection(true);
    await send(14);
    await tick();
    assert.deepEqual(await reads(), ["13"]);
    await press("[data-pause]");
    await press("[data-refresh]");
    assert.deepEqual(await reads(), ["13", "page"]);
    await send(16, 16);
    await reply(snapshot(15));
    await reply({ scope: "stale" }, 0);
    await tick();
    assert.deepEqual(await ids(), [15]);
    assert.equal((await reads()).at(-1), "16");
    await reply(snapshot(16));
    assert.deepEqual(await ids(), [16, 15]);
    await afterEvent(page, "offline", () => page.context().setOffline(true));
    assert.equal(await state(), "Offline");
    await press("[data-refresh]");
    await connection(false);
    await afterEvent(page, "online", () => page.context().setOffline(false));
    assert.equal(await state(), "Disconnected");
    await connection(true);
    await tick();
    assert.deepEqual(await reads(), ["13", "page", "16", "page"]);
    await reply(snapshot(20));
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true })));
    await send(22);
    await tick();
    assert.equal((await reads()).length, 4);
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    await tick();
    assert.equal((await reads()).at(4), "page");
    await reply(snapshot(22));
    assert.deepEqual(await ids(), [22]);
    await send(...Array.from({ length: 55 }, (_, i) => i + 1));
    await tick();
    assert.deepEqual((await reads()).slice(5), ["page"]);
    await reply(snapshot(55, 54, 53));
    assert.deepEqual(await ids(), [55, 54, 53]);
  });

  test(`complete a manual refresh once while paused in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, state, press, toggleStats } = await openFeed(t, engine);
    await press("[data-pause]");
    await press("[data-refresh]");
    await page.evaluate(() => {
      const range = document.createRange();
      range.selectNodeContents(document.querySelector("tbody"));
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    });
    await reply(snapshot(14, 13));
    await send(15);
    await tick(1500);
    assert.deepEqual(await ids(), [12, 11]);
    assert.deepEqual(await reads(), ["page"]);
    assert.equal(await state(), "Waiting");
    assert.match(await page.evaluate(() => getSelection().toString()), /solver/);
    await afterEvent(page, "selectionchange", () => page.evaluate(() => getSelection().removeAllRanges()));
    await tick();
    assert.deepEqual(await reads(), ["page", "page"]);
    await reply(snapshot(15));
    assert.deepEqual(await ids(), [15]);
    assert.equal(await state(), "Paused");
    await send(16);
    await tick(6000);
    assert.deepEqual(await reads(), ["page", "page"]);
    await toggleStats();
    assert.equal((await reads()).at(-1), "stats");
    await reply({ scope: "initial", results: { total: 1, categories: [{ code: "PENDING", count: 1 }] } });
    assert.equal(await page.locator("#total-submission-count").innerText(), "1");
    await send(17);
    await tick(6000);
    assert.deepEqual(await reads(), ["page", "page", "stats"]);
    assert.deepEqual(await ids(), [15]);
  });

  test(`keep a requested snapshot across a socket outage in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, state, press } = await openFeed(t, engine);
    const connection = (connected) => page.evaluate((value) => window.event_dispatcher.connection(value), connected);
    await press("[data-pause]");
    await press("[data-refresh]");
    await connection(false);
    assert.equal(await page.evaluate(() => window.reads[0].signal.aborted), false);
    await reply(snapshot(14));
    assert.deepEqual(await ids(), [14]);
    assert.equal(await state(), "Paused");
    await connection(true);
    await send(15);
    await tick(2500);
    assert.deepEqual(await reads(), ["page"]);
    await press("[data-pause]");
    await reply(snapshot(15, 14));
    await connection(false);
    await press("[data-refresh]");
    await connection(true);
    await reply(snapshot(16, 15));
    await tick();
    assert.equal((await reads()).length, 4);
    await reply(snapshot(17, 16, 15));
    assert.deepEqual(await ids(), [17, 16, 15]);
  });

  test(`reject incomplete rows, retry safely and clear lost access in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, state, press } = await openFeed(t, engine);
    for (const invalid of [
      {}, { ...snapshot(14), rows: row(14).replace("</tr>", "") },
      snapshot(12, 14), { ...snapshot(15), pagination: "<ul>" },
    ]) {
      await press("[data-refresh]");
      await reply(invalid);
      assert.equal(await state(), "Failed");
      assert.deepEqual(await ids(), [12, 11]);
    }
    await press("[data-refresh]");
    await page.evaluate(() => {
      const read = window.reads.at(-1);
      read.signal.addEventListener("abort", () => read.reject(read.signal.reason));
    });
    await tick(12010);
    assert.equal(await state(), "Failed");
    await press("[data-refresh]");
    await reply(snapshot(14));
    assert.equal(await state(), "Updated");
    await send(15);
    await tick();
    await page.focus("tbody a");
    await reply({ ...snapshot(15), scope: "changed" });
    assert.equal(await state(), "Changed");
    assert.deepEqual(await ids(), []);
    assert.equal(await page.locator(":focus").innerText(), "Reload");
    assert(await page.locator(".submission-stats").isHidden());
    const count = (await reads()).length;
    await send(16);
    await tick();
    assert.equal((await reads()).length, count);
  });

  test(`refresh statistics only when open and recover separately in ${engine.name()}`, async (t) => {
    const { page, send, tick, reads, reply, ids, state, press, toggleStats } = await openFeed(t, engine);
    const stats = (total, count = total) => ({
      scope: "initial", results: { total, categories: [{ code: "PENDING", count }] },
    });
    await send(12);
    await tick();
    await reply(snapshot());
    await tick(6000);
    assert.deepEqual(await reads(), ["12"]);
    await toggleStats();
    assert.equal((await reads()).at(-1), "stats");
    await reply(stats(3, 1));
    assert(await page.locator(".stats-recovery").isVisible());
    assert.equal(await state(), "");
    assert.equal(await page.locator("#total-submission-count").innerText(), "2");
    await press(".stats-recovery button");
    await reply(stats(2));
    assert.equal(await page.locator("#total-submission-count").innerText(), "2");
    assert.equal(await page.locator("[data-category=PENDING]").getAttribute("data-count"), "2");
    assert.equal(await page.locator("[data-category=PENDING]").evaluate((row) => row.style.getPropertyValue("--stats-pct")), "100");
    assert.equal(await page.locator(":focus").innerText(), "Statistics");
    await send(11);
    await tick();
    await reply(snapshot(11));
    await tick(5000);
    await toggleStats();
    assert(await page.evaluate(() => window.reads.at(-1).signal.aborted));
    await reply({ scope: "stale" });
    await toggleStats();
    assert.deepEqual(await reads(), ["12", "stats", "stats", "11", "stats", "stats"]);
    await reply(stats(1));
    assert.deepEqual(await ids(), [11]);
  });
}
