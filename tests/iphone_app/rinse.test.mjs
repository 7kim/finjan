// Tests for the filter rinse on the Confirm screen and its setting (#160), on a fake page and hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { offersRinse, rinsePanel } from "../../src/finjan/api/i18n/rinse.js";
import { showRinseSetting } from "../../src/finjan/api/iphone_app/rinse_setting.js";
import { brewErrorView, requestView } from "../../src/finjan/api/iphone_app/logic.js";

const HAKIM = { id: "hakim", rinse_ml: 60 };
const RECIPE = { id: "r-1", dripper: "omni" };
const request = (status) => ({
  ok: true,
  status: 200,
  data: { request_id: 4, status: status === "brewing" ? "running" : "done", brew: { id: 9, status } },
});

function panel(answers) {
  const elements = {};
  const $ = (id) => (elements[id] ??= {});
  const calls = [];
  const busy = [];
  const shown = rinsePanel({
    call: async (path, options) => {
      calls.push([path, options?.body, options?.headers?.["Idempotency-Key"]]);
      const next = answers.shift();
      if (next instanceof Error) throw next;
      return next;
    },
    $,
    lang: () => "en",
    path: () => "/phone/rinse",
    newKey: () => `key-${calls.length}`,
    requestView,
    errorView: brewErrorView,
    onBusy: (now) => busy.push(now),
    pollMs: 1,
  });
  shown.open(HAKIM, RECIPE);
  return { $, calls, busy, shown };
}

const settled = () => new Promise((resolve) => setTimeout(resolve, 40));

test("it is offered only with the rinse on, for a paper filter", () => {
  assert.equal(offersRinse(HAKIM, RECIPE), true);
  assert.equal(offersRinse({ ...HAKIM, rinse_ml: null }, RECIPE), false);
  assert.equal(offersRinse(HAKIM, { dripper: "tea" }), false);
  assert.equal(offersRinse(HAKIM, null), false);
});

test("one tap is one rinse, and Confirm waits until it ends", async () => {
  const { $, calls, busy, shown } = panel([request("brewing"), new Error("lost"), request("finished")]);
  const moved = [];
  $("rinse").scrollIntoView = (how) => moved.push([shown.running(), how.block]);
  await $("rinse-start").onclick();
  assert.match($("rinse-text").textContent, /^Rinsing the filter with 60 ml/);
  assert.equal($("rinse-start").hidden, true);
  assert.equal(busy.at(-1), true);
  assert.equal(shown.running(), true);
  await settled();
  assert.match($("rinse-text").textContent, /Empty the cup.*tap Confirm/);
  assert.deepEqual(moved, [[false, "center"]], "on a small phone the words come into sight");
  assert.equal(shown.running(), false);
  assert.equal(busy.at(-1), false);
  const body = { filter_empty: true, dripper: "omni" };
  assert.deepEqual(calls[0], ["/phone/rinse", body, "key-0"]);
  assert.deepEqual(calls.slice(1).map(([path]) => path), ["/queue/4", "/queue/4"]);
});

test("a rinse that failed says so and can be tapped again", async () => {
  const busyHub = { ok: false, status: 409, data: { error: { code: "rinse_not_now", message: "Busy." } } };
  const { $, busy } = panel([busyHub, request("failed")]);
  for (const words of [/Busy/, /./]) {
    await $("rinse-start").onclick();
    assert.equal($("rinse-start").hidden, false);
    assert.match($("rinse-text").textContent, words);
    assert.equal(busy.at(-1), false);
  }
});

test("what became of a rinse shows on any recipe's screen, until the screen opens again (#251)", async () => {
  const cardsRecipe = { id: "r-1" }; // a card's recipe names no dripper
  const guest = { id: "guest", rinse_ml: null };
  for (const [end, who, what] of [["finished", HAKIM, cardsRecipe], ["finished", guest, RECIPE], ["failed", guest, RECIPE]]) {
    const { $, busy, shown } = panel([request("brewing"), request(end)]);
    await $("rinse-start").onclick();
    shown.open(who, what);
    assert.equal($("rinse").hidden, false);
    await settled();
    assert.equal(busy.at(-1), false);
    assert.equal($("rinse").hidden, false);
    if (end === "finished") assert.match($("rinse-text").textContent, /Empty the cup/);
    assert.equal($("rinse-start").hidden, true, "no new rinse for a recipe that offers none");
    shown.open(who, what);
    assert.equal($("rinse").hidden, true);
  }
});

test("no answer is never tried again by itself", async () => {
  const { $, calls } = panel([new Error("lost")]);
  await $("rinse-start").onclick();
  await settled();
  assert.equal(calls.length, 1);
  assert.match($("rinse-text").textContent, /Look at the machine/);
});

test("the setting is saved for this person, and goes back when the hub says no", async () => {
  const elements = {};
  const $ = (id) => (elements[id] ??= { replaceChildren() {} });
  globalThis.document = { createElement: () => ({}) };
  const profile = { id: "hakim", rinse_ml: null };
  const calls = [];
  let ok = true;
  showRinseSetting({
    call: async (path, { body }) => {
      calls.push([path, body]);
      return { ok };
    },
    $,
    profile,
    lang: () => "en",
  });
  $("rinse-ml").value = "45";
  await $("rinse-ml").onchange();
  assert.deepEqual(calls, [["/profiles/hakim/filter-rinse", { ml: 45 }]]);
  assert.equal(profile.rinse_ml, 45);
  ok = false;
  $("rinse-ml").value = "";
  await $("rinse-ml").onchange();
  assert.equal(profile.rinse_ml, 45);
  assert.equal($("rinse-ml").value, "45");
});
