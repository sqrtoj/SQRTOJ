import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

// Run ./make_style.sh first. Exercise the same cascade as the server-rendered lists.
const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");
const styles = ["style.css", "pages/submission.css", "pages/contest.css"].map(resource);

for (const engine of [chromium, firefox]) {
  test(`practice scores wrap only between numbers in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${styles[0]}${resource("pages/problem.css")}</style>
      <main id="content"><div id="content-body"><form id="filter-form"></form>
        <table id="problem-table" class="table" data-practice><tbody>
          ${["100/<wbr>100", "123456789,987/<wbr>1234567890,125"].map((score, i) => `<tr>
            <td class="solved"><a class="attempt-report" href="#"><strong>WA</strong>
              <span class="attempt-score${i ? " wide-score" : ""}">${score}</span></a></td>
            <td class="problem-name"><a href="#">Đường đi ngắn nhất</a></td>
            <td class="points">20</td><td class="editorial"></td>
            <td class="save-column"><button class="bookmark btn-ghost">+</button></td>
          </tr>`).join("")}
        </tbody></table>
      </div></main>`);
    for (const [width, zoom] of [[1440, 100], [820, 100], [390, 100], [320, 100], [390, 200]]) {
      await page.setViewportSize({ width, height: 844 });
      await page.evaluate((zoom) => { document.documentElement.style.fontSize = zoom + "%"; }, zoom);
      const lines = await page.locator(".attempt-score").evaluateAll((scores) => scores.flatMap((score) =>
        [...score.childNodes].filter((part) => part.nodeType === Node.TEXT_NODE).map((part) => {
          const range = document.createRange();
          range.selectNodeContents(part);
          return range.getClientRects().length;
        })));
      assert.deepEqual(lines, [1, 1, 1, 1], `whole numeric parts at ${width}px, ${zoom}%`);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
  });

  test(`navigation and account menus fit enlarged text in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 320, height: 844 } });
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const fits = (panel) => panel.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      return rect.left >= 0 && rect.right <= document.documentElement.clientWidth &&
        rect.width >= 44 && el.scrollWidth <= el.clientWidth;
    });
    for (const guest of [true, false]) {
      await page.setViewportSize({ width: 320, height: 844 });
      const account = guest
        ? '<a href="#">Đăng nhập</a><a class="anon-signup" href="#">Đăng ký</a>'
        : `<button id="user-menu-toggle" aria-expanded="false" aria-controls="user-menu">Q</button>
           <ul id="user-menu">${'<li><a href="#">Bài nộp của tôi</a></li>'.repeat(8)}
           <li><label class="density-picker"><span>Mật độ hiển thị</span><select id="compact-toggle">
           <option>Siêu gọn</option></select></label></li></ul>`;
      await page.setContent(`<!doctype html><style>${styles[0]}</style>
        <nav id="navigation"><div id="nav-container">
          <a class="site-brand" href="#">OJ</a>
          <details id="nav-directory"><summary>Menu</summary>
            <div class="nav-pages">
              <ul id="nav-list"><li><a href="#">Tests</a></li><li><a href="#">Submissions</a></li></ul>
              <button id="navicon" aria-controls="nav-more" aria-expanded="false" hidden>☰</button>
              <ul id="nav-more" hidden>${guest ? '<li class="mobile-signup"><a href="#">Đăng ký</a></li>' : ''}</ul>
            </div>
            <div id="user-links"><button id="theme-toggle"></button>
              <form id="set_language"><button type="submit">${guest ? '<span class="language-code">EN</span>' : 'EN'}</button></form>${account}
            </div>
          </details>
        </div></nav>
        <script>${resource("libs/jquery-3.4.1.min.js")}</script><script>${resource("common.js")}</script>`);
      await page.locator(".nav-ready").waitFor();
      for (const zoom of [125, 140, 200]) {
        await page.evaluate((zoom) => { document.documentElement.style.fontSize = zoom + "%"; }, zoom);
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        assert(await fits(page.locator(".nav-pages")), `visible links at ${zoom}%`);
      }
      for (const id of guest ? ["navicon"] : ["navicon", "user-menu-toggle"]) {
        const button = page.locator("#" + id);
        const panel = page.locator("#" + await button.getAttribute("aria-controls"));
        assert(await fits(button), id);
        await button.click({ trial: true, timeout: 2000 });
        await button.press("Enter");
        assert(await fits(panel), await panel.getAttribute("id"));
        await page.keyboard.press("Tab");
        assert(await panel.evaluate((el) => el.contains(document.activeElement)));
        await page.keyboard.press("Escape");
        assert(await button.evaluate((el) => document.activeElement === el));
        assert(await panel.isHidden());
      }
      if (guest) {
        await page.setViewportSize({ width: 601, height: 844 });
        await page.locator("#navicon").press("Enter");
        assert.equal(await page.getByRole("link", { name: "Đăng ký" }).count(), 1);
      } else {
        await page.setViewportSize({ width: 320, height: 360 });
        await page.locator("#user-menu-toggle").press("Enter");
        for (const key of [...Array(9).fill("Tab"), ...Array(8).fill("Shift+Tab")]) {
          await page.keyboard.press(key);
          assert(await page.locator("#user-menu").evaluate((menu) => {
            const box = menu.getBoundingClientRect();
            const item = document.activeElement.getBoundingClientRect();
            return menu.contains(document.activeElement) && item.top >= box.top && item.bottom <= box.bottom;
          }), "the entire focused action is visible");
        }
      }
    }
    assert.deepEqual(errors, []);
  });

  test(`native navigation fits double text size in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ javaScriptEnabled: false, viewport: { width: 320, height: 560 } });
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${styles[0]}html { font-size: 200%; }</style>
      <nav id="navigation"><div id="nav-container">
        <a class="site-brand" href="#">OJ</a>
        <details id="nav-directory"><summary>Trình đơn điều hướng</summary><a href="#">Bài tập</a></details>
      </div></nav>`);
    for (const open of [false, true]) {
      if (open) await page.locator("summary").press("Enter");
      const nav = await page.locator("nav").boundingBox();
      const summary = await page.locator("summary").boundingBox();
      assert(summary.y >= nav.y && summary.y + summary.height <= nav.y + nav.height);
    }
  });

  test(`list filters reflow on the first frame in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><main id="content">
      <div class="submission-toolbar">
        <form class="submission-filters">
          <div class="submission-lookup">
            <input type="search"><input type="search"><button>Go</button>
          </div>
        </form>
      </div>
      <form class="contest-filter-bar">
        <label class="search-input"><input type="search" placeholder="Contest name or code"></label>
        <label class="private-filter"><input type="checkbox">Hide private contests</label>
        <div class="contest-filter-actions">
          <button>Search</button><a class="button btn-secondary" href="/">Reset</a>
        </div>
      </form>
    </main>`);
    for (const content of styles) await page.addStyleTag({ content });

    const lookup = page.locator(".submission-lookup");
    assert.equal(await lookup.evaluate((field) => getComputedStyle(field).minWidth), "320px");
    await page.evaluate(() => {
      window.widths = [];
      addEventListener("resize", () => {
        // A stable scrollbar gutter can reserve inline space even on a short page.
        const root = document.documentElement;
        window.widths.push([innerWidth, root.offsetWidth, root.scrollWidth]);
      });
    });
    for (const width of [320, 390]) {
      await page.setViewportSize({ width, height: 844 });
      await page.waitForFunction((width) => window.widths.some(([size]) => size === width), width);
      const input = await page.locator(".search-input input").boundingBox();
      const checkbox = await page.locator(".private-filter").boundingBox();
      const search = await page.getByRole("button", { name: "Search" }).boundingBox();
      const reset = await page.getByRole("link", { name: "Reset" }).boundingBox();
      assert(input.y + input.height <= checkbox.y);
      assert.equal(search.y, reset.y);
      assert(input.width >= 280);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForFunction(() => window.widths.at(-1)?.[0] === 1440);
    for (const [viewport, available, content] of await page.evaluate(() => window.widths)) {
      assert(available <= viewport, "the root fits the viewport");
      assert.equal(content, available, `filter width during resize at ${viewport}px`);
    }
  });

  test(`contest sections stay readable without scripting in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ javaScriptEnabled: false });
    await page.route("**/*", (route) => route.abort());
    const labels = ["Thông tin", "Xếp hạng", "Bài nộp", "Xếp hạng chính thức", "Thống kê"];
    await page.setContent(`<!doctype html><style>${styles[0]}</style>
      <main id="content"><div class="tabs section-tabs">
        <h1>SQRT Weekly Round 42</h1>
        <ul>${labels.map((text) => `<li class="tab"><a href="#test">${text}</a></li>`).join("")}</ul>
        <div class="contest-tab-actions"><form><button>Thi ảo</button></form></div>
      </div></main>`);
    for (const width of [320, 390, 768, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      const tabs = page.locator(".section-tabs ul");
      assert(await tabs.evaluate((el) => el.scrollWidth === el.clientWidth));
      for (const link of await tabs.getByRole("link").all()) {
        const box = await link.boundingBox();
        assert(box.x >= 0 && box.x + box.width <= width && box.height >= 44);
      }
      const tabHeight = await tabs.evaluate((el) => el.offsetHeight);
      assert(tabHeight <= (width === 1440 ? 44 : 88), `tab height ${tabHeight}px at ${width}px`);
    }
    await page.setViewportSize({ width: 320, height: 844 });
    await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
    for (const link of await page.getByRole("link").all()) {
      assert(await link.evaluate((el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth));
    }
  });

  test(`contest reports stay reachable on resize and Escape in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setContent(`<!doctype html><style>${styles[0]}</style>
      <script>${resource("libs/jquery-3.4.1.min.js")}</script><script>${resource("common.js")}</script>
      <main><div class="tabs section-tabs round-nav">
        <h1>Round 42</h1><div class="contest-tab-actions"><button>Join</button></div>
        <ul>
          <li class="tab"><a href="#info">Info</a></li>
          <li class="tab"><a href="#rank">Rankings</a></li>
          <li class="tab"><a href="#submissions">Submissions</a></li>
          <li class="tab round-reports">
            <details class="section-tools" data-open-when="(min-width: 62rem)">
              <summary>Statistics</summary><div><a href="#official">Official Rankings</a>
                <a href="#stats" aria-current="page">Statistics</a></div>
              <script>setupResponsiveDisclosure(document.currentScript.parentElement, {pinned: true});</script>
            </details>
          </li>
        </ul>
      </div></main>`);
    const trigger = page.locator("summary");
    const focused = (selector) => page.waitForFunction((s) => document.activeElement.matches(s), selector, { timeout: 3000 });
    await trigger.press("Enter");
    await page.keyboard.press("Tab");
    await focused('a[href="#official"]');
    await page.keyboard.press("Escape");
    await focused("summary");
    assert(await page.locator("details a").first().isHidden());
    await trigger.press("Space");
    await page.keyboard.press("Tab");
    await page.setViewportSize({ width: 1440, height: 900 });
    await focused("a[aria-current]");
    assert(await trigger.isHidden());
    await page.keyboard.press("Escape");
    await page.locator("h1").click();
    assert(await page.locator("details a").first().isVisible());
    await page.locator("a[aria-current]").focus();
    await page.setViewportSize({ width: 320, height: 844 });
    await focused("summary");
    assert(await page.locator("details a").first().isHidden());
    assert.deepEqual(errors, []);
  });

  test(`delayed clipboard replies respect the latest source or line choice in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.clock.install();
    await page.setContent(`<!doctype html>
      <button data-copy-link="#line-1" data-copy-status="feedback">Link</button>
      <button data-copy-target="#source" data-copy-status="feedback">Source</button>
      <span role="status" id="feedback"></span><pre id="source">  print(1)\n</pre>
      <script>
        window.writes = [];
        Object.defineProperty(navigator, "clipboard", { value: { async writeText(text) {
          if (window.pending) return new Promise((resolve, reject) => { Object.assign(window, { resolve, reject }); });
          if (window.denied) throw new Error("denied");
          writes.push(text);
        }}});
        document.execCommand = () => {
          if (window.denied) return false;
          writes.push(document.activeElement.value);
          return true;
        };
      </script>
      <script data-copy="Copy" data-done="Copied" data-failed="Failed">${resource("copy-code.js")}</script>`);
    const link = page.getByRole("button", { name: "Link" });
    const source = page.getByRole("button", { name: "Source" });
    const feedback = page.getByRole("status");
    const delay = async (button) => {
      await page.evaluate(() => { window.pending = true; });
      await button.press("Enter");
      await page.evaluate(() => { window.pending = false; });
    };
    await delay(link);
    await source.press("Enter");
    await page.evaluate(() => window.reject());
    assert.deepEqual(await page.evaluate(() => window.writes), ["  print(1)\n"]);
    assert.equal(await feedback.innerText(), "Copied");
    await page.clock.fastForward(700);
    await page.evaluate(() => { window.denied = true; });
    await link.press("Space");
    await page.clock.fastForward(1300);
    assert.equal(await feedback.innerText(), "Failed");
    await page.evaluate(() => { window.denied = false; });
    await source.press("Enter");
    assert.equal(await page.locator(".copy-failed").count(), 0);
    await page.clock.fastForward(2000);
    assert.equal(await feedback.innerText(), "");
    await delay(link);
    await link.evaluate((button) => { button.dataset.copyLink = "#line-2"; });
    await source.focus();
    await page.evaluate(() => window.reject());
    assert.deepEqual(await page.evaluate(() => window.writes), ["  print(1)\n", "  print(1)\n"]);
    assert(await source.evaluate((button) => button === document.activeElement));
    assert.equal(await feedback.innerText(), "");

    await delay(source);
    await source.press("Enter");
    await page.evaluate(() => window.reject());
    assert.equal(await page.evaluate(() => window.writes.length), 3);
    await delay(source);
    assert.equal(await feedback.innerText(), "");
    await page.evaluate(() => { window.denied = true; });
    await link.press("Enter");
    await page.evaluate(() => window.resolve());
    await page.clock.fastForward(3000);
    assert.equal(await feedback.innerText(), "Failed");
    await page.clock.fastForward(1100);
    assert.equal(await feedback.innerText(), "");

    await page.evaluate(() => { window.denied = false; });
    await delay(source);
    await page.locator("#source").evaluate((el) => el.replaceWith(el.cloneNode(true)));
    await page.evaluate(() => window.reject());
    assert.equal(await page.evaluate(() => window.writes.length), 3);
    await delay(link);
    await link.evaluate((el) => el.remove());
    await page.evaluate(() => window.reject());
    assert.equal(await page.evaluate(() => window.writes.length), 3);
    assert.equal(await feedback.innerText(), "");
  });

  test(`copy and wrap preserve the sample and its reading position in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${styles[0]}</style>
      <main id="content" class="content-description" style="min-height:120vh">
        <pre><code><b>def</b> check(process_output, judge_output, **kwargs):\n    return "${"x".repeat(72)}"\n</code></pre>
        <pre><code>1 2 3</code></pre>
      </main>
      <script>
        Object.defineProperty(navigator, "clipboard", { value: { async writeText(text) {
          if (window.outcome !== "ok") throw new Error("denied");
          window.copied = text;
        }}});
        document.execCommand = (command) => {
          window.fallbackHeight = document.documentElement.scrollHeight;
          if (command !== "copy" || window.outcome !== "fallback") return false;
          window.copied = document.activeElement.value;
          return true;
        };
      </script>
      <script>${resource("scroll-regions.js")}</script>
      <script data-samples data-copy="Sao chép" data-done="Đã sao chép!" data-failed="Không sao chép được"
              data-wrap="Ngắt dòng">${resource("copy-code.js")}</script>`);
    const sample = page.locator(".copy-clipboard").first();
    const code = sample.locator("pre");
    const copy = sample.locator(".btn-clipboard");
    const wrap = sample.getByRole("button", { name: "Ngắt dòng" });
    const source = await code.textContent();
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      await page.waitForSelector("pre[tabindex='0']");
      await code.evaluate((el) => { el.scrollLeft = el.scrollWidth; });
      const geometry = () => code.evaluate((el) => [el.clientWidth, el.scrollLeft, el.offsetTop, el.offsetHeight]);
      const before = await geometry();
      assert(before[0] >= (await sample.boundingBox()).width - 2);
      assert.equal(await wrap.evaluate((el) => el.offsetLeft), await code.evaluate((el) => el.offsetLeft));
      for (const outcome of ["ok", "denied", "fallback"]) {
        await page.evaluate((value) => {
          window.outcome = value;
          window.copied = null;
        }, outcome);
        await copy.press("Enter");
        assert.equal(await copy.innerText(), outcome === "denied" ? "Không sao chép được" : "Đã sao chép!");
        assert.equal(await page.evaluate(() => window.copied), outcome === "denied" ? null : source);
        if (outcome !== "ok") {
          assert(await page.evaluate(() => window.fallbackHeight === document.documentElement.scrollHeight));
        }
        assert.deepEqual(await geometry(), before);
        assert(await copy.evaluate((el) => el === document.activeElement));
      }
      await wrap.press("Space");
      await page.waitForFunction(() => document.querySelector("pre").tabIndex === -1);
      assert(await code.evaluate((el) => el.clientWidth === el.scrollWidth));
      assert.equal(await wrap.getAttribute("aria-pressed"), "true");
      assert.equal(await code.textContent(), source);
      await wrap.press("Space");
      await page.waitForSelector("pre[tabindex='0']");
      assert.equal(await wrap.getAttribute("aria-pressed"), "false");
      assert.equal(await page.getByRole("button", { name: "Ngắt dòng" }).count(), 1);
      assert.equal(await page.locator("pre").last().textContent(), "1 2 3");
    }
  });
}
