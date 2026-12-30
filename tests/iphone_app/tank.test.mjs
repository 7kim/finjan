// Tests for the water tank on the iPhone (#166), on a fake page with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showTank } from "../../src/finjan/api/iphone_app/tank.js";
import { tankLines } from "../../src/finjan/api/i18n/strings.js";

const USUAL = { name: "House omni", water_ml: 240 };
const TANK = { left_ml: 500, uncertain: false, full_ml: 946 };

async function panel(answer = () => ({ ok: true, data: TANK })) {
  const elements = {};
  const element = () => ({
    textContent: "",
    value: "",
    hidden: false,
    children: [],
    replaceChildren(...nodes) {
      this.children = nodes;
    },
  });
  globalThis.document = { createElement: element };
  const $ = (id) => (elements[id] ??= element());
  const sent = [];
  const call = async (path, options) => {
    if (options) sent.push([options.method, path, options.body]);
    return answer(options);
  };
  const tank = showTank({ call, $, profileId: "brother", usual: () => USUAL, lang: () => "en" });
  await tank.loaded;
  return { $, sent, lines: () => $("tank-lines").children.map((line) => line.textContent) };
}

test("the estimate says so, with whole cups only", () => {
  const lines = (left_ml, more = {}) => tankLines({ ...TANK, left_ml, ...more }, USUAL, "en");
  assert.deepEqual(lines(480), ["About 480 ml of water left. This is an estimate.", "Enough for 2 cups of House omni"]);
  assert.equal(lines(479)[1], "Enough for 1 cup of House omni");
  assert.equal(lines(239)[1], "Not enough for House omni");
  assert.equal(lines(480, { uncertain: true })[2], "A brew ended early, so this is less certain.");
  assert.deepEqual(lines(null), ["Not known until you say how much is in the tank."]);
  assert.equal(tankLines(TANK, null, "en").length, 1);
  assert.equal(tankLines(TANK, USUAL, "ar")[1], "يكفي لكوبين من House omni");
});

test("a full tank is one tap, and an amount is added or corrected", async () => {
  const { $, sent, lines } = await panel();
  assert.equal(lines()[1], "Enough for 2 cups of House omni");
  await $("tank-full").onclick();
  $("tank-ml").value = "300";
  await $("tank-added").onclick();
  assert.equal($("tank-ml").value, "");
  $("tank-ml").value = "120";
  await $("tank-holds").onclick();
  assert.deepEqual(sent.map(([, , body]) => body), [
    { ml: 946, added: false, profile_id: "brother" },
    { ml: 300, added: true, profile_id: "brother" },
    { ml: 120, added: false, profile_id: "brother" },
  ]);
});

test("an amount the tank can't hold isn't sent, and a failed save says so", async () => {
  const { $, sent } = await panel((options) => (options ? { ok: false } : { ok: true, data: TANK }));
  for (const typed of ["", "abc", "947", "-1"]) {
    $("tank-ml").value = typed;
    await $("tank-added").onclick();
    assert.equal($("tank-error").textContent, "Type a number from 0 to 946.");
  }
  assert.deepEqual(sent, []);
  $("tank-ml").value = "100";
  await $("tank-added").onclick();
  assert.equal($("tank-error").hidden, true);
  assert.equal($("tank-message").hidden, false);
  assert.equal($("tank-ml").value, "100");
});
