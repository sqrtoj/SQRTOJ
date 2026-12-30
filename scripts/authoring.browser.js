import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

function record(index, enhanced) {
  const prefix = `items-${index}`;
  return `<div class="editor-record contest-record" role="group" aria-label="Row 1">
    <input type="hidden" name="${prefix}-id" value="${index === 0 ? "9" : ""}">
    <div class="form-field">
      <label for="id_${prefix}-choice">Choice</label>
      <select id="id_${prefix}-choice" name="${prefix}-choice" class="${enhanced ? "django-select2" : ""}">
        <option value="">Choose</option><option value="7">Seven</option><option value="8">Eight</option>
      </select>
    </div>
    <div class="form-field">
      <label for="id_${prefix}-points">Points</label>
      <input type="number" id="id_${prefix}-points" name="${prefix}-points" min="1" aria-describedby="hint">
    </div>
    <div class="form-field"><label for="id_${prefix}-order">Order</label>
      <input type="number" id="id_${prefix}-order" name="${prefix}-order"></div>
    <div class="form-field"><label for="id_${prefix}-limit">Submission limit</label>
      <input type="number" id="id_${prefix}-limit" name="${prefix}-limit"></div>
    ${index === 0 ? '<div class="form-field"><label class="check-field"><input name="items-0-DELETE" type="checkbox">Delete</label></div>'
      : '<button type="button" data-remove-record>Remove row</button>'}
  </div>`;
}

for (const engine of [chromium, firefox]) {
  test(`a rejected draft keeps its correction and leave warning in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const focused = (selector) => page.evaluate((selector) => document.activeElement.matches(selector), selector);
    const guarded = () => page.evaluate(() => !dispatchEvent(new Event("beforeunload", { cancelable: true })));
    const submit = () => page.locator("form").evaluate((form) =>
      form.dispatchEvent(new SubmitEvent("submit", { cancelable: true, bubbles: true, submitter: form.querySelector("button") })));
    const start = async (fields, enhanced = false, typing = false) => {
      await page.goto("about:blank");
      const scripts = ["libs/jquery-3.4.1.min.js", "common.js"];
      if (enhanced) scripts.push("libs/select2/select2.js", "django_select2.js");
      scripts.push("select-fields.js", "editor-form.js");
      await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/authoring.css")}</style>
        <iframe name="result" hidden></iframe>
        <form method="post" target="result" data-guard-draft data-unsaved class="editor-form">
          <label>Title <input id="title" name="title" value="Draft"></label>
          <div hidden><div role="alert">Hidden</div></div>
          <div style="visibility:hidden"><div role="alert">Not shown</div></div>
          <div role="alert"> </div>
          ${fields}
          <button type="submit">Save</button>
        </form>
        ${typing ? '<script>document.getElementById("title").focus()</script>' : ""}
        ${scripts.map((name) => "<script>" + resource(name) + "</script>").join("")}`);
      await page.evaluate(() => new Promise((resolve) => window.jQuery(() => setTimeout(resolve, 0))));
    };

    const choice = `<div class="form-field" style="margin-top:1100px">
        <label for="id_type">Type</label>
        <select id="id_type" class="django-select2" name="type" aria-invalid="true" aria-describedby="hint error">
          <option value="7">Seven</option>
        </select>
        <div id="error" role="alert">Choose a different option</div>
        <div id="hint">Required</div>
      </div>`;
    for (const enhanced of [false, true]) {
      await start(choice, enhanced);
      assert(await focused(enhanced ? ".select2-selection" : "#id_type"));
      assert(await focused('[aria-invalid="true"][aria-describedby~="error"]'));
      assert(await page.locator("#error").evaluate((el) => el.getBoundingClientRect().bottom <= innerHeight));
      assert(await guarded());
      await page.keyboard.press("Tab");
      assert(await focused("button"));
    }
    await start(choice, false, true);
    assert(await focused("#title"), "do not interrupt a user who already focused a field");
    await start(`<fieldset aria-invalid="true" aria-describedby="group-error">
      <legend>Organizations</legend><div role="alert" id="group-error">Update selection</div>
      <div hidden><input type="search"></div>
      <input type="checkbox" disabled>
      <input type="checkbox" id="available">
    </fieldset>`);
    assert(await focused("#available"), "skip hidden and unavailable group controls");
    await start(`<fieldset aria-invalid="true" aria-describedby="empty-error">
      <legend>Organizations</legend><div role="alert" id="empty-error">No choices</div>
      <div hidden><input type="search"></div>
    </fieldset>`);
    assert(await focused("#empty-error"));
    await start('<p id="global" role="alert">Could not save</p>' + choice);
    assert(await focused("#global"));
    await page.keyboard.press("Tab");
    assert(await focused("#id_type"));
    await page.context().setOffline(true);
    assert.equal(await submit(), false);
    assert(await guarded());
    await page.context().setOffline(false);
    await page.evaluate(() => window.addEventListener("submit", (event) => event.preventDefault(), { once: true }));
    assert.equal(await submit(), false);
    await page.waitForSelector("form[data-posting]", { state: "detached" });
    assert(await guarded());
    assert.equal(await page.locator("#title").inputValue(), "Draft");
    assert(await submit());
    assert.equal(await submit(), false);
    assert.equal(await guarded(), false);
    await page.locator("button[data-sending]").waitFor();
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    assert(await guarded());
    assert(await page.locator("button").isEnabled());
    assert.deepEqual(errors, []);
  });

  for (const enhanced of [false, true]) {
    test(`undo keeps ${enhanced ? "Select2" : "native"} rows and submitted names in ${engine.name()}`, async (t) => {
      const browser = await engine.launch();
      t.after(() => browser.close());
      const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
      await page.route("**/*", (route) => route.abort());
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await page.setContent(`<!doctype html>
        <style>${resource("style.css")}${resource("pages/authoring.css")}</style>
        <div class="editor-workspace">
        <details class="editor-index" open data-open-when="(min-width: 1000px)">
          <summary>Sections</summary>
          <nav><a href="#general">General</a><a href="#problems">Problems</a><a href="#save">Save</a></nav>
        </details>
        <form class="editor-form">
        <h2 id="general" tabindex="-1">General</h2>
        <label style="margin-bottom:1400px">Title <input id="title" value="Draft"></label>
        <div><h2 id="problems" tabindex="-1">Problems</h2><p id="hint">At least 1</p>
        <div data-formset="items" data-row-label="Row %(number)s">
          <input type="hidden" name="items-TOTAL_FORMS" value="1">
          <input type="hidden" name="items-INITIAL_FORMS" value="1">
          <input type="hidden" name="items-MAX_NUM_FORMS" value="4">
          ${record(0, enhanced)}
          <template>${record("__prefix__", enhanced)}</template>
          <button type="button" data-undo-record hidden>Undo removal</button>
          <button type="button" data-add-record hidden>Add</button>
        </div></div><button type="submit" id="save">Save</button></form></div>`);
      const scripts = ["libs/jquery-3.4.1.min.js"];
      if (enhanced) scripts.push("libs/select2/select2.js", "django_select2.js");
      for (const name of [...scripts, "select-fields.js", "editor-form.js"]) {
        await page.addScriptTag({ content: resource(name) });
      }
      const add = page.locator("[data-add-record]");
      const undo = page.locator("[data-undo-record]");
      const rows = page.locator(".editor-record");
      const remove = (index) => rows.nth(index).locator("[data-remove-record]").press("Enter");
      const focused = (locator) => locator.evaluate((el) => el === document.activeElement);
      const data = () => page.locator("form").evaluate((form) => Object.fromEntries(new FormData(form)));
      const checkRows = async (values) => {
        const fields = await data();
        assert.equal(fields["items-INITIAL_FORMS"], "1");
        assert.equal(fields["items-TOTAL_FORMS"], String(values.length + 1));
        assert.equal(fields["items-0-id"], "9");
        assert.equal(await rows.count(), values.length + 1);
        for (const [index, [choice, points]] of values.entries()) {
          const prefix = `items-${index + 1}`;
          assert.equal(fields[prefix + "-id"], "");
          assert.equal(fields[prefix + "-choice"], choice);
          assert.equal(fields[prefix + "-points"], points);
          const row = rows.nth(index + 1);
          assert.equal(await row.getAttribute("aria-label"), `Row ${index + 2}`);
          assert.equal(await row.getByRole("combobox", { name: /Choice/ }).count(), 1);
          assert.equal(await row.getByLabel("Points").inputValue(), points);
        }
        assert(await page.evaluate(() => {
          const ids = Array.from(document.querySelectorAll("[id]"), (el) => el.id);
          const refs = document.querySelectorAll("[aria-labelledby], [aria-describedby], [for]");
          return ids.length === new Set(ids).size && Array.from(refs).every((el) =>
            ["aria-labelledby", "aria-describedby", "for"].every((name) =>
              !el.hasAttribute(name) || el.getAttribute(name).split(" ").every((id) => document.getElementById(id))));
        }));
      };
      await add.waitFor();
      const initial = await data();
      const fill = async (choice, points) => {
        await add.press("Enter");
        const row = rows.last();
        assert(await focused(row.getByRole("combobox")));
        if (enhanced) {
          await page.keyboard.press("Enter");
          await page.locator(".select2-search__field").fill(choice === "7" ? "Seven" : "Eight");
          await page.keyboard.press("Enter");
        } else {
          await row.locator("select").selectOption(choice);
        }
        await row.getByLabel("Points").fill(points);
      };
      await fill("7", "10");
      const removeButton = rows.last().locator("[data-remove-record]");
      for (const width of [320, 390, 1000, 1440]) {
        await page.setViewportSize({ width, height: 844 });
        assert((await removeButton.boundingBox()).height >= 44);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        if (width >= 1000) {
          const point = await rows.last().getByLabel("Points").boundingBox();
          assert.equal((await removeButton.boundingBox()).y, point.y);
          assert.equal((await rows.first().getByLabel("Points").boundingBox()).x, point.x);
        }
      }
      await page.waitForSelector('a[href="#problems"][aria-current="location"]');
      await page.locator("#save").focus();
      await page.waitForSelector('a[href="#save"][aria-current="location"]');
      await page.setViewportSize({ width: 390, height: 844 });
      await fill("8", "0");
      await fill("7", "30");
      assert(await add.isDisabled());
      assert.equal(await page.locator("form").evaluate((el) => el.checkValidity()), false);
      await remove(2);
      assert(await focused(undo));
      assert((await undo.boundingBox()).height >= 44);
      // Firefox can finish the title's caret scroll after focus has left it.
      assert(await undo.evaluate(async (button) => {
        document.getElementById("title").focus();
        button.focus();
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const rect = button.getBoundingClientRect();
        return button === document.activeElement && rect.top >= 0 && rect.bottom <= innerHeight;
      }), "the focused undo action is still visible after layout");
      assert(await add.isEnabled());
      assert(await page.locator("form").evaluate((el) => el.checkValidity()));
      await checkRows([["7", "10"], ["7", "30"]]);
      await undo.press("Space");
      assert(await focused(rows.nth(2).getByRole("combobox")));
      assert(await undo.isHidden());
      await checkRows([["7", "10"], ["8", "0"], ["7", "30"]]);
      assert.equal(await page.locator("form").evaluate((el) => el.checkValidity()), false);
      await remove(2);
      await fill("8", "40");
      assert(await undo.isDisabled());
      await checkRows([["7", "10"], ["7", "30"], ["8", "40"]]);
      await remove(1);
      await remove(2);
      await undo.press("Enter");
      await checkRows([["7", "30"], ["8", "40"]]);
      await page.getByLabel("Delete").check();
      await remove(2);
      await remove(1);
      assert.deepEqual(await data(), { ...initial, "items-0-DELETE": "on" });
      await page.getByLabel("Delete").uncheck();
      assert.deepEqual(await data(), initial);
      assert.deepEqual(errors, []);
    });
  }
}
