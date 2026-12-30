import assert from "node:assert/strict";
import test from "node:test";
import { chromium, firefox } from "playwright";

import { resource, vendor } from "./admin-assets.js";

// Run after make_style.sh with the project's Python environment active.
async function form(page, lang = "en") {
  const vi = lang === "vi";
  await page.setContent(`<!doctype html><html lang="${lang}" data-theme="light">
    <style>${vendor("css/widgets.css")} ${resource("pages/staff-datetime.css")} ${resource("administration.css")}</style>
    <body class="staff change-form">
      <main id="content"><div id="content-main">
        <form method="post">
          <fieldset class="module aligned">
            <div class="form-row"><div>
              <label for="date">${vi ? "Thời gian bắt đầu:" : "Start:"}</label>
              <p class="datetime">
                ${vi ? "Ngày:" : "Date:"} <input id="date" name="date" type="text" class="vDateField" value="2024-01-31"><br>
                ${vi ? "Thời gian:" : "Time:"} <input id="time" name="time" type="text" class="vTimeField" value="12:00:00">
                ${vi ? '<br><span class="timezonewarning">Lưu ý: Hiện tại bạn đang thấy thời gian trước 12 giờ so với thời gian máy chủ.</span>' : ""}
              </p>
            </div></div>
          </fieldset>
          <button type="submit">Save</button>
        </form>
      </div></main>
      <script>
        const translations = ${vi ? '{"Now":"Bây giờ","Today":"Hôm nay"}' : '{}'};
        const gettext = text => translations[text] || text, gettext_noop = gettext, pgettext = (_, text) => text;
        const get_format = key => ({
          DATE_INPUT_FORMATS: ["%Y-%m-%d"], TIME_INPUT_FORMATS: ["%H:%M:%S"], FIRST_DAY_OF_WEEK: 1
        })[key];
      </script>
      <script>${vendor("js/core.js")}</script>
      <script>${vendor("js/calendar.js")}</script>
      <script>${vendor("js/admin/DateTimeShortcuts.js")}</script>
      <script data-previous="Previous month" data-next="Next month">${resource("staff-datetime.js")}</script>
      <script>${resource("administration.js")}</script>`);
}

for (const engine of [chromium, firefox]) {
  test(`a staff timezone warning leaves both values and the calendar readable in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route("**/*", (route) => route.abort());
    await form(page, "vi");
    await page.locator("#calendarlink0").waitFor();
    for (const zoom of [100, 200]) {
      await page.evaluate((size) => { document.documentElement.style.fontSize = size + "%"; }, zoom);
      for (const width of [1440, 1000, 390, 320]) {
        await page.setViewportSize({ width, height: 844 });
        const readable = await page.locator(".datetime").evaluate((group) => {
          const inputs = [...group.querySelectorAll("input")];
          const [calendar, clock] = group.querySelectorAll("a[id]");
          const rect = (control) => control.getBoundingClientRect();
          return group.scrollWidth <= group.clientWidth && document.documentElement.scrollWidth <= innerWidth &&
            rect(inputs[0]).left === rect(inputs[1]).left && rect(calendar).left === rect(clock).left &&
            inputs.every((input) => {
              const box = rect(input);
              const shortcuts = rect(input.nextElementSibling);
              return input.clientWidth >= input.scrollWidth - 1 &&
                (box.right <= shortcuts.left || box.bottom <= shortcuts.top);
            });
        });
        assert(readable, `${width}px, ${zoom}%`);
      }
    }
    await page.locator("#calendarlink0").press("Enter");
    const headings = page.getByRole("columnheader");
    assert.equal(new Set(await headings.allTextContents()).size, 7);
    assert(await headings.evaluateAll((cells) => cells.every((cell) =>
      cell.getAttribute("aria-label") && cell.scrollWidth <= cell.clientWidth)));
    assert(await page.getByRole("dialog").evaluate((box) => box.scrollWidth <= box.clientWidth));
  });

  test(`staff date and time shortcuts in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => route.abort());
    await form(page);
    const press = (key) => page.keyboard.press(key);
    const date = page.locator("#date");
    const time = page.locator("#time");
    const dialog = page.getByRole("dialog");
    const trigger = page.getByRole("button", { name: "Choose a Date" });
    const clock = page.getByRole("button", { name: "Choose a Time" });
    const focused = (locator) => locator.evaluate((element) => element === document.activeElement);
    const dirty = () => page.locator("form").evaluate((el) => el.hasAttribute("data-edited"));
    const inside = async () => {
      assert(await dialog.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return r.x >= 0 && r.y >= 0 && r.right <= innerWidth && r.bottom <= innerHeight &&
          el.contains(document.activeElement) && el.scrollWidth <= el.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth;
      }));
    };

    await trigger.press("Enter");
    await inside();
    assert(await focused(dialog.locator("td.selected a")));
    await page.setViewportSize({ width: 320, height: 420 });
    await page.waitForFunction(() => document.querySelector(".calendarbox").getBoundingClientRect().right <= innerWidth);
    await inside();
    await press("PageDown");
    await press("Space");
    assert.equal(await date.inputValue(), "2024-02-29");
    assert(await focused(date));
    assert(await dirty());
    await trigger.press("Space");
    await press("PageUp");
    await press("ArrowRight");
    await press("ArrowRight");
    await press("Enter");
    assert.equal(await date.inputValue(), "2024-01-31");
    assert(!(await dirty()));

    await date.fill("");
    await trigger.press("Enter");
    assert(await focused(dialog.locator('[aria-current="date"]')));
    assert.equal(await dialog.locator('[aria-pressed="true"]').count(), 0);
    await press("Escape");
    assert(await focused(trigger));
    assert.equal(await trigger.getAttribute("aria-expanded"), "false");
    await date.fill("2024-01-31");
    await press("Tab");
    assert(!(await dirty()));

    await clock.press("Enter");
    await inside();
    await press("Shift+Tab");
    assert(await focused(clock));
    await clock.press("Enter");
    await press("Tab");
    await press("Enter");
    assert.equal(await time.inputValue(), "00:00:00");
    assert(await dirty());
    await clock.press("Enter");
    await dialog.getByRole("button", { name: "Noon" }).click();
    assert.equal(await time.inputValue(), "12:00:00");
    assert(!(await dirty()));
    await clock.press("Enter");
    await dialog.getByRole("button", { name: "Cancel" }).press("Tab");
    assert(await focused(page.getByRole("button", { name: "Save" })));
    assert.equal(await dialog.count(), 0);
    assert.deepEqual(errors, []);
  });
}
