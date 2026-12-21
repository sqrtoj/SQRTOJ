import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

// Use the production markup and script without an account, server or network requests.
const template = readFileSync(new URL("../templates/widgets/organization-picker.html", import.meta.url), "utf8");
const script = readFileSync(new URL("../resources/organization-picker.js", import.meta.url), "utf8");

async function loadPicker(page, selected) {
  const options = Array.from({ length: 103 }, (_, index) =>
    `<option value="${index}"${index < selected ? " selected" : ""}>Đội số ${index}</option>`
  );
  const select = `<select id="clubs" name="clubs" multiple>${options.join("")}</select>`;
  const widget = template.replace("{{ select }}", select);
  await page.setContent(`<!doctype html><form>${widget}<button type="reset">Reset</button></form><script>${script}</script>`);
}

for (const engine of [chromium, firefox]) {
  test(`ordered organization picker in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const list = page.locator("li");
    const search = page.getByRole("searchbox");
    const more = page.locator(".show-more");
    const values = () => page.locator("form").evaluate((form) => new FormData(form).getAll("clubs"));
    const focused = (control) => control.evaluate((el) => el === document.activeElement);

    await t.test("load a batch, search all options and reorder the submitted values", async () => {
      await loadPicker(page, 1);
      assert.equal(await list.count(), 40);
      await more.press("Enter");
      assert.equal(await list.count(), 80);
      assert(await focused(list.nth(40).getByRole("checkbox")));
      await search.fill("doi so 102");
      await search.press("ArrowDown");
      assert.equal(await list.count(), 1);
      assert(await more.isHidden());
      await page.keyboard.press("Space");
      await page.keyboard.press("Escape");
      assert(await focused(search));
      assert.equal(await search.inputValue(), "");
      assert.equal(await list.count(), 40);
      assert.deepEqual(await values(), ["0", "102"]);
      await list.first().locator('[data-step="1"]').press("Enter");
      assert.deepEqual(await values(), ["102", "0"]);
      assert(await focused(list.nth(1).locator('[data-step="1"]')));
    });

    await t.test("reset restores the original memberships and their order", async () => {
      await loadPicker(page, 2);
      const checked = () => page.locator("li:has(:checked) span").allTextContents();
      const reset = page.getByRole("button", { name: "Reset" });
      await list.first().locator('[data-step="1"]').press("Enter");
      await page.locator("select").evaluate((select) => {
        select.add(new Option("New club", "103", true, true));
        select.dispatchEvent(new Event("change", { bubbles: true }));
        select.form.addEventListener("reset", (event) => event.preventDefault(), { once: true });
      });
      await reset.click();
      assert.deepEqual(await values(), ["1", "0", "103"]);
      assert.deepEqual(await checked(), ["Đội số 1", "Đội số 0", "New club"]);
      await search.fill("new");
      await reset.press("Enter");
      await list.first().getByText("Đội số 0", { exact: true }).waitFor({ timeout: 1500 });
      assert.equal(await search.inputValue(), "");
      assert.deepEqual(await values(), ["0", "1"]);
      assert.deepEqual(await checked(), ["Đội số 0", "Đội số 1"]);
      await search.fill("new");
      assert.equal(await list.count(), 1);
      assert.equal(await list.getByRole("checkbox").isChecked(), false);
      await search.press("Escape");
      await page.locator("select").evaluate((select) => {
        select.options[1].selected = false;
        window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
      });
      assert.deepEqual(await checked(), ["Đội số 0"]);
      assert.deepEqual(await values(), ["0"]);
    });

    await t.test("deselecting the last of more than one batch keeps keyboard focus", async () => {
      await loadPicker(page, 46);
      const before = await values();
      assert.equal(before.length, 46);
      const last = list.nth(45).getByRole("checkbox");
      await last.press("Space");
      assert.deepEqual(await values(), before.slice(0, -1));
      assert(await focused(last));
      await page.keyboard.press("Space");
      assert.deepEqual(await values(), before);
      await more.press("Enter");
      assert(await focused(list.nth(46).getByRole("checkbox")));
    });
  });
}
