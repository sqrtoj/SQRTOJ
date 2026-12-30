import assert from "node:assert/strict";
import test from "node:test";
import { chromium, firefox } from "playwright";

import { resource, vendor } from "./admin-assets.js";

const script = resource("administration.js");
const selectFilter = `
  <script>
    window.gettext = (text) => text;
    window.interpolate = (text, args) => text.replace("%s", args[0]);
  </script>
  <script>${vendor("js/core.js")}</script>
  <script>${vendor("js/SelectBox.js")}</script>
  <script>${vendor("js/SelectFilter2.js")}</script>`;

async function inlinePage(engine, t, group, head = "") {
  const browser = await engine.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.setContent(`<!doctype html><style>${resource("administration.css")}</style>${head}
    <body class="staff change-form">
      <div class="staff-layout">
        <main id="content"><div id="content-main"><form method="post">${group}</form></div></main>
      </div>
      <template id="inline-columns"><div class="column-scroll" role="group" aria-label="Table columns" hidden>
        <span class="column-scroll-label">More columns</span>
        <button type="button" aria-label="Previous columns"><i class="fa fa-arrow-left" aria-hidden="true"></i></button>
        <button type="button" aria-label="Next columns"><i class="fa fa-arrow-right" aria-hidden="true"></i></button>
      </div></template>
      <script>${vendor("js/vendor/jquery/jquery.js")}</script>
      <script>${vendor("js/jquery.init.js")}</script>
      <script>${vendor("js/inlines.js")}</script>
      <script>${script}</script>`);
  await page.evaluate(() => new Promise((resolve) => window.django.jQuery(() => resolve())));
  return page;
}

function afterPaint(page) {
  return page.evaluate(() => new Promise((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
}

function problemRow(index, title, order = index + 1) {
  const prefix = `contest_problems-${index}`;
  return `<tr class="form-row has_original">
    <td class="drag"></td>
    <td class="original"><p>${title}</p><input type="hidden" name="${prefix}-order" value="${order}"></td>
    <td class="field-problem"><select name="${prefix}-problem"><option>${title}</option></select></td>
    <td><input type="checkbox" name="${prefix}-partial"></td>
  </tr>`;
}

for (const engine of [chromium, firefox]) {
  test(`staff navigation keeps a single masthead and a separate desktop rail in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${resource("administration.css")}</style>
      <body class="staff" data-workspace>
      <header class="staff-header"><div class="staff-bar">
        <a class="staff-brand" href="/"><img width="48" height="36" alt="OJ"><span>Admin</span></a>
        <details class="staff-menu"><summary aria-label="All sections"><i class="fa fa-search"></i><span>All sections</span></summary>
          <div class="menu-panel">
            <div class="directory-search"><i class="fa fa-search"></i><input type="search" placeholder="Find a section"></div>
            <a href="#">Problems</a>
          </div>
        </details>
        <div class="staff-tools">
          <a class="staff-site" href="#"><span>View site</span><i class="fa fa-external-link"></i></a>
          <button id="theme-toggle"><i class="fa fa-moon-o"></i></button>
          <details class="staff-account"><summary>
            <span class="initial" data-initial="Q"></span><span class="staff-name">qa_long_handle</span><i class="fa fa-angle-down"></i>
          </summary></details>
        </div>
      </div></header>
      <div class="staff-layout">
        <nav class="staff-links">
          <a href="#">Problems</a><a href="#">Submissions</a><a href="#">Contests</a><a href="#">Users</a>
        </nav>
        <main id="content"><h1>Problems</h1></main>
      </div>`);
    for (const width of [1440, 1141, 960, 820, 700, 390, 320]) {
      await page.setViewportSize({ width, height: 600 });
      for (const zoom of [100, 125, 175, 200]) {
        await page.evaluate((zoom) => { document.documentElement.style.fontSize = zoom + "%"; }, zoom);
        const bar = page.locator(".staff-bar");
        assert(await bar.evaluate((el) => el.scrollWidth <= el.clientWidth && el.offsetHeight <= 80),
          `single row at ${width}px and ${zoom}%`);
        for (const selector of [".staff-brand", ".staff-menu summary", ".staff-site", "#theme-toggle", ".staff-account summary"]) {
          const rect = await bar.locator(selector).boundingBox();
          assert(rect.x >= 0 && rect.x + rect.width <= width && rect.width >= 44 && rect.height >= 44, selector);
        }
        const sections = page.locator(".staff-links > a:visible");
        assert.equal(await sections.count(), width >= 1120 ? 4 : 0);
        if (width >= 1120) {
          const rail = await page.locator(".staff-links").boundingBox();
          const main = await page.locator("main").boundingBox();
          assert(rail.x + rail.width <= main.x && rail.y >= (await bar.boundingBox()).height);
        }
        const trigger = bar.locator(".staff-menu summary");
        assert.equal(await trigger.getAttribute("aria-label"), "All sections");
        assert.equal(await trigger.locator("span").textContent(), "All sections");
        await trigger.press("Enter");
        assert(await bar.locator(".menu-panel").evaluate((panel) => {
          const { left, right } = panel.getBoundingClientRect();
          const input = panel.querySelector("input");
          const start = input.getBoundingClientRect().left + parseFloat(getComputedStyle(input).paddingLeft);
          const icon = panel.querySelector(".fa-search").getBoundingClientRect();
          return left >= 16 && right <= innerWidth - 16 && start >= icon.right + 8;
        }), `directory at ${width}px and ${zoom}%`);
        await trigger.press("Enter");
      }
    }
  });

  test(`staff related fields fit before and after Select2 starts in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 320, height: 660 } });
    await page.setContent(`<!doctype html><style>html { font-size: 200% }
      ${resource("select2/4.0.3/css/select2.min.css")}
      ${resource("administration.css")}</style>
      <body class="staff change-form"><main id="content"><div class="related-widget-wrapper">
        <select><option>Winter programming competition</option></select>
        <a href="#" class="related-widget-wrapper-link">+</a>
      </div></main>`);
    const select = page.locator("select");
    assert(await select.evaluate((el) => el.offsetHeight >= 44 && el.offsetWidth >= 180));
    await select.evaluate((el) => el.classList.add("select2-hidden-accessible"));
    assert(await select.evaluate((el) => el.offsetWidth <= 1 && el.offsetHeight <= 1));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  });

  test(`a rejected staff edit keeps the error and each save option reachable in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <iframe name="result" hidden></iframe>
      <div id="staff-offline" role="alert" hidden>Offline</div>
      <div>
        <p class="errornote">Please correct the errors below.</p>
        <fieldset class="module aligned">
          <div class="form-row" hidden><ul class="errorlist"><li>Hidden</li></ul></div>
          <div class="form-row" style="height: 1100px"><input name="title" value="Draft"></div>
          <div class="form-row errors">
            <ul class="errorlist"><li>Enter a whole number.</li></ul>
            <div><label for="points">Points</label>
              <input id="points" name="points" aria-describedby="range">
              <div id="range" class="help">At least one</div>
            </div>
          </div>
          <div class="form-row" style="height: 850px"><input name="order"></div>
        </fieldset>
        <div class="submit-row">
          <input type="submit" name="_save" value="Save">
          <input type="submit" name="_continue" value="Save and continue">
          <p class="deletelink-box"><a class="deletelink" href="#delete">Delete</a></p>
        </div>
        <template id="save-options">
          <details class="save-options"><summary>Save options</summary><div class="menu-panel"></div></details>
        </template>
      </div>`);
    const guarded = () => page.evaluate(() => !dispatchEvent(new Event("beforeunload", { cancelable: true })));
    const save = () => page.locator("form").evaluate((form) => {
      // Firefox runs the native form action even for a synthetic submit.
      form.target = "result";
      const submitter = form.elements._continue;
      return form.dispatchEvent(new SubmitEvent("submit", { submitter, bubbles: true, cancelable: true }));
    });
    await page.waitForSelector("#points:focus");
    assert(await guarded());
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    assert.equal(await page.locator("#points").getAttribute("aria-invalid"), "true");
    assert.equal(await page.locator("#points + .errorlist + .help").count(), 1);
    const descriptions = await page.locator("#points").evaluate((field) =>
      field.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id).textContent));
    assert.deepEqual(descriptions, ["At least one", "Enter a whole number."]);
    for (const selector of [".errors .errorlist", "#points", "input[name=_save]"]) {
      assert(await page.locator(selector).evaluate((el) => {
        const rect = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
      }), selector);
    }
    await page.keyboard.press("Tab");
    assert(await page.locator("input[name=order]").evaluate((el) => el === document.activeElement));
    const saves = page.locator(".submit-row");
    assert.equal(await saves.evaluate((row) => getComputedStyle(row).position), "sticky");
    await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
    await page.locator(".submit-row[data-wrapped]").waitFor({ timeout: 2500 });
    assert.notEqual(await saves.evaluate((row) => getComputedStyle(row).position), "sticky");
    await page.evaluate(() => { document.documentElement.style.fontSize = ""; });
    await page.locator(".submit-row[data-wrapped]").waitFor({ state: "detached" });
    await page.locator(".save-options summary").press("Enter");
    await page.keyboard.press("Tab");
    assert(await page.locator("input[name=_continue]").evaluate((el) => el === document.activeElement));
    await page.context().setOffline(true);
    assert.equal(await save(), false);
    assert(await page.locator("#staff-offline").isVisible());
    assert(await guarded());
    await page.context().setOffline(false);
    await page.locator("#staff-offline").waitFor({ state: "hidden" });
    await page.evaluate(() => window.addEventListener("submit", (event) => event.preventDefault(), { once: true }));
    assert.equal(await save(), false);
    assert(await guarded());
    assert(await save());
    assert.equal(await save(), false);
    assert.equal(await guarded(), false);
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    assert(await guarded());
  });

  test(`adding and removing the only inline restores the staff form in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <div id="limits-group" class="js-inline-admin-formset inline-group" data-inline-type="tabular"
           data-inline-formset='{"name":"#limits","options":{"prefix":"limits","addText":"Add","deleteText":"Remove"}}'>
        <div class="tabular inline-related">
          <input type="hidden" name="limits-TOTAL_FORMS" id="id_limits-TOTAL_FORMS" value="0">
          <input type="hidden" name="limits-MIN_NUM_FORMS" id="id_limits-MIN_NUM_FORMS" value="0">
          <input type="hidden" name="limits-MAX_NUM_FORMS" id="id_limits-MAX_NUM_FORMS" value="1">
          <fieldset><h2>Limits</h2>
            <table>
              <thead><tr><th class="original"></th><th>Language</th><th>Seconds</th><th>KiB</th><th>Delete</th></tr></thead>
              <tbody><tr class="form-row empty-form" id="limits-empty">
                <td class="original"><input type="hidden" name="limits-__prefix__-id"></td>
                <td><select name="limits-__prefix__-language"><option>Python</option></select></td>
                <td><input type="number" name="limits-__prefix__-time"><div class="help">Time limit</div></td>
                <td><input type="number" name="limits-__prefix__-memory"></td>
                <td></td>
              </tr></tbody>
            </table>
          </fieldset>
        </div>
      </div>`);
    const panel = page.getByRole("region", { name: "Limits" });
    const add = page.getByRole("link", { name: "Add" });
    const next = page.getByRole("button", { name: "Next columns" });
    const total = page.locator("#id_limits-TOTAL_FORMS");
    const guarded = () => page.evaluate(() => !dispatchEvent(new Event("beforeunload", { cancelable: true })));
    const focused = (locator) => locator.evaluate((el) => el === document.activeElement);
    const empty = async () => {
      assert.equal(await total.inputValue(), "0");
      assert(await panel.locator("thead").isHidden());
      assert(await panel.evaluate((el) => el.tabIndex < 0 && el.clientWidth === el.scrollWidth));
      assert(await next.isHidden());
      assert(await add.isVisible());
      assert.equal(await guarded(), false);
      assert.equal(await page.locator("form[data-edited]").count(), 0);
    };
    await empty();
    await add.press("Enter");
    await next.waitFor();
    assert.equal(await total.inputValue(), "1");
    assert(await panel.locator("thead").isVisible());
    assert.equal(await panel.getAttribute("tabindex"), "0");
    assert.equal(await next.getAttribute("aria-controls"), await panel.locator("table").getAttribute("id"));
    const language = page.getByRole("combobox", { name: "Language · 1" });
    assert(await focused(language));
    assert.equal(await page.locator("#limits-empty .help[id]").count(), 0);
    assert(await page.locator("#limits-0 input[type=number]").first().evaluate((field) =>
      document.getElementById(field.getAttribute("aria-describedby")) === field.nextElementSibling));
    await page.getByRole("spinbutton", { name: "Seconds · 1" }).fill("2");
    assert(await guarded());
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    await next.press("Enter");
    assert(await panel.evaluate((el) => el.scrollLeft > 0));
    await page.setViewportSize({ width: 1440, height: 900 });
    await next.waitFor({ state: "hidden" });
    assert(await focused(language));
    assert.equal(await panel.getAttribute("tabindex"), null);
    await page.setViewportSize({ width: 320, height: 720 });
    await next.waitFor();
    await page.getByRole("link", { name: "Remove" }).press("Enter");
    await next.waitFor({ state: "hidden" });
    assert(await focused(add));
    await empty();
  });

  test(`deferred ticket fields keep their identity and drafts before Ace loads in ${engine.name()}`, async (t) => {
    const row = (index) => {
      const prototype = index === "__prefix__";
      const field = `messages-${index}-body`;
      return `<div class="inline-related${prototype ? " empty-form" : ""}" id="messages-${prototype ? "empty" : index}">
        <details class="message-new" open>
          <summary>Add a message manually</summary>
          <select name="messages-${index}-user" aria-label="Author"><option>Operator</option></select>
          <div class="main-martor main-martor-${field}" data-field-name="${field}" data-deferred>
            <div class="markdown-actions" hidden>
              <button type="button" data-format>Formatting</button>
              <span role="status" data-loading="Loading" data-error="Use plain text"></span>
              <button type="button" data-retry hidden>Retry</button>
            </div>
            <textarea class="martor" id="id_${field}" name="${field}"></textarea>
          </div>
        </details>
      </div>`;
    };
    const page = await inlinePage(engine, t, `
      <div id="messages-group" class="js-inline-admin-formset inline-group" data-inline-type="stacked"
           data-inline-formset='{"name":"#messages","options":{"prefix":"messages","addText":"Add","deleteText":"Remove"}}'>
        <fieldset>
          <input type="hidden" id="id_messages-TOTAL_FORMS" name="messages-TOTAL_FORMS" value="1">
          <input type="hidden" id="id_messages-MIN_NUM_FORMS" value="0">
          <input type="hidden" id="id_messages-MAX_NUM_FORMS" value="1000">
          ${row(0)}${row("__prefix__")}
        </fieldset>
      </div>`, `
      <style>${resource("pages/staff-ticket.css")}</style>
      <template id="markdown-media"><script src="https://editor.invalid/ace.js"></script></template>
      <template id="markdown-tools"></template>`);
    const requests = [];
    await page.route("**/*", (route) => {
      requests.push(route.request().url());
      return route.abort();
    });
    await page.addScriptTag({ content: resource("markdown-on-demand.js") });
    const add = page.locator(".add-row a");
    const namesMatch = () => page.locator(".main-martor").evaluateAll((widgets) =>
      widgets.every((widget) => {
        const name = widget.querySelector("textarea").name;
        return widget.dataset.fieldName === name && widget.classList.contains("main-martor-" + name);
      }));
    await add.press("Enter");
    await add.press("Enter");
    assert(await namesMatch());
    await page.locator("#messages-2 textarea").fill("Giữ bản nháp");
    await page.locator("#messages-1 .inline-deletelink").press("Enter");
    assert(await namesMatch());
    assert.deepEqual(requests, []);
    await page.locator("#messages-1 [data-format]").press("Enter");
    await page.locator("#messages-1 [data-retry]").waitFor();
    assert.deepEqual(requests, ["https://editor.invalid/ace.js"]);
    assert.equal(await page.locator("#messages-1 [role=status]").textContent(), "Use plain text");
    assert.equal(await page.locator("form").evaluate((form) => new FormData(form).get("messages-1-body")), "Giữ bản nháp");
    await page.locator("#messages-0 summary").press("Space");
    await page.locator("#messages-1 .inline-deletelink").press("Enter");
    assert(await add.isHidden());
    assert(await page.locator("#messages-0 summary").evaluate((el) => el === document.activeElement));
  });

  test(`the first contest problem lines up with its column headings in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <div id="contest_problems-group" class="js-inline-admin-formset inline-group sortable" data-inline-type="tabular"
           data-inline-formset='{"name":"#contest_problems","options":{"prefix":"contest_problems","addText":"Add","deleteText":"Remove"}}'>
        <div class="tabular inline-related">
          <input type="hidden" id="id_contest_problems-TOTAL_FORMS" name="contest_problems-TOTAL_FORMS" value="0">
          <input type="hidden" id="id_contest_problems-MIN_NUM_FORMS" value="0">
          <input type="hidden" id="id_contest_problems-MAX_NUM_FORMS" value="1000">
          <fieldset><h2>Problems</h2><table>
            <thead><tr><th>Sort</th><th colspan="2">Problem</th><th>Points</th><th>Partial</th><th>Delete</th></tr></thead>
            <tbody><tr class="form-row empty-form" id="contest_problems-empty">
              <td class="drag"></td><td class="original"><input type="hidden" name="contest_problems-__prefix__-id"></td>
              <td class="field-problem"><select name="contest_problems-__prefix__-problem"><option>First</option></select></td>
              <td><input type="number" name="contest_problems-__prefix__-points"></td>
              <td><input type="checkbox" name="contest_problems-__prefix__-partial"></td><td></td>
            </tr></tbody>
          </table></fieldset>
        </div>
      </div>`);
    await page.getByRole("link", { name: "Add" }).press("Enter");
    await page.getByRole("spinbutton", { name: "Points · 1" }).fill("50");
    for (const width of [390, 320, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      const offsets = await page.locator("table").evaluate((table) => {
        const fields = [...table.querySelector("tr.form-row:not(.empty-form)").cells];
        const headers = [...table.tHead.rows[0].cells];
        const right = (cell) => cell.getBoundingClientRect().right;
        return headers.map((header, i) => right(header) - right(fields[i ? i + 1 : i]));
      });
      assert.deepEqual(offsets, [0, 0, 0, 0, 0], `column offsets at ${width}px`);
    }
    await page.getByRole("link", { name: "Remove" }).press("Enter");
    assert(await page.locator("thead").isHidden());
  });

  test(`staff section links follow focus and history at the end of a form in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <details class="section-picker" hidden><summary>Go to section</summary><ol class="menu-panel"></ol></details>
      <div>
        <fieldset class="module" style="height: 1400px"><h2>Ranking</h2><input name="ranking"></fieldset>
        <div class="inline-group" id="problems"><fieldset><h2>Problems</h2><input name="points"></fieldset></div>
        <div class="inline-group" id="news"><fieldset><h2>News</h2><input name="title"></fieldset></div>
      </div>`);
    await page.setViewportSize({ width: 1440, height: 900 });
    const link = (id) => page.locator(`.section-picker a[href="#${id}"]`);
    const current = async (id) => {
      await page.waitForFunction((id) => {
        const selected = document.querySelectorAll(".section-picker [aria-current=location]");
        return selected.length === 1 && selected[0].hash === "#" + id;
      }, id, { timeout: 2000 });
    };
    await link("problems").waitFor();
    await link("problems").press("Enter");
    await current("problems");
    await link("news").press("Enter");
    await current("news");
    await page.goBack();
    await current("problems");
    assert(await page.locator("#problems").evaluate((section) => section === document.activeElement));
    await page.goForward();
    await current("news");
    await page.locator('[name="points"]').focus();
    await current("problems");
    // Firefox can finish scrolling to the focused input on the next paint.
    await afterPaint(page);
    await page.evaluate(() => scrollTo(0, 0));
    await current("staff-section-0");
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.equal(await page.evaluate(() => document.activeElement.name), "points");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator(".section-picker:not([open]) summary").press("Space");
    await link("news").waitFor();
    await link("news").press("Enter");
    await current("news");
    assert.equal(await page.locator(".section-picker").evaluate((picker) => picker.open), false);
    await page.locator(".section-picker summary").press("Space");
    await link("problems").press("Enter");
    await current("problems");
    await page.goBack();
    await page.waitForFunction(() => {
      const section = document.querySelector("#news");
      const { top, bottom } = section.getBoundingClientRect();
      return document.activeElement === section && top >= 0 && bottom <= innerHeight;
    }, null, { timeout: 2000 });
    await current("news");
  });

  test(`staff fields remain visible through reflow without undoing a manual scroll in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <style>
        html { overflow-anchor: none; }
        .statement { height: 1400px; }
        @media (min-width: 1000px) { .statement { height: 400px; } }
      </style>
      <div class="statement"></div>
      <div class="inline-group"><input name="score" value="5"></div>
      <div style="height: 1200px"></div>
      <div class="submit-row"><input type="submit" name="_save" value="Save"></div>`);
    const score = page.locator("[name=score]");
    await page.setViewportSize({ width: 1000, height: 900 });
    await score.focus();
    await afterPaint(page);
    const checkScore = async (width, height) => {
      await page.setViewportSize({ width, height });
      await afterPaint(page);
      assert(await score.evaluate((field) => {
        const box = field.getBoundingClientRect();
        const save = document.querySelector(".submit-row").getBoundingClientRect();
        return field === document.activeElement && box.top >= 0 && box.bottom <= Math.min(innerHeight, save.top);
      }), `${width}×${height}`);
    };
    await checkScore(360, 844);
    await checkScore(360, 420);
    await checkScore(1440, 900);
    assert.equal(await page.locator("form[data-edited]").count(), 0);
    await score.fill("6");
    await checkScore(390, 844);
    await checkScore(390, 550);
    await checkScore(390, 844);
    await page.evaluate(() => scrollTo(0, 0));
    await afterPaint(page);
    await page.setViewportSize({ width: 480, height: 844 });
    await afterPaint(page);
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.equal(await score.inputValue(), "6");
    assert.equal(await page.locator("form[data-edited]").count(), 1);
  });

  test(`staff test results keep whole fields next to their case number in ${engine.name()}`, async (t) => {
    const page = await inlinePage(engine, t, `
      <div id="test_cases-group" class="inline-group"><div class="tabular inline-related">
        <fieldset><h2>Test cases</h2><table>
          <thead><tr><th class="original"></th><th class="column-case_number">Case</th>
            <th class="column-status">Result</th><th class="column-time">Execution time (s)</th>
            <th>Memory (KiB)</th><th class="column-points">Points</th><th class="column-total">Points possible</th>
          </tr></thead>
          <tbody><tr class="form-row has_original">
            <td class="original"></td><td class="field-case_number">#17 <small>Batch 0</small></td>
            <td class="field-status"><select name="status"><option>Vượt giới hạn bộ nhớ (MLE)</option></select></td>
            <td class="field-time"><input name="time" type="number" step="any" value="12.345678"></td>
            <td class="field-memory"><input name="memory" type="number" step="any" value="1048576.0"></td>
            <td class="field-points"><input name="points" type="number" value="5"></td><td>10</td>
          </tr></tbody>
        </table></fieldset>
      </div></div>`);
    const panel = page.getByRole("region", { name: "Test cases" });
    const next = page.getByRole("button", { name: "Next columns" });
    const previous = page.getByRole("button", { name: "Previous columns" });
    const result = page.getByRole("combobox", { name: /Result.*#17.*Batch 0/ });
    const shown = () => panel.evaluate((el) => {
      const bounds = el.getBoundingClientRect();
      const key = el.querySelector(".field-case_number").getBoundingClientRect();
      if (Math.abs(key.left - bounds.left) > 1) return [];
      return [...el.querySelectorAll("input, select")].filter((field) => {
        const rect = field.getBoundingClientRect();
        return rect.left >= key.right && rect.right <= bounds.right;
      }).map((field) => field.name);
    });
    const clipped = () => panel.locator("input").evaluateAll((fields) =>
      fields.filter((field) => field.scrollWidth > field.clientWidth + 1).map((field) => field.name));
    for (const width of [320, 390, 544]) {
      await page.setViewportSize({ width, height: 844 });
      await next.waitFor();
      assert.deepEqual(await shown(), ["status"]);
      await next.press("Enter");
      assert.deepEqual(await clipped(), [], `clipped measurement at ${width}px`);
      assert.deepEqual(await shown(), ["time", "memory"]);
      await next.press("Space");
      assert.deepEqual(await shown(), ["points"]);
      await previous.press("Enter");
      assert.deepEqual(await shown(), ["time", "memory"]);
      await previous.press("Enter");
      // A swipe can leave the table between two column groups.
      for (const [fraction, button] of [[0.55, next], [1.45, previous]]) {
        await panel.evaluate((el, part) => {
          el.scrollLeft = part * (el.scrollWidth - el.clientWidth) / 2;
        }, fraction);
        await button.press("Enter");
        assert.deepEqual(await shown(), ["time", "memory"]);
      }
      await result.focus();
      for (const [key, fields] of [["Tab", ["time", "memory", "points"]], ["Shift+Tab", ["memory", "time", "status"]]]) {
        for (const field of fields) {
          await page.keyboard.press(key);
          assert.equal(await page.evaluate(() => document.activeElement.name), field);
          assert((await shown()).includes(field));
        }
      }
    }
    await page.setViewportSize({ width: 768, height: 900 });
    assert.deepEqual(await shown(), ["status", "time", "memory"]);
    await next.press("Enter");
    assert.deepEqual(await shown(), ["time", "memory", "points"]);
    assert.deepEqual(await clipped(), []);
    await page.setViewportSize({ width: 1440, height: 900 });
    await next.waitFor({ state: "hidden" });
    assert.deepEqual(await shown(), ["status", "time", "memory", "points"]);
    assert.deepEqual(await clipped(), []);
    await page.locator("[name=points]").focus();
    await page.setViewportSize({ width: 768, height: 900 });
    await next.waitFor();
    assert.deepEqual(await shown(), ["time", "memory", "points"]);
    assert.equal(await page.locator("form[data-edited]").count(), 0);
    const seconds = page.locator("[name=time]");
    const memory = page.locator("[name=memory]");
    const row = panel.getByRole("row").filter({ has: seconds });
    const rowHeight = async () => (await row.boundingBox()).height;
    const initialHeight = await rowHeight();
    const precision = panel.locator(".exact-value");
    const longTime = "0.08600000000000001";
    await seconds.fill(longTime);
    assert.equal(await precision.textContent({ timeout: 1000 }), longTime);
    assert.equal(await rowHeight(), initialHeight);
    await page.setViewportSize({ width: 320, height: 844 });
    await afterPaint(page);
    assert(await seconds.evaluate((input) => input.scrollWidth > input.clientWidth + 1));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert(await precision.evaluate((label) => {
      const bounds = label.getBoundingClientRect();
      const input = label.previousElementSibling.getBoundingClientRect();
      // Check the last digit is painted above the neighbouring cell.
      label.style.pointerEvents = "auto";
      const top = document.elementFromPoint(bounds.right - 1, bounds.top + bounds.height / 2);
      label.style.removeProperty("pointer-events");
      return top === label && bounds.top >= input.bottom - 1;
    }));
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    assert.equal(await page.locator("form").evaluate((form) => new FormData(form).get("time")), longTime);
    await seconds.press("Tab");
    assert.equal(await precision.count(), 0);
    await seconds.focus();
    assert.equal(await precision.textContent({ timeout: 1000 }), longTime);
    await seconds.fill("12.345678");
    assert.equal(await precision.count(), 0);
    assert.equal(await page.locator("form[data-edited]").count(), 0);
    await memory.fill("2048");
    await seconds.fill(longTime);
    await seconds.fill("12.345678");
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    await memory.fill("1048576.0");
    assert.equal(await page.locator("form[data-edited]").count(), 0);
  });

  test(`a rejected multi-select stays readable on a short screen in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 530 } });
    await page.setContent(`<!doctype html><style>${resource("administration.css")}</style>
      <body class="staff change-form"><main id="content"><div id="content-main"><form method="post">
      <fieldset class="module aligned" style="margin-block:900px">
        <div class="form-row errors">
          <ul class="errorlist"><li>Choose at least one group.</li></ul>
          <div><label for="groups">Groups</label>
            <div class="related-widget-wrapper">
              <select id="groups" multiple class="selectfilter" name="groups" data-field-name="groups" data-is-stacked="0">
                <option value="1">Team A</option>
              </select>
            </div>
          </div>
        </div>
      </fieldset></form></div></main>${selectFilter}<script>${script}</script>`);
    const error = page.locator(".errorlist");
    const id = await error.getAttribute("id");
    assert(id);
    assert(await error.evaluate((message) => {
      const bounds = message.getBoundingClientRect();
      return bounds.top >= 0 && bounds.bottom <= document.activeElement.getBoundingClientRect().top;
    }));
    assert(await page.locator("label[for=groups_from]").count());
    for (const field of ["#groups_from", "#groups_input", "#groups_to"]) {
      assert.equal(await page.locator(field).getAttribute("aria-describedby"), id);
    }
    assert.equal(await page.locator("#groups_to").getAttribute("aria-invalid"), "true");
    assert.equal(await page.locator("#groups_from:focus").count(), 1);
    await page.keyboard.press("Shift+Tab");
    assert.equal(await page.locator("#groups_input:focus").count(), 1);
    await page.keyboard.press("Tab");
    assert.equal(await page.locator("#groups_from:focus").count(), 1);
  });

  test(`staff edits survive a delayed page load in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    const html = `<!doctype html><body class="change-form">
      <img src="/logo.svg" alt="">
      <main id="content-main"><form method="post">
        <input name="title" value="Post"><button type="submit">Save</button>
        <div><select class="selectfilter" name="groups" id="groups" data-field-name="groups"
                     data-is-stacked="0" multiple>
          <option value="1" selected>Team A</option>
          <option value="2">Team B</option>
        </select></div>
      </form></main>
      ${selectFilter}
      <script>${script}</script>`;
    let finish;
    const image = new Promise((resolve) => { finish = resolve; });
    await page.route("**/*", async (route) => {
      if (route.request().resourceType() === "document") {
        return route.fulfill({ contentType: "text/html", body: html });
      }
      await image;
      await route.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg"/>' });
    });
    await page.goto("https://example.test/editor", { waitUntil: "domcontentloaded" });
    const title = page.locator('input[name="title"]');
    const guarded = () => page.evaluate(() => !dispatchEvent(new Event("beforeunload", { cancelable: true })));
    assert.equal(await guarded(), false);
    await title.fill("New title");
    const loading = await page.evaluate(() => document.readyState);
    const protectedEarly = await guarded();
    finish();
    await page.waitForLoadState("load");
    assert.equal(loading, "interactive");
    assert(protectedEarly);
    assert(await guarded());
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    await title.fill("Post");
    await title.press("Tab");
    assert(await page.getByRole("button", { name: "Save" }).evaluate((field) => field === document.activeElement));
    assert.equal(await guarded(), false);
    assert.equal(await page.locator("form[data-edited]").count(), 0);

    // Highlighting an option is not a membership change. Only moving it is.
    await page.locator("#groups_from").selectOption("2");
    assert.equal(await guarded(), false);
    await page.locator("#groups_add_link").press("Enter");
    assert(await guarded());
    assert.equal(await page.locator("form[data-edited]").count(), 1);
    await page.locator("#groups_to").selectOption("2");
    await page.locator("#groups_remove_link").press("Enter");
    assert.equal(await guarded(), false);
    assert.equal(await page.locator("form[data-edited]").count(), 0);
  });

  test(`keyboard navigation through the staff code editor in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const assets = {
      jquery: resource("libs/jquery-3.4.1.min.js"),
      ace: resource("vnoj/ace/1.4.14/ace.js"),
      widget: resource("../django_ace/static/django_ace/widget.js"),
    };
    await page.route("**/*", (route) => {
      const body = assets[new URL(route.request().url()).pathname.slice(1)];
      return body ? route.fulfill({ contentType: "text/javascript", body }) : route.abort();
    });
    await page.setContent(`<!doctype html><base href="https://example.test/">
      <script src="jquery"></script><script src="ace"></script><script src="widget"></script>
      <body class="staff"><form>
        <button type="button" id="before">Before</button>
        <label for="script">Script</label><span id="error">Invalid code</span>
        <div class="django-ace-editor">
          <div class="django-ace-toolbar">
            <button type="button" class="django-ace-max_min" hidden>Fullscreen</button>
          </div>
          <div id="ace_script" class="django-ace-widget loading" data-default-light-theme="textmate"
               data-exit-hint="Esc, then Tab to leave the editor."><div style="height:200px"></div></div>
          <textarea id="script" name="script" aria-invalid="true" aria-describedby="error">code</textarea>
        </div>
        <button type="button" id="after">After</button>
      </form>`);
    const focused = () => page.evaluate(() => document.activeElement.id || document.activeElement.className);
    const press = (key) => page.keyboard.press(key);
    const input = page.locator(".ace_text-input");
    const tool = page.getByRole("button", { name: "Fullscreen" });
    await tool.focus();
    await press("Tab");
    assert(await input.evaluate((field) => field === document.activeElement));
    await press("Escape");
    assert(await tool.evaluate((button) => button === document.activeElement));
    await press("Tab");
    assert.equal(await focused(), "after");
    await press("Shift+Tab");
    assert(await input.evaluate((field) => field === document.activeElement));
    await press("Escape");
    await press("Shift+Tab");
    assert.equal(await focused(), "before");
    await press("Tab");
    await press("Tab");
    await press("Escape");
    await press("Enter");
    await press("Tab");
    assert(await input.evaluate((field) => field === document.activeElement));
    await press("Escape");
    await page.locator("label").click();
    assert(await input.evaluate((field) => field === document.activeElement));
    assert.equal(await input.getAttribute("aria-invalid"), "true");
    const hints = await input.evaluate((field) => field.getAttribute("aria-describedby").split(" ")
      .map((id) => document.getElementById(id).textContent));
    assert.deepEqual(hints, ["Invalid code", "Esc, then Tab to leave the editor."]);
    await tool.press("Enter");
    assert.equal(await tool.getAttribute("aria-pressed"), "true");
    await press("Tab");
    await press("Escape");
    assert.equal(await tool.getAttribute("aria-pressed"), "false");
    await press("Tab");
    assert.equal(await focused(), "after");
    assert.equal(await page.locator("form").evaluate((form) => new FormData(form).get("script")), "code");
  });

  test(`staff checklists keep selection, form values and drafts in sync in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const checklist = (field) => `<fieldset class="checklist" data-field="${field}">
      <legend>${field}</legend>
      <div class="checklist-actions" hidden>
        <label><input type="checkbox" data-select-all> Check all</label><output></output>
      </div>
      <ul id="id_${field}">
        <li><label><input type="checkbox" name="${field}" value="1" checked> Python</label></li>
        <li><label><input type="checkbox" name="${field}" value="2"> C++</label></li>
        <li><label><input type="checkbox" name="${field}" value="3" disabled> Java</label></li>
      </ul>
    </fieldset>`;
    await page.setContent(`<!doctype html><body class="change-form">
      <main id="content-main"><form method="post">
        <div class="related-widget-wrapper">
          ${checklist("Languages")}
          <a href="/add/" id="add_id_Languages" class="related-widget-wrapper-link add-related">Add</a>
        </div>
        ${checklist("Other")}
        <div class="related-widget-wrapper">
          <fieldset class="checklist" data-field="Empty">
            <legend>Empty</legend>
            <div class="checklist-actions" hidden>
              <label><input type="checkbox" data-select-all> Check all</label><output></output>
            </div>
            <p class="help">Nothing here.</p><ul id="id_Empty"></ul>
          </fieldset>
          <a href="/add/" id="add_id_Empty" class="related-widget-wrapper-link add-related">Add</a>
        </div>
      </form></main>
      <script>${vendor("js/vendor/jquery/jquery.js")}</script>
      <script>${vendor("js/jquery.init.js")}</script>
      <script>${vendor("js/admin/RelatedObjectLookups.js")}</script>
      <script>${resource("staff-checklist.js")}</script>
      <script>${script}</script>`);
    await page.evaluate(() => new Promise((resolve) => window.django.jQuery(() => resolve())));

    const group = page.getByRole("group", { name: "Languages" });
    const toggle = group.getByRole("checkbox", { name: "Check all" });
    async function verify(count, edited, values, total = 2) {
      assert.equal(await toggle.isChecked(), count === total);
      assert.equal(await toggle.evaluate((input) => input.indeterminate), count > 0 && count < total);
      assert.equal(await group.getByRole("status").textContent(), `${count} / ${total}`);
      assert.equal(await group.getByLabel("Java").isChecked(), false);
      assert.equal(await page.locator("form").evaluate((form) => form.hasAttribute("data-edited")), edited);
      assert.deepEqual(await page.locator("form").evaluate((form) => [...new FormData(form)]), [
        ...values.map((value) => ["Languages", value]),
        ["Other", "1"],
      ]);
    }
    await verify(1, false, ["1"]);
    await toggle.press("Space");
    await verify(2, true, ["1", "2"]);
    await group.getByLabel("C++").press("Space");
    await verify(1, false, ["1"]);
    await toggle.press("Space");
    await toggle.press("Space");
    await verify(0, true, []);
    await page.locator("form").evaluate((form) => form.reset());
    await verify(1, false, ["1"]);

    await toggle.focus();
    await page.keyboard.press("Tab");
    assert.equal(await page.evaluate(() => document.activeElement.id), "add_id_Languages");
    const closed = await page.evaluate(() => {
      let calls = 0;
      const popup = { name: "id_Languages", close: () => calls++ };
      window.dismissAddRelatedObjectPopup(popup, "4", "New <b>language</b>");
      return calls;
    });
    assert.equal(closed, 1);
    assert.equal(await group.locator("b").count(), 0);
    assert(await group.getByLabel("New <b>language</b>").evaluate((field) => field === document.activeElement));
    await verify(2, true, ["1", "4"], 3);
    await page.keyboard.press("Space");
    await verify(1, false, ["1"], 3);

    const empty = page.getByRole("group", { name: "Empty" });
    assert(await empty.locator(".checklist-actions").isHidden());
    assert(await page.locator("#add_id_Empty").isVisible());
    await page.evaluate(() => {
      const popup = { name: "id_Empty", close() {} };
      window.dismissAddRelatedObjectPopup(popup, "5", "First choice");
    });
    assert(await empty.getByLabel("First choice").evaluate((input) => input.checked && input === document.activeElement));
    assert(await empty.getByLabel("Check all").isChecked());
    assert.equal(await empty.getByRole("status").textContent(), "1 / 1");
    assert.equal(await empty.locator(".help").count(), 0);
    assert(await empty.getByRole("link", { name: "Add" }).isVisible());
    await page.keyboard.press("Space");
    await verify(1, false, ["1"], 3);
  });

  test(`staff contest order, focus and draft recovery in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.setContent(`<!doctype html><body class="change-form">
      <main id="content-main"><form method="post">
        <div id="contest_problems-group" class="tabular inline-related">
          <h2>Problems</h2>
          <table>
            <thead><tr><th>Order</th><th colspan="2">Problem</th><th>Partial</th></tr></thead>
            <tbody>${problemRow(0, "First", 0)}${problemRow(1, "Second", 10)}</tbody>
          </table>
        </div>
        <span id="contest-order" role="status" data-up="Up" data-down="Down" data-position="Position"></span>
      </form></main><script>${script}</script>`);
    const draft = () => page.locator("form").evaluate((form) => form.hasAttribute("data-edited"));
    const orders = () => page.locator("form").evaluate((form) => {
      const data = new FormData(form);
      return [0, 1].map((i) => data.get(`contest_problems-${i}-order`));
    });
    const down = page.getByRole("button", { name: "Down · First" });
    const partial = page.locator('[name="contest_problems-0-partial"]');
    assert.equal(await partial.getAttribute("aria-label"), "Partial · 1");
    assert.equal(await draft(), false);
    await down.press("Enter");
    assert.deepEqual(await orders(), ["2", "1"]);
    assert.equal(await draft(), true);
    assert.equal(await page.getByRole("status").textContent(), "Position 2 / 2");
    assert(await down.evaluate((button) => button === document.activeElement));
    assert.equal(await down.getAttribute("aria-disabled"), "true");
    assert.equal(await partial.getAttribute("aria-label"), "Partial · 2");
    await page.getByRole("button", { name: "Up · First" }).press("Space");
    assert.deepEqual(await orders(), ["0", "10"]);
    assert.equal(await draft(), false);
    assert.equal(await partial.getAttribute("aria-label"), "Partial · 1");
    assert.equal(await page.locator("label").count(), 2);
    await partial.press("Space");
    await down.press("Enter");
    await page.getByRole("button", { name: "Up · First" }).press("Enter");
    assert.deepEqual(await orders(), ["0", "10"]);
    assert.equal(await draft(), true);
    await partial.press("Space");
    assert.equal(await draft(), false);
  });
}
