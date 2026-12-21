import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

function batch(number, cases) {
  return `<h3 class="batch-heading">Batch ${number}</h3>
    <div class="testcase-table-scroll h-scrollable-table"><table class="submissions-status-table"><tbody>
    ${cases.map(([id, outcome]) => `
      <tr class="case-row" id="case-${id}" tabindex="-1" ${outcome === "WA" ? "data-failed" : ""}>
        <th><button id="expand-${id}" aria-expanded="false" aria-controls="feedback-${id}">#${id}</button></th>
        <td>${outcome}</td></tr>
      <tr hidden class="case-feedback" id="feedback-${id}"><td>Feedback</td></tr>`).join("")}
    </tbody></table></div>`;
}

for (const engine of [chromium, firefox]) {
  test(`visible failures, feedback and keyboard focus survive live updates in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const summary = `<section class="result-summary" data-graded="1" data-id="7" data-can-rejudge="1">
        <h2 id="verdict-title" tabindex="-1">WA</h2><a id="first-failure" href="#case-3">First failure</a></section>`;
    const report = `<div id="case-report">
        <button id="failed-only" aria-pressed="false" hidden>Failed only (1)</button>
        ${batch(1, [[1,"AC"]])}${batch(2, [[2,"SC"], [3,"WA"]])}</div>`;
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/attempt.css")}</style>
      <div class="judging-status" data-id="7" data-channel="7" data-error="Paused">
        <div class="judging-notice"><span role="status"></span><button hidden>Refresh</button></div>
        <div id="test-cases">${summary}<div class="submission-actions">
          <a href="#verdict-title" id="source">Source</a><form data-rejudge><button>Rejudge</button></form>
        </div>${report}</div>
      </div>`);
    await page.addScriptTag({ content: resource("libs/jquery-3.4.1.min.js") });
    await page.evaluate(() => {
      window.event_dispatcher = { on(channel, fn) { window.update = fn; }, onwsclose() {} };
      $.ajax = () => $.Deferred().resolve(window.next);
    });
    await page.addScriptTag({ content: resource("submission-status.js") });
    const refresh = async (html) => {
      await page.evaluate((html) => { window.next = html; window.update(); }, html);
    };
    const toggle = page.locator("#failed-only");
    const failed = page.locator("#expand-3");
    const feedback = page.locator("#feedback-1");
    await page.locator("#expand-1").press("Enter");
    assert(await feedback.isVisible());
    await toggle.press("Space");
    assert.equal(await page.locator(".case-row:visible").count(), 1);
    assert.equal(await page.locator(".batch-heading:visible").innerText(), "Batch 2");
    assert(await feedback.isHidden());
    await failed.press("Enter");
    await refresh(summary + report.replace("Batch 2", "Updated"));
    await page.getByText("Updated").waitFor();
    assert(await failed.evaluate((el) => document.activeElement === el));
    assert(await page.locator("#feedback-3").isVisible());
    assert(await feedback.isHidden());
    assert.equal(await toggle.getAttribute("aria-pressed"), "true");
    await page.evaluate(() => { location.hash = "#case-1"; });
    await feedback.waitFor();
    assert(await page.locator("#case-1").evaluate((el) => document.activeElement === el));
    assert.equal(await toggle.getAttribute("aria-pressed"), "false");
    await page.locator("#source").focus();
    await refresh(summary.replace('data-id="7"', 'data-id="8"') + report);
    await page.getByText("Paused").waitFor();
    assert.equal(await page.locator(".case-row:visible").count(), 3);
    await refresh(summary.replace('data-can-rejudge="1"', 'data-can-rejudge="0"') + '<div id="case-report"></div>');
    await page.locator(".case-row").first().waitFor({ state: "detached" });
    assert(await page.locator("#source").evaluate((el) => document.activeElement === el));
    assert(await page.locator("[data-rejudge]").isHidden());
    assert(await toggle.isHidden());
    assert.deepEqual(errors, []);
  });
}
