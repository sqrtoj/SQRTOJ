import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const resource = (name) => readFileSync(new URL(`../resources/${name}`, import.meta.url), "utf8");
const rows = Array.from({ length: 100 }, (_, i) => {
  const handle = i === 85 ? "Hòa" : "solver" + i;
  return `<tr id="user-${handle}" tabindex="-1">
    <td class="rank-cell">${i + 1}</td>
    <td class="user-name"><a href="/profile/${handle}">${i === 85 ? "Alias" : handle}</a></td>
    <td class="member-details"><div><span>Full name</span></div></td>
    <td class="rating-cell rating-column">1500</td><td>18</td><td>2</td></tr>`;
}).join("");
const fixture = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Leaderboard</title>
  <style>${resource("style.css")}${resource("pages/users.css")}</style>
  <script defer src="/search.js"></script></head><body>
  <main id="content-body"><div class="ranking-toolbar member-toolbar">
    <form id="user-search" action="/users/find" data-moved="Search again">
      <input type="hidden" name="return_page" value="3">
      <input type="search" name="handle" id="search-handle" required><button>Find</button>
    </form>
    <span role="status" id="search-feedback" data-offline="Offline"></span>
    <a data-other-board="/contributors/find" hidden>Contribution <strong></strong></a>
    <label class="rank-details" hidden><input type="checkbox" checked>Full name</label>
  </div><div class="member-list"><div data-rankings class="h-scrollable-table">
    <table class="users-table table"><thead><tr>
      <th class="rank">#</th><th class="username" aria-label="User"><span>User</span>
        <button type="button" title="Clear" data-clear-rank hidden><span id="selected-handle"></span> ×</button></th>
      <th class="member-details">Full name</th><th class="rating-column">Rating</th>
      <th class="points"><a href="/users/?page=3&amp;order=-performance_points">Points</a></th>
      <th class="problems">Solved</th></tr></thead><tbody>${rows}</tbody></table>
  </div></div><a href="#search-handle">Find</a></main></body></html>`;

for (const engine of [chromium, firefox]) {
  test(`SQRT Team handles retain their flower and colour in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    for (const folder of ["", "dark/", "summer/", "summer/dark/"]) {
      await page.setContent(`<!doctype html><style>${resource(folder + "style.css")}</style>
        <h1 class="rating rate-none daor">Sunlight</h1>
        <span class="rating rate-expert daor"><a class="user-link" href="#">Alias</a></span>
        <span class="rating rate-expert user"><a href="#">Sunlight</a></span>`);
      const [heading, group, link, regular] = await page.locator("h1, span.daor, a").evaluateAll((items) =>
        items.map((el) => [getComputedStyle(el).color, getComputedStyle(el, "::before").content.includes("🌸")]));
      assert.equal(heading[1], true);
      assert.deepEqual(link, heading);
      assert.equal(group[1], false);
      assert.equal(regular[1], false);
      assert.notEqual(regular[0], link[0]);
      const [red, green, blue] = link[0].match(/\d+/g).map(Number);
      assert(red > blue && blue > green, link[0]);
      assert.equal(await page.getByRole("link", { name: "Alias", exact: true }).count(), 1);
    }
  });

  test(`separates live pending from frozen standings in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.setContent(`<!doctype html><style>${resource("style.css")}${resource("pages/ranking.css")}</style>
      <ul class="ranking-legend">
        <li class="partial-score">Partial</li>
        <li class="pending">Pending</li>
        <li class="frozen">Frozen</li>
      </ul>`);
    const states = await page.locator(".ranking-legend li").evaluateAll((items) => items.map((item) => {
      const style = getComputedStyle(item);
      return { background: style.backgroundColor, color: style.color };
    }));
    assert.notDeepEqual(states[1], states[0], "Pending must not reuse the partial-score treatment");
    assert.notDeepEqual(states[2], states[1], "Frozen must remain distinct from live Pending");
  });

  test(`keep the canonical person across ranking links in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    page.setDefaultTimeout(5000);
    const errors = [];
    const documents = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (path === "/search.js") {
        return route.fulfill({ contentType: "text/javascript", body: resource("user-search.js") });
      }
      if (request.resourceType() !== "document") return route.abort();
      documents.push(path);
      return route.fulfill({ contentType: "text/html", body: fixture });
    });
    const origin = "http://ranking.test";
    const selected = page.locator("#user-Hòa");
    const input = page.locator("#search-handle");
    const toggle = page.getByRole("checkbox");
    const sort = page.getByRole("link", { name: "Points" });
    const other = page.locator("[data-other-board]");
    const clear = page.getByRole("button", { name: "Clear Hòa" });
    const focus = (locator) => locator.evaluate((el) => document.activeElement === el);
    const link = async (locator) => new URL(await locator.getAttribute("href"), origin);
    const hash = "#user-" + encodeURIComponent("Hòa");
    await page.goto(origin + "/users/?page=3#!H%C3%92A");
    await clear.waitFor();
    assert.equal(new URL(page.url()).hash, hash);
    assert.equal(await input.inputValue(), "Hòa");
    assert(await focus(selected.getByRole("link", { name: "Alias" })));
    assert.equal(await page.getByRole("columnheader", { name: "User" }).count(), 1);
    assert.equal((await link(sort)).pathname, "/users/find");
    assert.deepEqual(Object.fromEntries((await link(sort)).searchParams), {
      handle: "Hòa", order: "-performance_points", return_page: "3",
    });
    assert.equal((await link(other)).pathname, "/contributors/find");
    assert.deepEqual(Object.fromEntries((await link(other)).searchParams), { handle: "Hòa", return_page: "1" });

    const box = await page.locator("thead").boundingBox();
    assert(box.y >= 0 && box.y + box.height <= (await selected.boundingBox()).y);
    const label = page.locator(".rank-details");
    assert((await label.boundingBox()).height >= 44);
    await label.click({ position: { x: 30, y: 4 } });
    assert(!(await toggle.isChecked()));
    assert(await selected.locator(".member-details").isHidden());
    await page.reload();
    await clear.waitFor();
    assert(await selected.locator(".member-details").isHidden());
    await toggle.press("Space");
    assert(await selected.locator(".member-details").isVisible());

    await page.context().setOffline(true);
    await page.waitForFunction(() => !navigator.onLine);
    await sort.press("Enter");
    assert.equal(await page.getByRole("status").textContent(), "Offline");
    assert(await focus(input));
    await page.context().setOffline(false);
    await page.waitForFunction(() => navigator.onLine);
    await clear.press("Enter");
    assert(await focus(input));
    assert.equal(await input.inputValue(), "");
    assert.equal(new URL(page.url()).hash, "");
    assert.equal((await link(sort)).pathname, "/users/");
    assert.equal((await link(sort)).search, "?page=3&order=-performance_points");
    assert(await other.isHidden());
    assert.equal(await selected.evaluate((row) => getComputedStyle(row).backgroundColor),
      await page.locator("#user-solver1").evaluate((row) => getComputedStyle(row).backgroundColor));

    await page.evaluate(() => { location.hash = "#user-absent"; });
    await page.waitForFunction(() => document.querySelector("#search-feedback").textContent === "Search again");
    assert.equal(await input.inputValue(), "absent");
    assert(await focus(input));
    assert(await other.isHidden());
    await page.goBack();
    await page.waitForFunction(() => !document.querySelector("#search-feedback").textContent);
    assert.equal(await input.inputValue(), "");
    assert.deepEqual(documents, ["/users/", "/users/"]);
    assert.deepEqual(errors, []);
  });
}

for (const engine of [chromium, firefox]) {
  test(`contest search, live results and recovery in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.setDefaultTimeout(8000);
    const table = (result, state = "") => `<table id="ranking-table" class="users-table table" data-icpc ${state}>
      <thead><tr><th class="rank">#</th><th class="username">Username</th>
        <th data-label="A">A</th><th data-label="B">B</th></tr></thead>
      <tbody>${Array.from({ length: 45 }, (_, index) => `<tr id="user-participant${index}">
        <td class="rank-cell">${index + 1}</td>
        <td class="user-name"><span class="user-name-left"><a href="/user/${index}">participant${index}</a></span></td>
        ${index === 30 ? result : "<td></td>"}<td></td></tr>`).join("")}</tbody></table>`;
    const pending = table(`<td class="pending" data-pending data-submission-result="pending">
      <a href="/attempts" title="1 pending submission"><span class="pending-score">50</span>
      <span class="visually-hidden">1 pending submission</span><span aria-hidden="true">1</span></a></td>`);
    const empty = '<div data-ranking-empty><p class="empty-state-message">Empty</p><a href="/">Back</a></div>';
    let update = pending;
    await page.route("**/*", (route) => {
      const url = new URL(route.request().url());
      if (url.searchParams.has("raw")) return route.fulfill({ contentType: "text/plain", body: update });
      if (url.pathname.endsWith(".js")) {
        return route.fulfill({ contentType: "text/javascript", body: resource(url.pathname.slice(1)) });
      }
      if (route.request().resourceType() !== "document") return route.abort();
      return route.fulfill({ contentType: "text/html", body: `<!doctype html><meta charset="utf-8">
        <style>${resource("style.css")}${resource("pages/users.css")}${resource("pages/ranking.css")}
          #ranking-table { min-width: 800px } #ranking-table th[data-label="A"] { width: 56px }
          tbody tr { height: 120px }</style>
        <script src="/libs/jquery-3.4.1.min.js"></script>
        <script>window.register_time = () => {};</script>
        <script defer src="/ranking.js"></script><script defer src="/user-search.js"></script>
        <body class="in-contest">
        <nav id="navigation"><div id="nav-container"></div></nav>
        <nav id="contest-info"><a href="#">Round</a></nav>
        <aside id="contest-updates" hidden><details><summary>Announcement</summary></details></aside>
        <div data-frozen-warning hidden></div>
        <form id="user-search" data-local data-missing="No match">
          <input id="search-handle" name="handle" type="search" required><button>Find</button>
        </form>
        <span id="search-feedback"></span><button id="reveal-participant" hidden>Reveal</button>
        <div class="contest-ranking-controls" data-live="round" data-cache="60" data-full-name="Full name">
          <div class="ranking-connection"><span role="status" hidden>Paused</span><button data-refresh>Refresh</button></div>
          <div class="ranking-scroll" hidden><button data-previous>Back</button>
            <input type="range" aria-label="Scroll columns" value="0"><button data-next>Next</button></div>
          <button data-export>CSV</button>
        </div>
        <ul class="ranking-legend"><li class="pending">Pending</li><li class="partial-score">Partial</li></ul>
        <div class="ranking-update" hidden><span></span><button>Close</button></div>
        <div data-rankings class="h-scrollable-table" tabindex="0">${pending}</div>` });
    });
    await page.goto("http://ranking.test/contest/round/ranking/");
    const region = page.locator("[data-rankings]");
    const target = page.locator("#user-participant30");
    const input = page.locator("#search-handle");
    const position = page.getByRole("slider", { name: "Scroll columns" });
    const atEnd = () => region.evaluate((el) => el.scrollLeft + el.clientWidth >= el.scrollWidth - 1);
    const fill = (selector) => page.locator(selector).evaluate((cell) => getComputedStyle(cell).backgroundColor);
    const pendingColour = await fill(".ranking-legend .pending");
    assert.equal(await fill("td.pending"), pendingColour);
    assert.notEqual(await fill(".ranking-legend .partial-score"), pendingColour);
    await position.press("End");
    assert(await atEnd());
    await position.press("Home");
    assert.equal(await region.evaluate((area) => area.scrollLeft), 0);
    const taskWidth = await region.locator("th[data-label]").first().evaluate((cell) => cell.offsetWidth);
    await position.press("ArrowRight");
    assert.equal(await region.evaluate((area) => area.scrollLeft), taskWidth);
    await position.press("ArrowLeft");
    assert.equal(await region.evaluate((area) => area.scrollLeft), 0);
    // A board that almost fits used to move less than one pixel per key press.
    await region.evaluate((area) => { area.querySelector("table").style.minWidth = (area.clientWidth + 12) + "px"; });
    assert.equal(await region.evaluate((area) => area.scrollWidth - area.clientWidth), 12);
    await position.press("ArrowRight");
    assert(await atEnd());
    await position.press("ArrowLeft");
    assert.equal(await region.evaluate((area) => area.scrollLeft), 0);
    await region.locator("table").evaluate((table) => { table.style.minWidth = ""; });
    await page.setViewportSize({ width: 1440, height: 900 });
    await position.waitFor({ state: "hidden" });
    assert(await region.evaluate((area) => area === document.activeElement));
    // A new table can arrive before ResizeObserver has updated the fitted layout.
    assert(await region.evaluate((area) => {
      area.querySelector("table").style.minWidth = "1800px";
      return area.scrollWidth > area.clientWidth && document.documentElement.scrollWidth <= innerWidth;
    }));
    await position.waitFor({ state: "visible" });
    await region.locator("table").evaluate((table) => { table.style.minWidth = ""; });
    await position.waitFor({ state: "hidden" });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator("[data-next]").press("Enter");
    assert(await region.evaluate((area) => area.scrollLeft > 0 && area.scrollHeight === area.clientHeight));
    // Reproduce focus scrolling back to the search input during native form submission.
    await input.evaluate((field) => field.form.addEventListener("submit", () => {
      requestAnimationFrame(() => field.scrollIntoView());
    }, { capture: true, once: true }));
    await input.fill("Participant30");
    await input.press("Enter");
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
    assert(await target.locator(".user-name a").evaluate((link) => {
      const box = link.getBoundingClientRect();
      return link === document.activeElement && box.top > 0 && box.bottom < innerHeight;
    }));
    assert.equal(await region.evaluate((area) => area.scrollLeft), 0);
    await page.waitForFunction(() => document.querySelector(".ranking-scroll input").value === "0");
    // The live banner can appear or be dismissed while the wide board is scrolled.
    for (const hidden of [false, true]) {
      await page.locator("#contest-updates").evaluate((banner, hidden) => { banner.hidden = hidden; }, hidden);
      await page.waitForFunction(() => {
        const banner = document.querySelector("#contest-updates:not([hidden])") || document.querySelector("#contest-info");
        const table = document.querySelector("#ranking-table");
        const gap = table.tHead.getBoundingClientRect().top - banner.getBoundingClientRect().bottom;
        return gap >= 0 && gap <= table.clientTop + 1;
      });
    }
    const [download] = await Promise.all([page.waitForEvent("download"), page.locator("[data-export]").click()]);
    const csv = readFileSync(await download.path(), "utf8");
    assert(csv.includes('"participant30","","50 · 1 pending submission"'));
    const refresh = page.locator("[data-refresh]");
    update = "<table>";
    await refresh.click();
    await page.getByText("Paused").waitFor();
    assert.equal(await target.locator("[data-pending]").count(), 1);
    await region.evaluate((area) => { area.scrollLeft = area.scrollWidth; });
    await page.waitForFunction(() => document.querySelector(".ranking-scroll input").value === "100");
    update = table('<td class="pending"><a href="/attempts">Frozen</a></td>', "data-frozen");
    await refresh.click();
    await page.locator("[data-frozen-warning]:not([hidden])").waitFor({ state: "attached" });
    assert.equal(await fill("td.pending"), pendingColour);
    assert(await atEnd());
    assert.equal(await position.inputValue(), "100");
    update = table('<td data-submission-result="AC">100</td>');
    await refresh.click();
    await target.locator('[data-submission-result="AC"]').waitFor();
    assert(await page.locator("[data-frozen-warning]").evaluate((notice) => notice.hidden));
    assert(await page.getByText("Paused").isHidden());
    assert(await target.evaluate((row) => row.classList.contains("highlight")));
    update = empty;
    await refresh.click();
    await page.locator("[data-ranking-empty]").waitFor();
    assert(await input.isHidden());
    assert(await position.isHidden());
    update = pending;
    await refresh.click();
    await input.waitFor();
    assert.equal(await target.locator("[data-pending]").count(), 1);
    assert.deepEqual(errors, []);
  });
}
