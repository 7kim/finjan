// Tests for the one-tap water test (decision 0081), on a fake page and hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { liveView } from "../../src/finjan/api/i18n/live.js";
import { waterTest } from "../../src/finjan/api/i18n/water_test.js";
import { errorView, requestView } from "../../src/finjan/api/pi_screen/logic.js";

const request = (status, more = {}) => ({
  ok: true,
  status: 200,
  data: { request_id: 4, status: status === "started" ? "running" : "done", brew: { id: 9, status, ...more } },
});
const settled = () => new Promise((resolve) => setTimeout(resolve, 40));

function view(answers, note = null) {
  const elements = {};
  const $ = (id) => (elements[id] ??= {});
  const calls = [];
  let closed = 0;
  const water = waterTest({
    call: async (path, options) => {
      calls.push([path, options?.body, options?.headers?.["Idempotency-Key"]]);
      const next = answers.length > 1 ? answers.shift() : answers[0];
      if (next instanceof Error) throw next;
      return next;
    },
    $,
    lang: () => "en",
    path: "/water-test",
    newKey: () => `key-${calls.length}`,
    requestView,
    errorView,
    stop: async () => note,
    onClose: () => (closed += 1),
    pollMs: 1,
  });
  $("water-test").hidden = false;
  water.open();
  const shown = () => ["go", "stop", "close"].filter((id) => !$(`water-test-${id}`).hidden);
  return { $, calls, water, shown, closed: () => closed };
}

test("one question, then it says the water is being tested, then that it works", async () => {
  const { $, calls, water, shown, closed } = view([request("started"), new Error("lost"), request("finished")]);
  assert.equal($("water-test-title").textContent, "Test the water?");
  assert.deepEqual(shown(), ["go", "close"]);
  const running = $("water-test-go").onclick();
  assert.equal($("water-test-title").textContent, "Testing the water…");
  assert.equal($("water-test-wait").hidden, false);
  assert.deepEqual(shown(), ["stop"]);
  assert.equal(water.testing(), true);
  await $("water-test-go").onclick(); // a second tap pours nothing more
  await running;
  assert.equal($("water-test-title").textContent, "The water works");
  assert.deepEqual(shown(), ["close"]);
  assert.deepEqual(calls[0], ["/water-test", { cup_in_place: true }, "key-0"]);
  assert.deepEqual(calls.slice(1).map(([path]) => path), ["/queue/4", "/queue/4"]);
  $("water-test-close").onclick();
  assert.equal(closed(), 1);
});

test("a test that failed says why, and Try again asks first", async () => {
  const { $, calls, shown } = view([request("failed", { failure: "low_water", message: "Fill the tank." })]);
  await $("water-test-go").onclick();
  assert.match($("water-test-text").textContent, /Fill the tank/);
  assert.deepEqual(shown(), ["go", "close"]);
  await $("water-test-go").onclick();
  assert.equal($("water-test-title").textContent, "Test the water?");
  assert.equal(calls.length, 1);
});

test("no answer is never tried again by itself", async () => {
  const { $, calls } = view([new Error("lost")]);
  await $("water-test-go").onclick();
  assert.match($("water-test-text").textContent, /it may be pouring/);
  await settled();
  assert.equal(calls.length, 1);
});

test("Stop sends one stop and shows its note, and can be tapped again when it failed", async () => {
  for (const again of [true, false]) {
    const { $ } = view([request("started"), request("started"), request("finished")], { text: () => "The note", again });
    $("water-test-go").onclick();
    await $("water-test-stop").onclick();
    assert.equal($("water-test-text").textContent, "The note");
    assert.equal($("water-test-stop").disabled, !again);
  }
  const { $ } = view([request("started"), request("started"), request("finished")]);
  $("water-test-go").onclick();
  await $("water-test-stop").onclick();
  assert.match($("water-test-text").textContent, /machine/);
  assert.equal($("water-test-stop").disabled, false);
});

test("another screen shows only its name and Stop", () => {
  const status = { phase: "brewing", brew_id: 3, profile: "guest", recipe_id: "rinse-water-test", water_ml: 9 };
  const seen = liveView(status, "en", { anyone: true });
  assert.deepEqual([seen.recipe, seen.pour, seen.rows, seen.canStop], ["Water test", null, [], true]);
});
