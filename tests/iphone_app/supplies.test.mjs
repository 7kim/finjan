// Tests for the supplies on the iPhone (#169), on a fake page with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showSupplies, supplyLine } from "../../src/finjan/api/iphone_app/supplies.js";

const FILTERS = { item: "paper_filters", count: 12, low_level: 10, low: false, on_list: false };
const DESCALER = { item: "descaler", count: 1, low_level: 1, low: true, on_list: true };
const TABLETS = { item: "grinder_tablets", count: null, low_level: 1, low: false, on_list: false };
const taken = { ok: true, data: { supplies: [FILTERS, TABLETS, DESCALER] } };

async function panel(answer = () => taken) {
  const elements = {};
  const element = () => ({
    value: "",
    children: [],
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
  });
  globalThis.document = { createElement: element };
  const $ = (id) => (elements[id] ??= element());
  const calls = [];
  const views = [];
  const shown = showSupplies({
    call: async (path, options) => {
      if (options) calls.push([path, options.body]);
      return answer(path, options);
    },
    $,
    profileId: "brother",
    lang: () => "en",
    show: (view) => views.push(view),
    home: () => views.push("home"),
  });
  await shown.loaded;
  const words = (row) => $("supplies-list").children[row].children.map((node) => node.textContent);
  const tap = (row, text) =>
    $("supplies-list").children[row].children.find((node) => node.textContent === text).onclick();
  return { $, calls, views, words, tap };
}

test("what is left reads in words", () => {
  assert.equal(supplyLine(FILTERS, "en"), "Left: 12");
  assert.equal(supplyLine(DESCALER, "en"), "Left: 1, running low");
  assert.equal(supplyLine(TABLETS, "en"), "Not counted yet");
});

test("Used one sends the count it showed, and an uncounted supply has no such button", async () => {
  const { $, calls, words, tap } = await panel();
  await tap(0, "Used one");
  assert.deepEqual(calls, [["/supplies/paper_filters", { was: 12, count: 11, profile_id: "brother" }]]);
  assert.ok(!words(1).includes("Used one"));
  assert.deepEqual($("shopping-list").children.map((one) => one.textContent), ["Descaler"]);
  await $("shopping-clear").onclick();
  assert.deepEqual(calls.at(-1), ["/supplies/descaler", { on_list: false, profile_id: "brother" }]);
});

test("the form adds what was bought, and catches what isn't a whole number", async () => {
  const { $, calls, views, tap } = await panel();
  tap(0, "Add or change");
  $("supply-field-added").value = "1.5";
  await $("supply-save").onclick();
  assert.equal($("supply-error-added").hidden, false);
  assert.deepEqual(calls, []);
  $("supply-field-added").value = "١٠٠"; // 100, typed in Arabic
  $("supply-field-low_level").value = "20";
  await $("supply-save").onclick();
  assert.deepEqual(calls, [
    ["/supplies/paper_filters", { was: 12, count: 112, low_level: 20, profile_id: "brother" }],
  ]);
  assert.deepEqual(views, ["supply-edit", "home"]);
});

test("a count that changed meanwhile is shown as it is now, and isn't sent again", async () => {
  let left = 12;
  const answer = (_path, options) => {
    const data = { supplies: [{ ...FILTERS, count: left }, TABLETS, DESCALER] };
    if (options) return { ok: false, data: { error: { code: "supply_changed" } } };
    return { ok: true, data };
  };
  const { $, calls, views, tap, words } = await panel(answer);
  left = 9;
  tap(0, "Add or change");
  $("supply-field-added").value = "50";
  await $("supply-save").onclick();
  assert.equal(calls.length, 1);
  assert.deepEqual(views, ["supply-edit"]);
  assert.match($("supply-message").textContent, /^The count has changed/);
  assert.equal($("supply-field-count").value, "9");
  assert.equal($("supply-field-added").value, "");
  assert.ok(words(0).includes("Left: 9"));
});
