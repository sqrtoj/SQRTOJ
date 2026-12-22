import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

const findPanel = `
  <div id="find-panel" class="source-find" data-pattern-worker="/pattern.js"
       data-replaced="Replaced %(count)s" data-empty="None" data-limit="Limit"
       data-invalid="Invalid" data-unavailable="Unavailable" hidden>
    <div class="find-query">
      <input type="text" data-query>
      <div class="find-steps">
        <button type="button" data-step="-1"></button><button type="button" data-step="1"></button>
        <button type="button" data-close-find></button>
      </div>
    </div>
    <div class="find-options">
      <span data-count></span>
      ${["case", "word", "pattern", "scope"].map((option) =>
        `<button type="button" data-${option} aria-pressed="false"></button>`).join("")}
      <button type="button" data-select-matches hidden>Select</button>
      <button type="button" data-toggle-replace>Replace</button>
    </div>
    <div class="find-replace" hidden>
      <input type="text" data-replacement>
      <button type="button" data-replace>Replace</button><button type="button" data-replace-all>All</button>
    </div>
    <span role="alert"></span><span data-changes></span>
    <button type="button" data-undo-replace hidden>Undo</button>
  </div>`;

const toolbar = `
  <div class="source-tools">
    <button type="button" class="source-position" aria-controls="line-panel">
      <span data-line data-format="%(row)s:%(column)s"></span>
    </button>
    <div class="source-actions">
      <button type="button" data-find aria-controls="find-panel" hidden></button>
      <button type="button" data-download></button>
      <button type="button" aria-controls="display-panel"></button>
    </div>
    ${findPanel}
    <div class="source-panel" id="line-panel" hidden>
      <input id="source-line"><button type="button">Go</button>
      <span id="source-line-error" data-error="Lines %(last)s" data-column="Columns %(last)s"></span>
    </div>
    <div id="display-panel" hidden>
      <select data-font><option>16</option></select><select data-tab><option>4</option></select>
      <input data-wrap type="checkbox">
    </div>
  </div>
  <div class="django-ace-toolbar"><button type="button" class="django-ace-max_min"></button></div>
  <div id="editor" style="width:400px;height:240px"></div>`;

async function openSourceTools(t, engine, enhanced, value, hash = "") {
  const browser = await engine.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (url === "https://judge.test/pattern.js") {
      return route.fulfill({ contentType: "text/javascript", body: resource("source-pattern-worker.js") });
    }
    if (url !== "https://judge.test/") return route.abort();
    return route.fulfill({ contentType: "text/html", body: `<!doctype html>
      <style>${resource("style.css")}${resource("pages/solution.css")}
        #editor, textarea[name=source] { width: 100% !important; height: 30vh !important; min-height: 0; }
        #editor { display: ${enhanced ? "block" : "none"}; }
        textarea[name=source] { font: 16px/24px monospace; }
      </style>
      <form class="solution-form" data-too-long="Too long">
        <div class="source-entry">
          <div class="django-ace-editor">${toolbar}
            <textarea name="source" ${enhanced ? "hidden" : ""}></textarea>
          </div>
        </div>
        <button type="submit">Submit</button>
      </form>` });
  });
  await page.goto("https://judge.test/");
  if (enhanced) await page.addScriptTag({ content: resource("vnoj/ace/1.4.14/ace.js") });
  for (const file of ["solution-form.js", "source-search.js"]) await page.addScriptTag({ content: resource(file) });
  await page.evaluate(({ enhanced, value, hash }) => {
    const form = document.querySelector("form");
    const field = form.elements.source;
    form.onsubmit = (event) => {
      event.preventDefault();
      throw new Error("Editor controls submitted the form");
    };
    if (hash) {
      form.setAttribute("data-resubmission", "");
      field.defaultValue = value;
      history.replaceState(null, "", hash);
    }
    const tools = setupSourceTools(form, () => {});
    if (enhanced) {
      const editor = ace.edit("editor");
      editor.session.on("change", () => { field.value = editor.getValue(); });
      editor.setValue(value, -1);
      tools.attach(editor);
      window.addEventListener("resize", () => editor.resize());
    } else {
      field.value = value;
      field.setSelectionRange(0, 0);
    }
    if (hash) window.dispatchEvent(new PageTransitionEvent("pageshow"));
    else tools.focus();
  }, { enhanced, value, hash });
  const state = () => page.evaluate((enhanced) => {
    const form = document.querySelector("form");
    const field = form.elements.source;
    return {
      text: enhanced ? ace.edit("editor").getSelectedText() : field.value.slice(field.selectionStart, field.selectionEnd),
      payload: [...new FormData(form)],
    };
  }, enhanced);
  const counter = (value) => page.waitForFunction(
    (expected) => document.querySelector("[data-count]").textContent === expected, value,
  );
  const select = (start, end) => page.evaluate(({ enhanced, start, end }) => {
    if (enhanced) {
      const editor = ace.edit("editor");
      editor.textInput.focus();
      editor.selection.setRange({
        start: editor.session.doc.indexToPosition(start),
        end: editor.session.doc.indexToPosition(end),
      });
    } else {
      const source = document.querySelector("[name=source]");
      source.focus();
      source.setSelectionRange(start, end);
    }
  }, { enhanced, start, end });
  return { page, state, counter, select, errors };
}

for (const engine of [chromium, firefox]) {
  for (const enhanced of [false, true]) {
    const mode = (enhanced ? "Ace" : "textarea") + " in " + engine.name();

    test(`a compiler link places the caret without changing the submission in ${mode}`, async (t) => {
      const code = "first\n   error";
      const { page, state, errors } = await openSourceTools(t, engine, enhanced, code, "#line-2:4");
      assert.equal(await page.textContent("[data-line]"), "2:4");
      assert.deepEqual(await state(), { text: "", payload: [["source", code]] });
      await page.keyboard.type("fix");
      assert.deepEqual((await state()).payload, [["source", "first\n   fixerror"]]);
      assert.deepEqual(errors, []);
    });

    test(`search, replace and undo only edit the source in ${mode}`, async (t) => {
      const code = "sum sum_2 Sum tăng_sum\nsum 42";
      const { page, state, counter, errors } = await openSourceTools(t, engine, enhanced, code);
      const press = (key) => page.keyboard.press(key);
      const action = (name) => page.locator(`[data-${name}]`).press("Enter");
      const query = page.locator("[data-query]");
      const replacement = page.locator("[data-replacement]");
      await press("Control+f");
      await query.fill("sum");
      await counter("1 / 5");
      await action("word");
      await counter("1 / 3");
      await action("case");
      await counter("1 / 2");
      await query.press("Shift+Enter");
      await counter("2 / 2");
      await press("Tab");
      assert(await page.locator('[data-step="-1"]').evaluate((button) => document.activeElement === button));
      await action("toggle-replace");
      await replacement.fill("$1");
      await action("replace-all");
      assert.deepEqual((await state()).payload, [["source", "$1 sum_2 Sum tăng_sum\n$1 42"]]);
      await action("undo-replace");
      assert.deepEqual(await state(), { text: "sum", payload: [["source", code]] });
      await action("word");
      await query.fill("sum (\\d+)");
      await action("pattern");
      await counter("1 / 1");
      await replacement.fill("total($1)");
      await replacement.press("Enter");
      await counter("None");
      assert.deepEqual((await state()).payload, [["source", "sum sum_2 Sum tăng_sum\ntotal(42)"]]);
      await action("undo-replace");
      await query.fill("(");
      await page.locator('[data-query][aria-invalid="true"]').waitFor();
      assert(await page.locator("[data-replace-all]").isDisabled());
      await query.press("Escape");
      assert(await query.isHidden());
      assert.deepEqual((await state()).payload, [["source", code]]);
      assert.deepEqual(errors, []);
    });

    test(`replace follows the current selection and honours word boundaries in ${mode}`, async (t) => {
      const code = "d_sum sum sum sum_2";
      const { page, counter, state, select, errors } = await openSourceTools(t, engine, enhanced, code);
      const query = page.locator("[data-query]");
      const action = (name) => page.locator(`[data-${name}]`).press("Enter");
      await select(2, code.length - 2);
      await page.keyboard.press("Control+f");
      await query.fill("sum");
      await action("scope");
      await action("word");
      await counter("1 / 2");
      await action("toggle-replace");
      await page.locator("[data-replacement]").fill("total");
      await select(10, 13);
      await counter("2 / 2");
      await action("replace");
      assert.deepEqual((await state()).payload, [["source", "d_sum sum total sum_2"]]);
      await action("undo-replace");
      await counter("2 / 2");
      await select(0, 5);
      await counter("0 / 2");
      assert(await page.locator("[data-replace]").isDisabled());
      await page.keyboard.press("Control+f");
      assert.equal(await query.inputValue(), "d_sum");
      assert.deepEqual((await state()).payload, [["source", code]]);
      assert.deepEqual(errors, []);
    });

    test(`pattern edits preserve Windows line boundaries in ${mode}`, async (t) => {
      const original = "αβ\r\ncd\r\n\r\n42";
      const { page, state, counter, errors } = await openSourceTools(t, engine, enhanced, original);
      const query = page.locator("[data-query]");
      const action = (name) => page.locator(`[data-${name}]`).press("Enter");
      await page.keyboard.press("Control+f");
      await action("pattern");
      await action("toggle-replace");
      for (const [pattern, count, replacement, expected] of [
        ["^", 4, ">", ">αβ\n>cd\n>\n>42"],
        ["$", 4, "!", "αβ!\ncd!\n!\n42!"],
        ["\\n", 3, ";", "αβ;cd;;42"],
        ["(cd\\r?\\n)", 1, "<$1>", "αβ\n<cd\n>\n42"],
      ]) {
        await query.fill(pattern);
        await counter("1 / " + count);
        await page.locator("[data-replacement]").fill(replacement);
        await action("replace-all");
        assert.deepEqual((await state()).payload, [["source", expected]]);
        await action("undo-replace");
        assert.deepEqual((await state()).payload, [["source", original.replaceAll("\r\n", "\n")]]);
        if (enhanced) assert.equal(await page.evaluate(() => ace.edit("editor").getValue()), original);
      }
      assert.deepEqual(errors, []);
    });

    test(`jump and search keep the selected line visible after resize in ${mode}`, async (t) => {
      const code = "int x = 0;\n".repeat(119) + "int target = 42;";
      const { page, state, counter, errors } = await openSourceTools(t, engine, enhanced, code);
      const line = page.locator("#source-line");
      await page.keyboard.press("Control+g");
      await line.fill("1:99");
      await line.press("Enter");
      assert.equal(await line.getAttribute("aria-invalid"), "true");
      await line.fill("72:9");
      await line.press("Enter");
      assert.equal(await page.locator("[data-line]").innerText(), "72:9");
      if (!enhanced) {
        // The separate contest window hides everything outside its widget.
        await page.addStyleTag({ content: resource("pages/contest.css") });
        await page.evaluate(() => {
          document.documentElement.classList.add("widget-popup");
          document.querySelector("form").id = "contest-widget";
        });
      }
      await page.keyboard.press("Control+f");
      await page.locator("[data-query]").fill("target");
      await counter("1 / 1");
      for (const [width, height] of [[390, 844], [640, 320], [1440, 900]]) {
        await page.setViewportSize({ width, height });
        await page.waitForFunction(() => {
          const field = document.querySelector(".ace_scroller") || document.querySelector("[name=source]");
          const area = field.getBoundingClientRect();
          const mark = document.querySelector(".source-match, .ace_selection")?.getBoundingClientRect();
          return mark && mark.width > 20 && mark.top >= Math.max(area.top - 1, 0) &&
            mark.bottom <= Math.min(area.bottom + 1, innerHeight) && document.activeElement.matches("[data-query]");
        }, null, { timeout: 3000 });
      }
      assert.deepEqual(await state(), { text: "target", payload: [["source", code]] });
      await page.keyboard.press("Escape");
      await page.keyboard.press("Control+g");
      await line.fill("4");
      await line.press("Enter");
      await page.waitForFunction((aceEnabled) => aceEnabled ? ace.edit("editor").isRowFullyVisible(3) :
        document.querySelector("textarea[name=source]").scrollTop < 100, enhanced);
      assert.deepEqual(errors, []);
    });
  }

  test(`a position link respects early edits, restored pages and other controls in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.fulfill({ contentType: "text/html", body: "<!doctype html>" }));
    await page.goto("https://judge.test/edit#line-2:2");
    await page.addScriptTag({ content: resource("solution-form.js") });
    const states = await page.evaluate((markup) => {
      return ["regular", "persisted", "edit", "disabled", "readOnly", "focus", "invalid"].map((state) => {
        document.body.innerHTML = `<form>${markup}<textarea name="source">a\nbc</textarea><button id="next">Next</button></form>`;
        const form = document.querySelector("form");
        const input = form.elements.source;
        if (state !== "regular") form.setAttribute("data-resubmission", "");
        setupSourceTools(form, () => {});
        if (state === "edit") input.value += " draft";
        if (state === "disabled" || state === "readOnly") input[state] = true;
        if (state === "focus") document.querySelector("#next").focus();
        if (state === "invalid") history.replaceState(null, "", "#line-2:10");
        input.setSelectionRange(1, 1);
        window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: state === "persisted" }));
        return [input.selectionStart, document.activeElement.id, document.querySelector("#source-line-error").textContent];
      });
    }, toolbar);
    assert.deepEqual(states.slice(0, 5), Array(5).fill([1, "", ""]));
    assert.deepEqual(states[5], [1, "next", ""]);
    assert.deepEqual(states[6], [1, "source-line", "Columns 3"]);
  });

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
      window.solution = setupSolutionForm(form, true);
      window.solution.attachEditor(editor);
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
    const fileChoosers = [];
    page.on("filechooser", (chooser) => fileChoosers.push(chooser));
    await page.evaluate(() => window.solution.focusSolution());
    assert(await page.locator("[name=submission_file]:focus").isVisible());
    assert.equal(fileChoosers.length, 0);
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
    const selected = await page.evaluate(() => {
      const editor = ace.edit("editor");
      editor.selection.setRange({ start: { row: 0, column: 1 }, end: { row: 0, column: 4 } });
      window.solution.focusSolution();
      return editor.getSelectedText();
    });
    assert.equal(selected, "dit");
    assert(await page.locator(".ace_text-input").evaluate((el) => el === document.activeElement));
    assert.deepEqual(await page.evaluate(() => window.requests), ["cpp", "py"]);
    assert.deepEqual(errors, []);
  });
}
