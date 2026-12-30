// "What should I brew?" (#95), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { pickLine, showPicks } from "../../src/finjan/api/iphone_app/picks.js";

globalThis.document = {
  createElement: (tag) => ({
    tag,
    children: [],
    append(...given) {
      this.children.push(...given);
    },
  }),
};

const bag = (in_use) => ({ id: 2, name: "Guji", grams_left: 200, weight_g: 250, in_use, decaf: false });
const pick = (more = {}) => ({
  recipe_id: "r-1", name: "House omni", water_ml: 240, reasons: ["rated", "habit"], rating: 4.5, bag: null, ...more,
});

async function page(answer) {
  const els = {};
  const $ = (id) =>
    (els[id] ??= { children: [], hidden: false, replaceChildren(...given) { this.children = given; } });
  const calls = [];
  const brews = [];
  const hub = { refuse: false };
  const call = async (path, { method = "GET", body } = {}) => {
    calls.push({ path, method, body });
    if (method === "PUT") return { ok: !hub.refuse, data: {} };
    if (answer === null) throw new Error("away");
    return { ok: true, data: answer };
  };
  let lang = "en";
  const picks = showPicks({ call, $, lang: () => lang, onBrew: (one) => brews.push(one) });
  await picks.open("hakim");
  const button = () => $("picks-list").children[0].children.at(-1);
  return { $, calls, brews, hub, picks, button, speak: (to) => (lang = to) };
}

test("each pick says why, and Brew hands it on to the ready check", async () => {
  const { calls, brews, button } = await page({ picks: [pick()], none_because: null });
  assert.equal(pickLine(pick()), "Rated 4.5 · You often have it around now");
  assert.equal(button().textContent, "Brew");
  await button().onclick();
  assert.equal(brews[0].recipe_id, "r-1");
  assert.deepEqual(calls, [{ path: "/profiles/hakim/picks", method: "GET", body: undefined }]);
});

test("a pick that needs another bag says so, and puts it in use first", async () => {
  const { $, calls, brews, hub, button } = await page({ picks: [pick({ bag: bag(false) })], none_because: null });
  assert.equal(button().textContent, "Use Guji and brew");
  hub.refuse = true;
  await button().onclick();
  assert.deepEqual(brews, []); // never on the wrong beans
  assert.equal($("picks-message").hidden, false);
  hub.refuse = false;
  await button().onclick();
  assert.deepEqual(calls.at(-1).body, { bag_id: 2, profile_id: "hakim" });
  assert.equal(brews.length, 1);
});

test("the bag already in use is left alone, and leaving meanwhile opens nothing", async () => {
  const same = await page({ picks: [pick({ bag: bag(true) })], none_because: null });
  await same.button().onclick();
  assert.equal(same.calls.length, 1);
  const left = await page({ picks: [pick({ bag: bag(false) })], none_because: null });
  const swapping = left.button().onclick();
  left.$("picks").hidden = true;
  await swapping;
  assert.deepEqual(left.brews, []);
});

test("with nothing to pick it says why, in both languages, and so does a hub that is away", async () => {
  const { $, picks, speak } = await page({ picks: [], none_because: "too_late" });
  assert.match($("picks-none").textContent, /past your caffeine cut-off/);
  speak("ar");
  picks.redraw();
  assert.match($("picks-none").textContent, /حدّك للكافيين/);
  for (const reason of ["rated", "habit", "usual", "favourite", "new", "tea", "decaf"]) {
    assert.notEqual(pickLine(pick({ reasons: [reason] }), "ar"), "");
  }
  const away = await page(null);
  assert.equal(away.$("picks-message").hidden, false);
});
