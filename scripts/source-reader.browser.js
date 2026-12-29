import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");
const lines = ["first", "", "\t🙂é", "x".repeat(400) + "token", "last"];

function reader(plain) {
  const code = plain ? lines.join("\n") : lines.map((line, i) =>
    `<span class="reader-row" id="line-${i + 1}"><a data-number="${i + 1}" href="#line-${i + 1}"
      tabindex="${i ? -1 : 0}"></a><span><span>${line.slice(0, 1)}</span>${line.slice(1)}</span></span>`).join("\n");
  return `<!doctype html><meta charset="utf-8">
    <style>${resource("style.css").trimStart()}${resource("pages/attempt.css").trimStart()}</style>
    <header style="height:var(--nav-height)"></header>
    ${plain ? "" : '<a data-resubmit href="/edit">Edit</a>'}
    <div class="source-wrap"><div class="reader-tools">
      <div class="reader-toolbar">
        <span class="reader-count">5 lines</span>
        <button id="reader-jump"><span data-position="Line %(number)s"
          data-column="Ln %(row)s, Col %(column)s"></span><span data-total hidden> / 5</span></button>
        <button id="reader-wrap">Wrap</button>
        <button id="reader-link" data-copy-link="#line-1">Link</button>
        <button id="copy-source-btn" data-copy-target="#source-text">Copy</button>
      </div>
      <form id="reader-location" hidden>
        <input id="reader-line" data-last="5"><button>Go</button><button type="button" data-close>Close</button>
        <span id="reader-error" data-error="Lines 1–5" data-column="Columns 1–%(last)s"></span>
      </form>
    </div><pre class="reader-body" tabindex="0"><code id="source-text" class="${plain ? "reader-plain" : ""}">${code}</code></pre>
    </div>
    <script>
      window.copied = [];
      Object.defineProperty(navigator, "clipboard", {value: {writeText: async (text) => window.copied.push(text)}});
    </script>
    <script>${resource("scroll-regions.js")}</script>
    <script data-copy="Copy" data-done="Copied">${resource("copy-code.js")}</script>
    <script>${resource("source-reader.js")}</script>`;
}

for (const engine of [chromium, firefox]) {
  for (const plain of [false, true]) {
    test(`navigate and copy a ${plain ? "plain" : "highlighted"} source position in ${engine.name()}`, async (t) => {
      const browser = await engine.launch();
      t.after(() => browser.close());
      const page = await browser.newPage({ viewport: { width: 390, height: 540 } });
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await page.route("**/*", (route) => route.request().isNavigationRequest()
        ? route.fulfill({ contentType: "text/html", body: reader(plain) }) : route.abort());
      const url = "https://judge.test/src/3?list=/submissions/2&username=solver&at=7#line-4:401";
      await page.goto(url);
      const mark = page.locator(".reader-column");
      const input = page.locator("#reader-line");
      const press = (selector) => page.locator(selector).press("Enter");
      async function check(text) {
        assert.equal(await mark.textContent(), text);
        assert.equal(await page.textContent("#source-text"), lines.join("\n"));
        assert(await mark.evaluate((element) => {
          const box = element.getBoundingClientRect();
          const gutter = document.querySelector("#source-text a[aria-current]");
          const tools = document.querySelector(".reader-tools");
          return box.left >= (gutter?.getBoundingClientRect().right || 0) && box.right <= innerWidth &&
            box.top >= tools.getBoundingClientRect().bottom && box.bottom <= innerHeight;
        }), "the marked character should be in view");
      }
      await check("t");
      if (!plain) assert.equal(await page.getAttribute("[data-resubmit]", "href"), "https://judge.test/edit#line-4:401");
      await press("#reader-wrap");
      await check("t");
      await press("#reader-link");
      await press("#copy-source-btn");
      assert.deepEqual(await page.evaluate(() => window.copied), ["https://judge.test/src/3#line-4:401", lines.join("\n")]);
      // A far-off column must not leave a short neighbouring line out of sight.
      await page.locator("#source-text [aria-current]").focus();
      await page.keyboard.press("ArrowDown");
      assert.equal(await page.locator(".reader-body").evaluate((body) => body.scrollLeft), 0);
      assert.equal(await mark.count(), 0);
      assert(page.url().endsWith("#line-5"));
      // With enlarged text the sticky toolbar can start below the viewport.
      await page.setViewportSize({ width: 320, height: 640 });
      await page.evaluate(() => {
        document.documentElement.style.fontSize = "200%";
        document.querySelector(".source-wrap").style.marginTop = "110vh";
        document.getElementById("reader-wrap").click();
        window.scrollTo(0, 0);
        location.hash = "#line-4:401";
      });
      await mark.waitFor();
      await check("t");
      await press("#reader-wrap");
      await check("t");
      await page.evaluate(() => {
        document.documentElement.style.fontSize = "";
        document.querySelector(".source-wrap").style.marginTop = "";
      });
      await page.setViewportSize({ width: 390, height: 540 });
      await press("#reader-jump");
      assert.equal(await input.inputValue(), "4:401");
      for (const [value, error] of [["1e2", "Lines 1–5"], ["6:9", "Lines 1–5"], ["2:2", "Columns 1–1"]]) {
        await input.fill(value);
        await input.press("Enter");
        assert.equal(await input.getAttribute("aria-invalid"), "true");
        assert.equal(await page.textContent("#reader-error"), error);
        assert.equal(page.url(), url);
      }
      await input.press("Escape");
      assert(await page.locator("#reader-jump:focus").count());
      for (const [value, text] of [["2:1", ""], ["3:2", "🙂"], ["3:3", "🙂"], ["3:1", "\t"], ["3:4", "é"]]) {
        await press("#reader-jump");
        await input.fill(value);
        await input.press("Enter");
        await check(text);
        assert(await page.locator('#source-text [aria-current="location"]:focus').count());
      }
      await page.keyboard.press("ArrowDown");
      assert(page.url().endsWith("#line-4"));
      assert.equal(await mark.count(), 0);
      assert.equal(await page.textContent("#source-text"), lines.join("\n"));
      if (!plain) {
        await page.evaluate(() => { location.hash = "#line-1"; });
        await page.locator("#line-1 a:focus").waitFor();
        await page.keyboard.press("ArrowDown");
        assert(await page.locator("#line-2 a[aria-current]:focus").count());
        assert(await page.evaluate(() => {
          const color = (id) => getComputedStyle(document.getElementById(id)).backgroundColor;
          return color("line-2") !== color("line-1") && color("line-1") === color("line-3");
        }));
      }
      assert.deepEqual(errors, []);
    });
  }
}
