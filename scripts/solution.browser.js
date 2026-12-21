import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

const toolbar = `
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
  <div id="editor" style="width:400px;height:240px"></div>`;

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
        ${toolbar}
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

  test(`runtime limits and templates follow imports and undo in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setContent(`<!doctype html>
      <form data-imported="Loaded %(filename)s" data-file-help="%(ext)s %(limit)s">
        <select name="language">
          <option value="cpp" data-ext="cpp" data-ace="text" data-fileonly="False" data-info="GCC"
            data-time="1 s" data-memory="64 MB" data-kib="65536 KiB">C++</option>
          <option value="py" data-ext="py" data-ace="text" data-fileonly="False" data-info="CPython"
            data-time="2.5 s" data-memory="128 MB" data-kib="131072 KiB">Python</option>
          <option value="file" data-ext="zip" data-fileonly="True" data-file-size="8" data-info="Zip"
            data-time="5 s" data-memory="256 MB" data-kib="262144 KiB">File</option>
        </select>
        <span class="runtime-details" hidden><span class="runtime-version"></span>
          <span data-time></span><span data-memory></span></span>
        <div class="source-entry">${toolbar}
          <textarea name="source" hidden></textarea>
          <label class="file-label"><input type="file" class="source-picker"></label>
          <span class="editor-help" id="hint"></span>
          <div class="source-templates"><button data-save-template></button><button data-remove-template></button></div>
          <span class="source-template-status"></span><span class="source-template-error" hidden><button></button></span>
          <div class="source-import" hidden><span></span><button type="button">Undo</button></div>
        </div>
        <div class="file-entry"><input type="file" name="submission_file"><span class="file-drop"></span></div>
        <div class="solution-feedback" hidden></div>
      </form>`);
    for (const name of ["vnoj/ace/1.4.14/ace.js", "solution-form.js"]) {
      await page.addScriptTag({ content: resource(name) });
    }
    await page.evaluate(() => {
      const form = document.querySelector("form");
      const editor = ace.edit("editor");
      editor.session.on("change", () => { form.elements.source.value = editor.getValue(); });
      window.requests = [];
      window.$ = {
        ajax({ data }) {
          window.requests.push(data.id);
          return {
            done(callback) {
              callback("template " + data.id, "success", { getResponseHeader: () => "text/plain" });
              return this;
            },
            fail() {},
          };
        },
      };
      setupSolutionForm(form, true).attachEditor(editor);
    });
    const language = page.locator("select[name=language]");
    const source = page.locator("textarea[name=source]");
    async function check(expected) {
      assert.deepEqual(await page.locator(".runtime-details").evaluate((element) => [
        element.hidden, ...Array.from(element.children, (child) => child.textContent),
        element.querySelector("[data-memory]").title,
      ]), [false, ...expected]);
    }
    const cpp = ["GCC", "1 s", "64 MB", "65536 KiB"];
    const py = ["CPython", "2.5 s", "128 MB", "131072 KiB"];
    await check(cpp);
    await language.selectOption("file");
    await check(["Zip", "5 s", "256 MB", "262144 KiB"]);
    assert(await source.isDisabled());
    await language.selectOption("cpp");
    await check(cpp);
    assert.deepEqual(await page.evaluate(() => window.requests), ["cpp"]);
    await page.locator(".source-picker").setInputFiles({
      name: "main.py", mimeType: "text/plain", buffer: Buffer.from("print(1)"),
    });
    await page.locator(".source-import button").waitFor();
    assert.equal(await source.inputValue(), "print(1)");
    await check(py);
    await page.locator(".source-import button").press("Enter");
    assert.equal(await source.inputValue(), "template cpp");
    await check(cpp);
    assert(await page.locator(".ace_text-input").evaluate((el) => el === document.activeElement));
    await language.selectOption("py");
    await check(py);
    assert.equal(await source.inputValue(), "template py");
    await page.evaluate(() => ace.edit("editor").setValue("edited", -1));
    await language.selectOption("cpp");
    await check(cpp);
    assert.equal(await source.inputValue(), "edited");
    assert.deepEqual(await page.evaluate(() => window.requests), ["cpp", "py"]);
    assert.deepEqual(errors, []);
  });
}
