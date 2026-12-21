import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

function batch(number, cases) {
  return `<h3 class="batch-heading">Batch ${number}</h3>
    <div class="testcase-table-scroll h-scrollable-table"><table class="submissions-status-table"><tbody>
    ${cases.map(([id, testNumber, outcome]) => `
      <tr class="case-row" id="case-${id}" tabindex="-1" data-number="${testNumber}"
          ${["WA", "TLE"].includes(outcome) ? "data-failed" : ""}>
        <th scope="row">#${testNumber}</th><td>${outcome}</td></tr>
      <tr class="case-feedback" id="feedback-${id}"><td colspan="2">
        <button hidden id="copy-note-${id}" data-copy-target="#note-${id}"><span class="copy-label">Copy</span></button>
        <pre id="note-${id}"><code>Feedback ${testNumber}\nnext line</code></pre>
      </td></tr>`).join("")}
    </tbody></table></div>`;
}

const summary = `<section class="result-summary" data-graded="1" data-id="7" data-viewer="2" data-can-rejudge="1">
    <h2 id="verdict-title" tabindex="-1">WA</h2><a id="first-failure" href="#case-3">First failure #8</a></section>`;
const report = `<div id="case-report" data-access="cases">
  <div class="case-tools">
    <span class="case-count" data-filtered="Showing 2 of 5">5 cases</span>
    <form id="case-jump" hidden><label>Case #<input id="case-number"></label>
      <button id="go-to-case">Go</button></form>
    <div class="case-failures" hidden>
      <button id="failed-only" aria-pressed="false">Failed only</button>
      <button id="previous-failure">Previous</button>
      <span id="failure-position">2 failed</span>
      <button id="next-failure">Next</button>
    </div>
    <span id="case-error" role="alert" data-missing="Unknown case"></span>
  </div>
  <template id="case-disclosure"><button type="button" aria-expanded="false"></button></template>
  ${batch(1, [[1, 1, "AC"]])}${batch(2, [[2, 6, "SC"], [3, 8, "WA"]])}
  ${batch(3, [[4, 15, "TLE"], [5, 90, "AB"]])}</div>`;
const graded = summary + report;
const limited = summary.replace('data-can-rejudge="1"', 'data-can-rejudge="0"')
  .replace(/<a .*<\/a>/, "") + '<div id="case-report" data-access="summary"></div>';
const pending = `<section class="result-summary" data-graded="0" data-id="7" data-viewer="2" data-can-abort="1">
  <h2 id="verdict-title" tabindex="-1">Grading</h2></section><div id="case-report" data-access="cases"></div>`;

async function openReport(t, engine, { initial = graded, hash = "" } = {}) {
  const browser = await engine.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  page.setDefaultTimeout(5000);
  const actions = `<div class="submission-actions">
    <a href="#verdict-title" id="source">Source</a>
    <a href="/edit" data-resubmit>Resubmit</a>
    <form data-rejudge ${initial === pending ? "hidden" : ""}><button>Rejudge</button></form>
  </div>`;
  const body = `<!doctype html><style>${resource("style.css").trimStart()}${resource("pages/attempt.css").trimStart()}</style>
    <div class="judging-status" data-id="7" data-channel="7" data-url="/cases" data-error="Paused"
         data-live="Waiting" data-changed="No access" data-waiting="Selecting" data-loading="Refreshing">
      <div class="judging-notice"><span role="status"></span><form method="get"><button hidden>Refresh</button></form>
        <a hidden href="/submission/7">Reload</a></div>
      <div id="test-cases">${initial.replace("</section>", "</section>" + actions)}</div>
      <form id="abort-button" ${initial === pending ? "" : "hidden"}><button>Abort</button></form>
    </div>
    <script data-copy="Copy" data-done="Copied" data-failed="Failed">${resource("copy-code.js")}</script>`;
  await page.route("**/*", (route) => route.request().isNavigationRequest()
    ? route.fulfill({ contentType: "text/html", body }) : route.abort());
  await page.clock.install({ time: new Date("2026-01-01T12:00:00Z") });
  await page.goto("http://report.test/submission/7" + hash);
  await page.clock.pauseAt(new Date("2026-01-01T12:01:00Z"));
  await page.addScriptTag({ content: resource("libs/jquery-3.4.1.min.js") });
  await page.evaluate(() => {
    window.event_dispatcher = {
      on(channel, fn) { window.update = fn; },
      onconnectionchange(fn) { window.connection = fn; },
    };
    window.reads = [];
    $.ajax = (options) => {
      if (options.url !== "/cases" || options.data.id !== "7" || options.cache !== false) {
        throw new Error("Unexpected report request");
      }
      const request = $.Deferred();
      request.abort = () => { request.aborted = true; };
      window.reads.push(request);
      return request;
    };
    window.copies = [];
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async (text) => { window.copies.push(text); } },
    });
    window.aborts = 0;
    document.querySelector("#abort-button").onsubmit = (event) => { event.preventDefault(); ++window.aborts; };
  });
  await page.addScriptTag({ content: resource("submission-cases.js") });
  await page.addScriptTag({ content: resource("submission-status.js") });
  const tick = (ms = 400) => page.clock.runFor(ms);
  const send = async () => {
    await page.evaluate(() => window.update());
    await tick();
  };
  const reply = (data, index = -1) => page.evaluate(({ data, index }) => {
    const request = window.reads.at(index);
    if (typeof data === "number") request.reject({ status: data });
    else request.resolve(data);
  }, { data, index });
  const reads = () => page.evaluate(() => window.reads.length);
  const state = () => page.locator(".judging-notice span").textContent();
  const press = (selector, key = "Enter") => page.locator(selector).press(key);
  const focused = (selector) => page.locator(selector + ":focus").waitFor();
  const select = (selector) => page.evaluate((selector) => {
    getSelection().selectAllChildren(document.querySelector(selector));
  }, selector);
  return { page, tick, send, reply, reads, state, press, focused, select };
}

for (const engine of [chromium, firefox]) {
  test(`preserve compiler output, focus and copy on a live result in ${engine.name()}`, async (t) => {
    const output = "main.cpp:2:3: error: expected ;\n  2 | " + "a".repeat(180) + "\n    |   ^";
    const result = `${summary.replace('data-graded="1"', 'data-graded="1" data-can-resubmit="1"').replace("</section>", `
      <button id="copy-compiler-output" data-copy-target="#compiler-output" hidden>Copy</button>
      <ol class="compiler-issues"><li><a id="issue-1-source" href="/src/7#line-2:3">Ln 2, Col 3</a></li></ol>
      <a class="issue-edit" href="/edit#line-2:3">Edit</a>
      <details id="compiler-log"><summary id="compiler-log-toggle">Full compiler output</summary>
        <pre tabindex="0" id="compiler-output" data-scrollable><code>${output}</code></pre>
      </details></section>`)}<div id="case-report" data-access="cases"></div>`;
    const { page, send, reply, focused, press, select, tick, state } = await openReport(t, engine, { initial: pending });
    await page.addScriptTag({ content: resource("scroll-regions.js") });
    await send();
    await reply(result);
    await press("#copy-compiler-output");
    assert.deepEqual(await page.evaluate(() => window.copies), [output]);
    await press("#compiler-log-toggle");
    await send();
    await reply(result);
    await focused("#compiler-log-toggle");
    assert(await page.isVisible("#compiler-output"));
    await page.focus("#compiler-output");
    await page.locator("#compiler-output").evaluate((element) => { element.scrollLeft = 150; });
    await send();
    await reply(result);
    await focused("#compiler-output");
    assert.equal(await page.locator("#compiler-output").evaluate((element) => element.scrollLeft), 150);
    await select("#compiler-output");
    await send();
    await reply(result.replace("expected", "missing"));
    assert.equal(await state(), "Selecting");
    assert.equal(await page.evaluate(() => getSelection().toString()), output);
    await page.evaluate(() => {
      getSelection().removeAllRanges();
      document.dispatchEvent(new Event("selectionchange"));
    });
    await tick();
    await reply(result.replace("expected", "missing"));
    await focused("#verdict-title");
    assert(await page.isHidden("#compiler-output"));
    await page.focus("#issue-1-source");
    await send();
    await reply(result.replace("#line-2:3", "#line-3:1"));
    await focused("#verdict-title");
    await press("#compiler-log-toggle");
    await page.focus("[data-resubmit]");
    await select("#compiler-output");
    await send();
    await reply(result.replace('data-can-resubmit="1"', 'data-can-resubmit="0"')
      .replace(/<a class="issue-edit".*?<\/a>/, ""));
    assert.notEqual(await state(), "Selecting");
    await focused("#verdict-title");
    assert(await page.isHidden("[data-resubmit]"));
    assert.equal(await page.locator(".issue-edit").count(), 0);
    assert(await page.isVisible("#compiler-output"));
    await send();
    await reply(403);
    assert.equal(await page.locator("#compiler-output, .compiler-issues").count(), 0);
  });

  test(`keep a deep link and reverse tab stops clear of pinned controls in ${engine.name()}`, async (t) => {
    const rows = Array.from({ length: 50 }, (_, i) => [i + 11, i + 100, "AC"]);
    const initial = graded.replace("</template>", "</template>" + batch(0, rows));
    const { page, tick, focused, press } = await openReport(t, engine, { initial, hash: "#case-49" });
    async function check(selector) {
      await tick(50);
      await focused(selector);
      const visible = await page.locator(selector).evaluate((element) => {
        const rect = element.getBoundingClientRect();
        const tools = document.querySelector(".case-tools").getBoundingClientRect();
        return rect.top >= tools.bottom && rect.bottom <= innerHeight;
      });
      assert(visible, selector);
    }
    await check("#case-49");
    await page.keyboard.press("Tab");
    await check("#expand-49");
    for (let i = 48; i > 40; --i) {
      await page.keyboard.press("Shift+Tab");
      await check("#expand-" + i);
    }
    await page.keyboard.press("Escape");
    await focused("#case-number");
    await page.fill("#case-number", "115");
    await press("#case-number");
    await check("#case-26");
  });

  test(`jump to printed numbers and navigate failures by keyboard in ${engine.name()}`, async (t) => {
    const { page, press, focused } = await openReport(t, engine, { hash: "#case-3" });
    await focused("#case-3");
    assert.equal(await page.innerText("#failure-position"), "1 / 2");
    await page.keyboard.press("Tab");
    await focused("#expand-3");
    await page.keyboard.press("Space");
    assert(await page.isVisible("#feedback-3"));
    await page.keyboard.press("Escape");
    await focused("#case-number");
    await press("#failed-only", "Space");
    assert.equal(await page.innerText(".case-count"), "Showing 2 of 5");
    assert.deepEqual(await page.locator(".batch-heading:visible").allTextContents(), ["Batch 2", "Batch 3"]);
    await press("#next-failure");
    await focused("#case-4");
    assert.equal(await page.innerText("#failure-position"), "2 / 2");
    await page.keyboard.press("Escape");
    await focused("#next-failure");
    await page.keyboard.press("Enter");
    await focused("#case-3");
    await press("#previous-failure");
    await focused("#case-4");
    await press("#first-failure");
    await focused("#case-3");
    await press("#first-failure");
    await focused("#case-3");
    await page.keyboard.press("Escape");
    await focused("#first-failure");
    const input = page.locator("#case-number");
    for (const value of ["", "-1", "3", "1.0", "#invalid"]) {
      await input.fill(value);
      await input.press("Enter");
      assert.equal(await input.getAttribute("aria-invalid"), "true");
      assert.equal(await page.innerText("#case-error"), "Unknown case");
      await focused("#case-number");
    }
    await input.press("Escape");
    assert.equal(await input.inputValue(), "");
    assert.equal(await page.textContent("#case-error"), "");
    await input.fill(" #006 ");
    await input.press("Enter");
    await focused("#case-2");
    assert.equal(await page.innerText(".case-count"), "5 cases");
    assert.equal(await page.innerText("#failure-position"), "2 failed");
    assert.equal(await page.getAttribute("#failed-only", "aria-pressed"), "false");
    assert(await page.isVisible("#feedback-3"));
    assert(page.url().endsWith("#case-2"));
  });

  test(`a case jump does not take focus back from the next control in ${engine.name()}`, async (t) => {
    const { page, press, focused } = await openReport(t, engine);
    const current = page.locator('.case-row[aria-current="location"]');
    const start = page.url();
    await press("#first-failure");
    await focused("#case-3");
    await page.evaluate(() => {
      document.getElementById("next-failure").click();
      document.getElementById("case-number").focus();
    });
    await page.waitForURL(start + "#case-4");
    await focused("#case-number");
    assert.equal(await current.getAttribute("id"), "case-4");
    await page.goBack();
    await page.waitForURL(start);
    await current.waitFor({ state: "detached" });
    await page.goForward();
    await focused("#case-4");
    assert.equal(await current.getAttribute("id"), "case-4");
    await press("#first-failure");
    await focused("#case-3");
    assert.equal(await current.getAttribute("id"), "case-3");
    assert(await page.evaluate(() => {
      const background = (id) => getComputedStyle(document.getElementById(id)).backgroundColor;
      return background("case-3") !== background("case-4") && background("case-4") === background("case-1");
    }));
  });

  test(`keep focus, filter, selection and copy controls through a refresh in ${engine.name()}`, async (t) => {
    const { page, send, reply, focused, press, tick, state, reads, select } = await openReport(t, engine);
    await press("#expand-1");
    await press("#failed-only");
    assert(await page.isHidden("#feedback-1"));
    await press("#expand-3");
    await send();
    await select("#note-3");
    await reply(graded);
    assert.equal(await state(), "Selecting");
    assert.equal(await page.evaluate(() => getSelection().toString()), "Feedback 8\nnext line");
    await tick(5000);
    assert.equal(await reads(), 1);
    await page.evaluate(() => {
      getSelection().removeAllRanges();
      document.dispatchEvent(new Event("selectionchange"));
    });
    await tick();
    assert.equal(await reads(), 2);
    await page.focus("#expand-3");
    await reply(graded.replace("Feedback 8", "Updated 8"));
    await focused("#expand-3");
    assert.equal(await page.getAttribute("#failed-only", "aria-pressed"), "true");
    assert(await page.isVisible("#feedback-3"));
    await press("#copy-note-3");
    assert.deepEqual(await page.evaluate(() => window.copies), ["Updated 8\nnext line"]);
    assert.equal(await page.innerText("#copy-note-3"), "Copied");
    await page.evaluate(() => {
      navigator.clipboard.writeText = () => Promise.reject(new Error("denied"));
      document.execCommand = () => false;
    });
    await press("#copy-note-3");
    await page.getByText("Failed", { exact: true }).waitFor();
    await focused("#copy-note-3");
    await press("#failed-only");
    assert(await page.isVisible("#feedback-1"));
    await page.fill("#case-number", "0090");
    await page.locator("#case-number").evaluate((input) => input.setSelectionRange(1, 3));
    await send();
    await reply(graded);
    await focused("#case-number");
    assert.deepEqual(await page.locator("#case-number").evaluate((input) =>
      [input.value, input.selectionStart, input.selectionEnd]), ["0090", 1, 3]);
    await select("#source");
    await send();
    await reply(graded.replace("Batch 2", "Updated"));
    assert.equal(await state(), "");
    assert(await page.getByText("Updated", { exact: true }).isVisible());
    await page.focus("#source");
    await send();
    await reply(limited);
    await focused("#source");
    assert(await page.isHidden("[data-rejudge]"));
    assert(await page.isHidden("#failed-only"));
  });

  test(`follow printed case numbers across rejudging in ${engine.name()}`, async (t) => {
    const { page, send, reply, focused, press } = await openReport(t, engine, { hash: "#case-3" });
    const rerun = (id) => graded.replaceAll("-3", "-" + id).replace("Feedback 8", "New feedback");
    await page.fill("#case-number", "008");
    await press("#failed-only");
    await press("#expand-3");
    await page.focus("#copy-note-3");
    await send();
    await reply(rerun(31));
    assert(page.url().endsWith("#case-31"));
    assert.equal(await page.getAttribute("#case-31", "aria-current"), "location");
    await focused("#copy-note-31");
    assert.equal(await page.innerText("#note-31"), "New feedback\nnext line");
    assert.equal(await page.innerText("#failure-position"), "1 / 2");
    await send();
    await reply(pending);
    await focused("#verdict-title");
    assert.equal(await page.locator(".case-feedback").count(), 0);
    await page.focus("#source");
    await send();
    await reply(pending.replace("</div>", batch(1, [[51, 1, "AC"]]) + "</div>"));
    await send();
    await reply(rerun(63));
    await focused("#source");
    assert(page.url().endsWith("#case-63"));
    assert(await page.isVisible("#feedback-63"));
    assert.equal(await page.inputValue("#case-number"), "008");
    assert.equal(await page.getAttribute("#failed-only", "aria-pressed"), "true");
    await send();
    await reply(limited);
    await send();
    await reply(rerun(74));
    assert(await page.isHidden("#feedback-74"));
    assert.equal(await page.inputValue("#case-number"), "");
    assert.equal(await page.getAttribute("#failed-only", "aria-pressed"), "false");
  });

  test(`recover from bad fragments, timeouts and interrupted requests in ${engine.name()}`, async (t) => {
    const { page, send, reply, reads, tick, state, press, focused } = await openReport(t, engine, { initial: pending });
    const refresh = ".judging-notice button";
    await press(refresh);
    assert.equal(await state(), "Refreshing");
    await press(refresh);
    assert.equal(await reads(), 1);
    await page.evaluate(() => { window.update(); window.update(); });
    await reply(graded.replace('data-id="7"', 'data-id="8"'));
    assert.equal(await state(), "Paused");
    assert.equal(await page.innerText("#verdict-title"), "Grading");
    await tick();
    assert.equal(await reads(), 2);
    await reply("<div>Login</div>");
    for (const [delay, code] of [[8000, 500], [16000, 0], [30000, 503]]) {
      await tick(delay);
      await reply(code);
    }
    await tick(60000);
    assert.equal(await reads(), 5);
    assert.equal(await state(), "Paused");
    await press(refresh);
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true })));
    assert(await page.evaluate(() => window.reads.at(-1).aborted));
    await send();
    await reply(graded);
    assert.equal(await reads(), 6);
    assert.equal(await page.innerText("#verdict-title"), "Grading");
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    await tick();
    assert.equal(await reads(), 7);
    await page.evaluate(() => window.connection(false));
    await page.evaluate(() => window.connection(true));
    await reply(pending);
    await tick();
    assert.equal(await reads(), 8);
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
      dispatchEvent(new Event("offline"));
    });
    assert.equal(await state(), "");
    assert.equal(await page.getAttribute(refresh, "aria-disabled"), "true");
    await press(refresh);
    await tick(6000);
    assert.equal(await reads(), 8);
    await page.evaluate(() => {
      delete navigator.onLine;
      dispatchEvent(new Event("online"));
    });
    await tick();
    assert.equal(await reads(), 9);
    await reply(graded);
    await focused("#verdict-title");
    assert.equal(await state(), "WA");
    assert(await page.isHidden(refresh));
    assert(await page.isHidden("#abort-button"));
    assert(await page.isVisible("[data-rejudge]"));
    await tick(5000);
    assert.equal(await reads(), 9);
  });

  test(`remove unavailable results even during a selection in ${engine.name()}`, async (t) => {
    const { page, send, select, reply, press, focused, state, tick, reads } = await openReport(t, engine);
    await press("#expand-3");
    await select("#note-3");
    await send();
    await reply(limited);
    assert(await page.isHidden("#note-3"));
    assert(await page.isHidden("[data-rejudge]"));
    await focused("#verdict-title");
    await send();
    await reply(graded);
    await press("#expand-1");
    await select("#note-1");
    await send();
    await reply(graded);
    assert.equal(await state(), "Selecting");
    await send();
    await reply(engine === chromium ? 401 : 403);
    assert.equal(await state(), "No access");
    assert.equal(await page.locator("#test-cases > *").count(), 0);
    await focused(".judging-notice a");
    await send();
    await tick(10000);
    assert.equal(await reads(), 4);
    await page.keyboard.press("Control+Enter");
    assert.equal(await page.evaluate(() => window.aborts), 0);
  });

  test(`recheck permissions during a selection and on account switch in ${engine.name()}`, async (t) => {
    const { page, send, select, reply, press, state } = await openReport(t, engine);
    await press("#expand-3");
    await select("#note-3");
    await send();
    await reply(graded.replace('data-can-rejudge="1"', 'data-can-rejudge="0"'));
    assert.equal(await state(), "Selecting");
    assert(await page.isHidden("[data-rejudge]"));
    assert.equal(await page.evaluate(() => getSelection().toString()), "Feedback 8\nnext line");
    await send();
    await reply(graded.replace('data-access="cases"', 'data-access="cases:0:hidden"')
      .replace("Feedback 8\nnext line", ""));
    assert.equal(await state(), "");
    assert.equal(await page.textContent("#note-3"), "");
    await send();
    await reply(graded.replace('data-viewer="2"', 'data-viewer="9"'));
    assert.equal(await state(), "No access");
    assert.equal(await page.locator("#test-cases > *").count(), 0);
    assert(await page.isVisible(".judging-notice a"));
  });

  test(`disable abort immediately during a deferred update in ${engine.name()}`, async (t) => {
    const { page, select, send, reply, state } = await openReport(t, engine, { initial: pending });
    await select("#verdict-title");
    await send();
    await reply(graded);
    assert.equal(await state(), "Selecting");
    assert(await page.isHidden("#abort-button"));
    await page.keyboard.press("Control+Enter");
    assert.equal(await page.evaluate(() => window.aborts), 0);
  });
}
