import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// Run the same worker and bundled jsdiff build as the browser.
function compare(before, after) {
  let result;
  const context = vm.createContext({
    importScripts: load,
    postMessage: (value) => { result = structuredClone(value); },
  });
  context.self = context;
  function load(path) {
    const script = readFileSync(new URL("../resources/" + path, import.meta.url), "utf8");
    vm.runInContext(script, context, { filename: path });
  }
  load("source-diff-worker.js");
  context.onmessage({ data: { library: "vnoj/jsdiff/diff.min.js", sources: [before, after] } });
  return result;
}

test("edit positions span multiple pages and restart at the correct line after context", () => {
  const lines = Array.from({ length: 480 }, (_, i) => "original " + i);
  const updated = lines.map((text, i) => i < 310 || i === 311 || i === 450 ? "updated " + i : text);
  const { blocks, changes, added, removed } = compare(lines.join("\n"), updated.join("\n"));
  assert.equal(added, 312);
  assert.equal(removed, 312);
  assert.deepEqual(changes, blocks.filter((b) => b.changed).map((b) => b.start));
  assert.deepEqual(blocks.filter((b) => b.changed).map((b) => b.oldLine), [1, 312, 451]);
  assert.ok(changes[1] > 240);
});

test("unbalanced replacements advance the two source links independently", () => {
  const { blocks, ends } = compare("a\nb\nc\nd", "x\na\nb\nd\n");
  const edits = blocks.filter((b) => b.changed);
  assert.deepEqual(edits.map((b) => [b.oldLine, b.newLine]), [[1, 1], [3, 4]]);
  assert.deepEqual(ends, [4, 0]);
  assert.deepEqual(edits[1].before, ["c", "d"]);
  assert.deepEqual(edits[1].after, ["d"]);
});

test("empty files and final newlines do not create phantom lines or end markers", () => {
  for (const [before, after, added, removed] of [["", "a\nb\n", 2, 0], ["a\nb\n", "", 0, 2]]) {
    const result = compare(before, after);
    assert.deepEqual([result.added, result.removed, result.size], [added, removed, 2]);
    assert.deepEqual(result.ends, [0, 0]);
    assert.deepEqual(result.changes, [0]);
  }
  assert.deepEqual(compare("x", "x\n").ends, [1, 0]);
});

test("CR, CRLF and LF agree with the source reader on logical line numbers", () => {
  const { blocks, ends, added, removed } = compare("a\rb\r\nc\nd", "a\rb\r\nc\nx");
  const edit = blocks.find((block) => block.changed);
  assert.deepEqual([edit.oldLine, edit.newLine, added, removed], [4, 4, 1, 1]);
  assert.deepEqual(ends, [4, 4]);
  assert.deepEqual(blocks[0].before, ["a␍", "b␍␊", "c"]);
  assert.equal(compare("a\r", "a\r\n").changes.length, 1);
});
