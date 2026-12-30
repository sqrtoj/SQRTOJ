import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");
const fixture = `<!doctype html><html lang="vi"><meta charset="utf-8"><style>${resource("resolver-screen.css")}</style>
  <header><nav>Contest</nav></header>
  <main id="resolver" data-url="/data/" data-changed="Changed" data-offline="Offline"
        data-play="Play" data-playing="Pause" data-final="Final" data-pending="Frozen"
        data-rank="Rank" data-last="Last result" data-first="First solve" data-failed-cell="Incorrect">
    <div class="resolver-title">
      <h1>Vòng loại Olympic Tin học</h1>
      <span id="freeze" hidden>Frozen <span id="freeze-time"></span></span>
    </div>
    <div class="presentation" hidden>
      <div class="cue"><span id="stage">Opened</span><strong id="counter"></strong>
        <div id="up-next"><strong></strong></div><span id="last-result"></span></div>
      <div class="controls">
        <select id="speed"><option value="750">4×</option></select>
        <button id="restart"></button><button id="previous"></button>
        <button id="auto"><span></span></button><button id="next">Mở kết quả</button>
      </div>
      <progress max="1" value="0"></progress>
    </div>
    <div class="message"><span id="status" tabindex="-1"></span>
      <button id="retry" hidden>Retry</button><a id="reload" href="/">Reload</a>
      <a id="final-rankings" class="resolver-exit" href="/ranking" hidden>View final rankings</a></div>
    <div class="scores" hidden><table>
      <thead><tr><th class="place">#</th><th class="participant">Name</th><th>Score</th><th>Time</th></tr></thead>
      <tbody></tbody>
    </table></div>
    <ul class="legend" hidden><li id="frozen-legend"><strong id="remaining"></strong></li></ul>
  </main><script src="/resolver.js"></script></html>`;

function standing(points, penalty, ...cells) {
  return { points, penalty, tie: penalty, cells: cells.concat(Array(12 - cells.length).fill(null)) };
}

const pending = { pending: true, points: 0 };
const solved = { points: 1, time: 5400, tries: 1, first: true };
const earlier = { points: 1, time: 3600, tries: 3, first: true };
const failed = { points: 0, tries: 2, first: false };
const initial = {
  format: "icpc", freezeMinutes: 60, precision: 0,
  problems: Array.from("ABCDEFGHIJKL", (label) => ({ label, points: 1 })),
  rows: [
    { name: "One", rating: "rate-none", standing: standing(1, 100, pending, earlier), steps: [[0]] },
    { name: "Two", rating: "rate-none", standing: standing(0, 0, pending, pending), steps: [[0], [1]] },
  ],
};
const results = [
  { ...standing(1, 100, failed, earlier), order: 1 },
  { ...standing(1, 90, solved, failed), order: 0, intermediate: [{ points: 1, penalty: 90, tie: 90 }] },
];

async function openResolver(t, engine, response) {
  const browser = await engine.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html", body: fixture });
    if (url.pathname === "/resolver.js") {
      return route.fulfill({ contentType: "application/javascript", body: resource("resolver.js") });
    }
    if (url.pathname === "/data/") return route.fulfill({ json: response(url, request) });
    return route.abort();
  });
  await page.goto("http://resolver.test/");
  await page.locator(".next-cell").waitFor();
  return page;
}

for (const engine of [chromium, firefox]) {
  test(`resolve one frozen task, re-rank, retry and undo in ${engine.name()}`, async (t) => {
    const requests = [];
    let changed = false;
    const page = await openResolver(t, engine, (url, request) => {
      requests.push(request.method() + url.search);
      if (!url.searchParams.has("reveal")) return initial;
      return { ...initial, freezeMinutes: changed ? 30 : 60, results };
    });
    const cue = page.locator("#up-next strong");
    const recent = page.locator("#last-result");
    const next = page.locator("#next");
    const waitForCount = (n) => page.waitForFunction((count) =>
      document.querySelectorAll("td.pending").length === count, n);
    await waitForCount(3);
    assert.deepEqual(requests, ["GET?view=standings"]);
    assert.equal(await page.locator("#freeze-time").innerText(), "60");
    assert.equal(await cue.innerText(), "Two · A");
    assert.equal(await page.locator(".scores").evaluate((node) => node.scrollWidth <= node.clientWidth), true);
    await page.context().setOffline(true);
    await next.press("Enter");
    await page.locator("#retry:focus").waitFor();
    assert.equal(await page.locator("#status").innerText(), "Offline");
    await page.context().setOffline(false);
    await page.keyboard.press("Enter");
    await waitForCount(2);
    assert.equal(await page.locator("tbody tr:first-child th").innerText(), "Two");
    assert.equal(await cue.innerText(), "One · A");
    assert.match(await recent.innerText(), /Two · A · First solve/);
    assert.equal(await recent.locator(".movement").innerText(), "#2 → #1");
    await page.keyboard.press("ArrowLeft");
    await waitForCount(3);
    assert.equal(await cue.innerText(), "Two · A");
    assert.equal(await recent.innerText(), "");
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
      assert.equal((await next.boundingBox()).height, 44);
    }
    await next.press("n");
    await page.keyboard.press("ArrowRight");
    assert.equal(await cue.innerText(), "Two · B");
    assert.match(await recent.innerText(), /One · A · Incorrect/);
    assert.equal(await page.locator(".failed .attempts").isVisible(), true);
    await page.keyboard.press("ArrowLeft");
    assert.match(await recent.innerText(), /Two · A · First solve/);
    await page.keyboard.press("ArrowRight");
    await page.locator("#auto").press("a");
    await page.locator("#speed").focus();
    await page.locator("#previous:focus").waitFor();
    assert.equal(await page.locator("#freeze").isHidden(), true);
    assert.equal(await page.locator("#stage").innerText(), "Final");
    assert(await page.locator("#final-rankings").isVisible());
    await page.keyboard.press("r");
    await waitForCount(3);
    assert.deepEqual(requests, ["GET?view=standings", "GET?view=standings&reveal=1"]);
    changed = true;
    await page.reload();
    await next.press("Enter");
    await page.locator("#reload:focus").waitFor();
    assert.equal(await page.locator("#status").innerText(), "Changed");
    assert.equal(await next.isDisabled(), true);
    assert.equal(await page.locator("td.pending").count(), 3);
  });

  test(`the next frozen problem stays in view after rotation in ${engine.name()}`, async (t) => {
    const board = structuredClone(initial);
    const last = board.rows.at(-1);
    last.name = "Đội Olympic Trường THPT Chuyên Nguyễn Trãi – Tin học".repeat(2);
    last.standing.cells = Array(11).fill(null).concat(pending);
    last.steps = [[11]];
    board.rows.unshift(...Array.from({ length: 16 }, (_, i) => ({
      name: `Team ${i}`, rating: "rate-none", standing: standing(1, 60, earlier), steps: [],
    })));
    const page = await openResolver(t, engine, () => board);
    for (const [width, height] of [[390, 844], [844, 390], [667, 320], [320, 568]]) {
      await page.setViewportSize({ width, height });
      await page.waitForFunction(() => {
        const next = document.querySelector(".next-cell");
        const box = next.getBoundingClientRect();
        const center = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        return next.contains(center) && box.bottom <= innerHeight + 1;
      }, null, { timeout: 3000 });
      assert.equal(await page.locator(".next-cell .label").textContent(), "L");
      assert.equal(await page.locator(".scores").evaluate((node) => node.scrollWidth <= node.clientWidth + 1), true);
      assert.ok(await page.locator("#next").evaluate((node) => node.getBoundingClientRect().height >= 44));
    }
  });
}
