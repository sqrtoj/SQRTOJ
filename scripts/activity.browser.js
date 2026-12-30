import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

const fixture = `<!doctype html><html lang="en">
  <style>${resource("style.css")}${resource("pages/users.css")}</style>
  <section class="activity-section">
    <header><h2 id="submission-activity-header"></h2>
      <select id="activity-period" hidden>
        <option value="recent">Last 12 months</option><option>2024</option><option>2023</option><option>2022</option>
      </select>
    </header>
    <div class="activity-views" hidden>
      <button data-activity-view="list">Active days</button><button data-activity-view="grid">Calendar</button>
      <button id="activity-pick">Choose date</button>
    </div>
    <form id="activity-lookup" action="/submissions/solver/"><input type="date" name="date"></form>
    <div id="submission-activity" hidden>
      <div id="activity-days" hidden><ol class="activity-days"></ol>
        <template><li><a><time></time><strong></strong></a></li></template><button id="activity-more" hidden>More</button>
      </div>
      <div id="submission-activity-display" hidden>
        <div class="submission-activity-scroll">
          <div class="activity-months"></div>
          <table id="submission-activity-table">${"<tr><th>Day</th></tr>".repeat(7)}</table>
        </div>
        <div class="activity-inspector">
          <button data-step="-1">Back</button><a id="activity-day"></a><button data-step="1">Next</button>
        </div>
      </div>
    </div>
  </section>`;

for (const engine of [chromium, firefox]) {
  test(`sparse and dense activity, dates and navigation in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, timezoneId: "America/Los_Angeles" });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/profile") return route.fulfill({ contentType: "text/html", body: fixture });
      if (path.startsWith("/submissions/")) return route.fulfill({ contentType: "text/html", body: "History" });
      return route.abort();
    });
    const counts = { "2024-02-29": 6, "2024-02-28": 1, "2024-03-01": 99 };
    for (let i = 1; i <= 10; i++) counts[`2023-01-${String(i).padStart(2, "0")}`] = i;
    async function start() {
      await page.addScriptTag({ content: resource("user_profile.js") });
      await page.evaluate((data) => {
        window.ngettext = (one, many, count) => count === 1 ? one : many;
        initSubmissionActivity(data, { today: [2024, 2, 29] });
      }, counts);
    }
    await page.goto("http://activity.test/profile");
    await start();
    const rows = page.locator(".activity-days a");
    const calendar = page.locator('[data-activity-view="grid"]');
    const list = page.locator('[data-activity-view="list"]');
    const period = page.locator("#activity-period");
    const table = page.locator("#submission-activity-table");
    assert.equal(await rows.count(), 2);
    assert.equal(await table.locator("td").count(), 0);
    assert.equal(await page.locator("h2").textContent(), "7 submissions");
    assert.equal(await rows.first().locator("time").textContent(), "Feb 29, 2024");
    assert.equal(await rows.last().locator("strong").textContent(), "1 submission");
    await page.locator("#activity-pick").press("Enter");
    assert.equal(await page.locator("#activity-lookup").isVisible(), true);
    await calendar.press("Enter");
    const day = table.locator("[aria-current]");
    assert.equal(await day.getAttribute("data-date"), "2024-02-29");
    await day.press("ArrowUp");
    assert.equal(await day.getAttribute("data-date"), "2024-02-28");
    await list.press("Space");
    assert.equal(await rows.last().getAttribute("aria-current"), "date");
    await rows.last().press("Enter");
    await page.waitForURL("**/submissions/solver/?date=2024-02-28");
    await page.goBack();
    if (await page.locator("#submission-activity").isHidden()) await start();
    assert.equal(await rows.last().getAttribute("aria-current"), "date");
    await period.selectOption("2022");
    assert.equal(await page.locator("#submission-activity").isHidden(), true);
    assert.equal(await page.locator("#activity-lookup").isHidden(), true);
    await period.selectOption("2023");
    assert.equal(await rows.count(), 7);
    await page.locator("#activity-more").press("Enter");
    assert.equal(await rows.count(), 10);
    assert.equal(await page.locator("a:focus time").getAttribute("datetime"), "2023-01-03");
    await calendar.press("Enter");
    assert.equal(await table.locator("[data-day]").count(), 365);
    await day.press("Home");
    assert.equal(await day.getAttribute("data-date"), "2023-01-01");
    await day.press("End");
    assert.equal(await day.getAttribute("data-date"), "2023-12-31");
    assert.equal(await page.locator("#activity-day").getAttribute("href"), null);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
  });
}
