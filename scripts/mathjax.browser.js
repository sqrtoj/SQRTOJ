import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium, firefox } from "playwright";

const config = readFileSync(new URL("../resources/mathjax_config.js", import.meta.url), "utf8");

for (const engine of [chromium, firefox]) {
  test(`math fonts and workers follow the deployed script directory in ${engine.name()}`, async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    const page = await browser.newPage();
    const base = "https://assets.example.org/judge/static/";
    await page.route("**/*", (route) => route.fulfill({ contentType: "text/javascript", body: config }));
    for (const file of ["mathjax_config.js", "mathjax_config.d1d8f086dfe3.js?v=4#test"]) {
      await page.addScriptTag({ url: base + file });
      const settings = await page.evaluate(() => ({
        font: MathJax.chtml.fontURL,
        dynamic: MathJax.chtml.dynamicPrefix,
        speech: MathJax.loader.paths.sre,
        maps: MathJax.loader.paths.mathmaps,
      }));
      assert.deepEqual(settings, {
        font: base + "mathjax/mathjax-newcm/woff2",
        dynamic: base + "mathjax/mathjax-newcm/dynamic",
        speech: base + "mathjax/sre",
        maps: base + "mathjax/sre/mathmaps",
      });
    }
    await page.evaluate(() => { window.__SQRTOJ_MATHJAX_STATIC_BASE = "/local"; });
    await page.addScriptTag({ content: config });
    assert.equal(await page.evaluate(() => MathJax.loader.paths.sre), "/local/mathjax/sre");
  });
}
