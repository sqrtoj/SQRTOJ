import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");

for (const engine of [chromium, firefox]) {
  test(`problem navigation keeps the share button stable and the link clean in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    const url = "http://practice.test/problem/sq51";
    await page.route("**/*", (route) => {
      if (route.request().resourceType() !== "document") return route.abort();
      return route.fulfill({ contentType: "text/html; charset=utf-8", body: `<!doctype html><html lang="vi">
        <style>${resource("style.css")}${resource("pages/problem.css")}</style>
        <main id="content"><nav class="problem-navigation">
          <a class="problem-return" href="/problems/">← Kết quả tìm kiếm</a>
          <div class="problem-neighbours">
            <a rel="prev" href="/problem/sq50">‹<code>${"a".repeat(32)}</code></a>
            <span class="problem-position"><strong>51</strong> / 55</span>
            <a rel="next" href="/problem/sq52"><code>${"b".repeat(32)}</code>›</a>
          </div>
          <button hidden data-copy-link="/problem/sq51" data-copy-status="problem-copy-status">↗</button>
          <span class="link-copy-status" role="status" id="problem-copy-status"></span>
        </nav><h1>Truy vấn tổng đoạn</h1></main>
        <script data-done="Đã sao chép!" data-failed="Không sao chép được">${resource("copy-code.js")}</script>
      </html>` });
    });
    await page.goto(url + "?list=51&search=private&order=code");
    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", { value: { async writeText(text) {
        if (window.denied) throw new Error("denied");
        window.copied = text;
      } } });
      document.execCommand = () => false;
    });
    const layout = () => page.locator("nav a, nav button, h1").evaluateAll((elements) =>
      elements.map((element) => element.getBoundingClientRect().toJSON()));
    for (const [width, size] of [[320, 100], [390, 100], [390, 200], [820, 100], [1440, 100]]) {
      await page.setViewportSize({ width, height: 844 });
      await page.evaluate((scale) => { document.documentElement.style.fontSize = scale + "%"; }, size);
      const initial = await layout();
      assert.equal(initial[1].y, initial[2].y);
      for (const control of initial.slice(0, 4)) {
        assert(control.width >= 44 && control.height >= 44 && control.x >= 0 && control.right <= width);
      }
      for (const denied of [false, true]) {
        await page.evaluate((value) => { window.denied = value; }, denied);
        await page.locator("nav button").press("Enter");
        assert.equal(await page.getByRole("status").innerText(), denied ? "Không sao chép được" : "Đã sao chép!");
        assert.equal(await page.evaluate(() => window.copied), url);
        assert.deepEqual(await layout(), initial);
      }
    }
  });

  test(`problem filters and results fit enlarged type in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/problem.css")}
      html { font-size: 200% }</style>
      <main id="content-body"><form id="filter-form">
        <div class="query-bar"><label class="search-input"><input type="search"></label>
          <button>Search</button><button name="random"><span>Random</span></button></div>
        <div class="practice-progress"><button>All</button><button>Unsolved</button>
          <button>In progress</button><button>Solved</button></div>
        <details class="problem-filters"><summary>Filters and sorting</summary>
          <div class="filter-fields"><label>Category<select><option>All</option></select></label>
            <div class="point-bounds"><label>Min points<input type="number"></label>
              <label>Max points<input type="number"></label></div>
            <label>Sort by<select><option>Editorial · Ascending</option></select></label></div>
        </details><span class="problem-results">120 problems</span></form>
        <table id="problem-table" class="table">
          <thead><tr><th class="solved"><a href="#"><span>Status</span></a></th>
            <th class="problem-name"><a href="#">Problem</a> <a href="#">ID</a></th>
            <th class="points"><a href="#">Points</a></th><th class="ac-rate">AC rate</th>
            <th class="users">Solved by</th><th class="editorial"><a href="#"><span>Editorial</span></a></th>
          </tr></thead><tbody><tr><td class="solved"><a href="#">✓</a></td>
            <td class="problem-name"><a href="#">Prefix sums<span class="problem-meta">prefixsum</span></a></td>
            <td class="points">100 <span class="compact-acceptance">50% AC</span></td>
            <td class="ac-rate">50%</td><td class="users">60</td><td class="editorial"><a href="#">E</a></td>
          </tr></tbody></table></main>`);
    for (const width of [820, 390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      for (const open of [true, false]) {
        await page.locator("summary").press("Enter");
        assert.equal(await page.locator("select").first().isVisible(), open);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
        for (const selector of ["td.problem-name a", "td.points", "td.editorial a", "summary"]) {
          const box = await page.locator(selector).boundingBox();
          assert(box.width > 0 && box.x >= 0 && box.x + box.width <= width, selector);
        }
      }
    }
  });

  test(`plain problem search exposes a reachable clear action in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/problem.css")}</style>
      <main id="content-body"><form id="filter-form" action="/problems/" method="post">
        <div class="query-bar"><label class="search-input"><input type="search" name="search" value="range"></label>
          <button type="submit">Search</button>
          <button type="submit" name="remove" value="search" class="btn-ghost search-clear"
                  aria-label="Clear search" title="Clear search">×</button>
        </div><span class="problem-results" role="status" aria-live="polite">Problems (2)</span>
        <table id="problem-table" aria-labelledby="problem-table-caption"><caption id="problem-table-caption"
          class="visually-hidden">Problems (2)</caption><tbody><tr><td>Range sums</td></tr></tbody></table>
      </form></main>`);
    const clear = page.getByRole("button", { name: "Clear search", exact: true });
    assert(await clear.isVisible());
    const box = await clear.boundingBox();
    assert(box.width >= 44 && box.height >= 44 && box.x >= 0 && box.x + box.width <= 390);
    assert.equal(await page.locator(".problem-results").getAttribute("aria-live"), "polite");
    assert.equal(await page.locator("#problem-table").getAttribute("aria-labelledby"), "problem-table-caption");
  });

  test(`sample pairs preserve the original text and editor split in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.route("**/*", (route) => route.abort());
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/solution.css")}</style>
      <header style="position: fixed; top: 0; height: var(--nav-height)">Navigation</header>
      <div class="solution-title"><h1>Range sums</h1><code>prefixsum</code>
        <a class="button btn-ghost sample-jump" href="#examples-prefixsum" data-jump-samples>Examples</a>
      </div>
      <div class="solution-workspace">
        <details class="solution-statement" data-open-when="(min-width: 64rem)" open>
          <summary>Statement</summary><div class="content-description">
            <p>Calculate the sum of the requested ranges.</p>
            <h2 class="example-section">Examples</h2>
            <h3 class="example-title">Example 1</h3>
            <div class="sample-pair">
              <div data-sample="input">
                <div class="sample-actions"><h2 id="examples-prefixsum" tabindex="-1">Sample input #1</h2></div>
                <pre><code>  3\n 1  2 </code></pre>
              </div>
              <div data-sample="output">
                <div class="sample-actions"><h2>Sample output #1</h2></div>
                <pre><code>3</code></pre>
              </div>
            </div>
          </div>
        </details>
        <span tabindex="0" class="statement-splitter" role="separator"
            aria-valuemin="30" aria-valuemax="60" aria-valuenow="40" hidden></span>
        <form class="solution-form"><textarea>keep</textarea></form>
      </div>
      <aside class="comment-display"><pre><code>unrelated</code></pre></aside>`);
    const groups = page.locator(".sample-pair");
    const jump = page.locator("[data-jump-samples]");
    assert(await jump.isVisible());
    const workspace = page.locator(".solution-workspace");
    const startY = (await workspace.boundingBox()).y;
    const firstSample = (await groups.boundingBox()).y;
    await page.evaluate((script) => {
      const copy = document.createElement("script");
      Object.assign(copy.dataset, {
        samples: "", copy: "Copy", wrap: "Wrap", done: "Copied", failed: "Error", input: "Input", output: "Output",
      });
      copy.textContent = script;
      document.body.append(copy);
    }, resource("copy-code.js"));
    assert.equal((await workspace.boundingBox()).y, startY);
    assert.equal((await groups.boundingBox()).y, firstSample);
    assert.equal(await groups.locator("code").first().textContent(), "  3\n 1  2 ");
    assert.equal(await groups.locator(".btn-clipboard").count(), 2);
    assert(await groups.getByRole("button", { name: "Copy · Input", exact: true }).isVisible());
    assert(await groups.getByRole("button", { name: "Copy · Output", exact: true }).isVisible());
    assert.equal(await page.locator("aside .sample-pair").count(), 0);
    await page.addScriptTag({ content: resource("solution-form.js") });
    await page.evaluate(() => {
      window.fits = 0;
      setupStatementSplit(document.querySelector("details"), () => window.fits++);
    });
    const divider = page.getByRole("separator");
    const value = () => divider.getAttribute("aria-valuenow").then(Number);
    const width = () => page.locator(".solution-form").boundingBox().then((r) => r.width);
    const start = await width();
    await divider.press("ArrowRight");
    assert(await width() < start);
    await divider.press("End");
    assert.equal(await value(), 60);
    const samples = groups.first().locator("pre");
    assert.equal((await samples.first().boundingBox()).y, (await samples.last().boundingBox()).y);
    await divider.press("Home");
    assert.equal(await value(), 30);
    await divider.press("Enter");
    assert.equal(await width(), start);
    const grip = await divider.boundingBox();
    await page.mouse.move(grip.x + grip.width / 2, grip.y + 40);
    await page.mouse.down();
    await page.mouse.move(grip.x + 120, grip.y + 40);
    await page.mouse.up();
    assert(await value() > 40);
    assert(await page.evaluate(() => window.fits > 0));
    // Leave enough room for both the outer page and the pane to scroll to the fragment.
    await page.addStyleTag({ content: `
      .solution-title { padding-top: 12rem; }
      .example-section { margin-top: 60rem !important; }
      .content-description::after, body::after { content: ""; display: block; height: 60rem; }
    ` });
    const checkPosition = async () => {
      const header = await page.locator("header").boundingBox();
      const summary = await page.locator("summary").boundingBox();
      const section = await page.locator(".example-section").boundingBox();
      const number = await page.locator(".example-title").boundingBox();
      assert(summary.y >= header.y + header.height, "statement toggle behind the navbar");
      assert(section.y >= summary.y + summary.height, "example section clipped by the pane");
      assert(number.y >= section.y + section.height - 1, "example number overlaps the section title");
      assert(await page.locator(".content-description").evaluate((pane) => pane.scrollTop > 0));
    };
    await jump.press("Enter");
    await checkPosition();
    await page.locator("summary").click();
    assert(await divider.isHidden());
    await page.setViewportSize({ width: 390, height: 844 });
    await jump.press("Enter");
    await page.waitForURL("**#examples-prefixsum", { timeout: 2500 });
    assert(await page.locator("details").evaluate((el) => el.open));
    assert(await groups.first().locator("h2").first().evaluate((el) => el === document.activeElement));
    await checkPosition();
    assert((await samples.first().boundingBox()).y < (await samples.last().boundingBox()).y);
    await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
    await jump.press("Enter");
    await checkPosition();
    assert(await divider.isHidden());
    assert.equal(await page.locator("textarea").inputValue(), "keep");
    assert.deepEqual(errors, []);
  });

  test(`a booklet keeps each example's data and keyboard target in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => route.abort());
    const data = "  12\t7\n< & >\n" + "123456789".repeat(50) + "\n\n";
    await page.setContent(`<!doctype html>
      <style>${resource("style.css")}${resource("pages/contest.css")}</style>
      <main class="contest-booklet">
        ${["a", "b"].map((task) => `<article id="task-${task}">
          <a href="#case-${task}-1" class="button sample-jump">Examples</a>
          <div class="content-description">
            ${[1, 2].map((id) => `<div class="sample-pair" data-example="${id}">
              <div data-sample="input">
                <div class="sample-actions"><h3 tabindex="-1" id="case-${task}-${id}">Input</h3></div>
                <pre><code>${id === 2 ? data.replace("&", "&amp;").replace("<", "&lt;") : "4"}</code></pre>
              </div>
              <div data-sample="output"><div class="sample-actions"><h3>Output</h3></div><pre>6</pre></div>
            </div><div class="sample-navigation"><a href="#case-${task}-${3 - id}">Switch</a></div>`).join("")}
          </div>
        </article>`).join("")}
      </main>
      <script>
        Object.defineProperty(navigator, "clipboard", { value: { async writeText(text) {
          if (window.denied) throw new Error("denied");
          window.copied = text;
        }}});
        document.execCommand = () => false;
      </script>
      <script>${resource("scroll-regions.js")}</script>
      <script data-samples data-copy="Copy" data-done="Copied" data-failed="Copy failed"
              data-input="Input" data-output="Output" data-wrap="Wrap">${resource("copy-code.js")}</script>`);
    const task = page.locator("#task-b");
    const control = (name) => page.getByRole("button", { name, exact: true });
    await task.locator(".sample-jump").press("Enter");
    await task.locator(".sample-navigation a").first().press("Enter");
    assert(await page.locator("#case-b-2:focus").isVisible());
    await page.keyboard.press("Tab");
    const wrap = control("Wrap · Input 2 · b");
    assert(await wrap.evaluate((el) => el === document.activeElement));
    await wrap.press("Space");
    const input = task.locator('[data-example="2"] [data-sample="input"] pre');
    await page.waitForFunction(() => document.querySelector("#task-b [data-example='2'] pre").tabIndex === -1);
    assert.equal(await input.textContent(), data);
    const before = await input.boundingBox();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    assert.equal(await page.evaluate(() => window.copied), data);
    assert(await control("Copied · Input 2 · b").isVisible());
    await page.evaluate(() => { window.denied = true; });
    await page.keyboard.press("Enter");
    assert(await control("Copy failed · Input 2 · b").evaluate((el) => el === document.activeElement));
    assert.deepEqual(await input.boundingBox(), before);
    assert(await control("Copy · Output 2 · a").isVisible());
    await task.locator(".sample-navigation a").last().press("Enter");
    assert(await page.locator("#case-b-1:focus").isVisible());
    await page.emulateMedia({ media: "print" });
    assert.equal(await page.locator("button:visible, a:visible").count(), 0);
    assert.equal(await input.textContent(), data);
    assert.deepEqual(errors, []);
  });

  test(`profiles keep visible sort links, school names and scores in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ javaScriptEnabled: false });
    await page.route("**/*", (route) => route.abort());
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/users.css")}</style>
      <main id="content-body">
        <div class="member-list"><div class="h-scrollable-table" data-rankings>
          <table class="users-table table">
            <thead><tr role="row">
              <th class="rank"><span>Rank</span><span class="rank-symbol" aria-hidden="true">#</span></th>
              <th class="username">Thành viên</th><th class="member-details">Name and organization</th>
              <th class="rating-column"><a href="#rating">Rating ▾</a></th>
              <th class="points"><a href="#points">Điểm</a></th>
              <th class="problems"><a href="#solved">Đã giải</a></th>
            </tr></thead>
            <tbody><tr role="row" id="user-solver">
              <td class="rank-cell">12</td><td class="user-name"><a class="user-link" href="#profile">solver</a></td>
              <td class="member-details"><div><span>Nguyễn Thị Phương Anh</span><a href="#team">Trường Chuyên BCC</a></div></td>
              <td class="rating-column rating-cell">1920</td><td class="user-points">723.25</td>
              <td class="user-problems">145</td>
            </tr></tbody>
          </table>
        </div></div>
      </main>`);
    for (const width of [320, 390, 820, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      for (const zoom of [100, 200]) {
        await page.evaluate((size) => { document.documentElement.style.fontSize = size + "%"; }, zoom);
        const table = page.locator(".users-table");
        assert.equal(await table.getByRole("columnheader").count(), 6);
        assert.equal(await table.getByRole("cell").count(), 6);
        const links = await table.getByRole("link").all();
        assert.equal(links.length, 5);
        for (const link of links) {
          const box = await link.boundingBox();
          assert(box.width >= 44 && box.height >= 44 && box.x >= 0 && box.x + box.width <= width);
        }
        assert(await page.locator("[data-rankings]").evaluate((el) => el.scrollWidth <= el.clientWidth));
        if (width === 390 && zoom === 100) {
          const row = page.locator("tbody tr");
          const name = await row.locator(".user-link").boundingBox();
          const solved = await row.locator(".user-problems").boundingBox();
          assert(solved.y >= name.y && solved.y + solved.height <= name.y + name.height);
          assert((await row.boundingBox()).height < 110);
        }
      }
    }
  });

  test(`an empty profile does not initialise missing activity controls in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setContent("<!doctype html><main><h1>No submissions yet</h1></main>");
    await page.addScriptTag({ content: resource("user_profile.js") });
    await page.evaluate(() => initSubmissionActivity({}, { today: [2026, 12, 29], min_year: 2026 }));
    assert.deepEqual(errors, []);
  });
}
