// Tests for a brew's graph (#172), shared by the Pi and the iPhone.

import assert from "node:assert/strict";
import { test } from "node:test";

import { cupFacts, linePath, pourRows, showGraph, ticks, weightAt } from "../../src/finjan/api/i18n/brew_graph.js";

const at = (seconds, grams) => ({ seconds, grams });
const GRAPH = {
  status: "finished", dose_g: 16, ratio: 15.5, grind: 60, score: 4,
  weights: [at(0, 0), at(5, 20), at(6, null), at(12, 90), at(30, 200)], pours: [0, 12], planned: [at(0, 0), at(20, 248)],
};

test("a gap breaks the line, and no weight is read inside it or after the end", () => {
  assert.equal(linePath(GRAPH.weights, (s) => s, (g) => g), "M0.0 0.0L5.0 20.0M12.0 90.0L30.0 200.0");
  assert.deepEqual([4, 5, 8, 12, 31].map((s) => weightAt(GRAPH.weights, s)), [0, 20, null, 90, null]);
  assert.equal(weightAt([], 0), null);
});

test("the axis covers the most, in round steps", () => {
  assert.deepEqual(ticks(248, [10, 20, 50, 100]), [0, 50, 100, 150, 200, 250]);
  assert.deepEqual(ticks(9999, [10, 5000]), [0, 5000, 10000]);
});

test("the pours and the end read in words, in both languages", () => {
  assert.deepEqual(pourRows(GRAPH), [["1", "0:00", "0 ml"], ["2", "0:12", "90 ml"], ["End", "0:30", "200 ml"]]);
  assert.equal(cupFacts(GRAPH), "16 g · 1:15.5 · Grind 60 · Rated 4");
  assert.match(cupFacts(GRAPH, "ar"), /الطحن 60/);
  assert.equal(cupFacts({ dose_g: null, score: null }), "");
});

class El {
  children = [];
  attributes = {};
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(kind, listener) { this[kind] = listener; }
  getBoundingClientRect() { return { left: 0, width: 360 }; }
  all() { return [this, ...this.children.flatMap((child) => child.all())]; }
  get words() { return this.all().map((el) => el.textContent ?? "").join("|"); }
}
const cup = (brew_id, recipe) => ({ brew_id, recipe, brewed_at: "2026-12-30T08:00:00Z" });

test("a second cup is drawn beside it, and a touch reads both", async () => {
  globalThis.document = { createElement: () => new El(), createElementNS: () => new El() };
  const box = new El();
  const asked = [];
  const other = { ...GRAPH, weights: [at(0, 0), at(10, 50)], score: null };
  const call = async (path) => {
    asked.push(path);
    return path === "/3" ? { ok: false } : { ok: true, data: path === "/1" ? GRAPH : other };
  };
  const others = [cup(2, "Sweet"), cup(3, "Lost")];
  await showGraph({ box, call, lang: "en", path: (id) => `/${id}`, cup: cup(1, "House"), others });
  assert.match(box.words, /This cup · House/);
  assert.match(box.words, /not measured/);
  assert.match(box.words, /sent nothing for a while/);
  assert.doesNotMatch(box.words, /Compared cup/);
  const tap = async (name) => {
    box.all().find((el) => el.click && el.textContent.startsWith(name)).click();
    await new Promise((resolve) => setImmediate(resolve));
  };
  await tap("Sweet");
  assert.match(box.words, /Compared cup · Sweet/);
  box.all().find((el) => el.pointerdown).pointerdown({ clientX: 34 });
  assert.match(box.words, /At 0:00: This cup 0 ml · Compared cup 0 ml/);
  await tap("Lost");
  assert.match(box.words, /couldn't be read/);
  assert.doesNotMatch(box.words, /Compared cup/);
  await tap("Lost");
  assert.doesNotMatch(box.words, /couldn't be read/);
  assert.deepEqual(asked, ["/1", "/2", "/3"]);
});
