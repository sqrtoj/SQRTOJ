import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

for (const engine of [chromium, firefox]) {
  test(`the solution toolbar returns focus exactly once in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setContent(`<!doctype html>
      <form>
        <div class="source-tools">
          <button type="button" class="source-position" aria-controls="line-panel">
            <span data-line data-format="%(row)s:%(column)s"></span>
          </button>
          <div class="source-actions">
            <button type="button" data-download></button>
            <button type="button" aria-controls="display-panel"></button>
          </div>
          <div class="source-panel" id="line-panel" hidden>
            <input id="source-line"><button type="button">Go</button><span id="source-line-error"></span>
          </div>
          <div id="display-panel" hidden>
            <select data-font><option>16</option></select><select data-tab><option>4</option></select>
            <input data-wrap type="checkbox">
          </div>
        </div>
        <div class="django-ace-toolbar"><button type="button" class="django-ace-max_min"></button></div>
        <div id="editor" style="width:400px;height:240px"></div>
        <textarea name="source" hidden></textarea><button id="next">Submit</button>
      </form>`);
    for (const name of ["vnoj/ace/1.4.14/ace.js", "solution-form.js"]) {
      await page.addScriptTag({ content: resource(name) });
    }
    await page.evaluate(() => {
      const editor = ace.edit("editor");
      editor.setValue("first\nsecond", -1);
      setupSourceTools(document.querySelector("form"), () => {}).attach(editor);
    });
    for (const key of ["Escape", "Enter"]) {
      await page.locator(".source-position").press("Enter");
      await page.locator("#source-line").fill("2");
      // Move on before the browser runs any timers scheduled by the editor.
      const [enteredEditor, keptFocus] = await page.evaluate(async (key) => {
        document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
        const entered = document.activeElement.matches(".ace_text-input");
        document.getElementById("next").focus();
        await new Promise((resolve) => setTimeout(resolve, 0));
        return [entered, document.activeElement.id === "next"];
      }, key);
      assert(enteredEditor, key);
      assert(keptFocus, key);
      assert(await page.locator("#line-panel").isHidden());
      assert.equal(await page.locator("[data-line]").innerText(), key === "Enter" ? "2:1" : "1:1");
    }
    assert.deepEqual(errors, []);
  });
}
