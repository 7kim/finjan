// Tests for the choice of what the Pi's screensaver shows (decision 0084), on a fake page and hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showScreensaver } from "../../src/finjan/api/iphone_app/screensaver.js";

test("the choice is the hub's, and goes back to it when a save fails", async () => {
  const elements = {};
  const $ = (id) => (elements[id] ??= { replaceChildren() {} });
  globalThis.document = { createElement: () => ({}) };
  const saves = [];
  let ok = true;
  const panel = showScreensaver({
    call: async (path, options) => {
      if (path === "/idle") return { ok: true, data: { screensaver: { mode: "both", bag: null } } };
      saves.push([path, options.body]);
      return { ok, data: options.body };
    },
    $,
    profileId: "hakim",
    lang: () => "en",
  });
  assert.equal($("saver-mode").disabled, true, "until the hub has answered");
  await panel.loaded;
  assert.deepEqual([$("saver-mode").value, $("saver-mode").disabled], ["both", false]);
  $("saver-mode").value = "bag";
  await $("saver-mode").onchange();
  assert.deepEqual(saves, [["/screensaver", { mode: "bag", profile_id: "hakim" }]]);
  assert.match($("saver-note").textContent, /^Saved/);
  ok = false;
  $("saver-mode").value = "examples";
  await $("saver-mode").onchange();
  assert.equal($("saver-mode").value, "bag");
});
