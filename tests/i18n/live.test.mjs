// Tests for the live brew panel both surfaces share (#36, FR-04).
//
// `liveView` turns the hub's live status (decision 0022) into what the panel
// shows: the pour, the weight, the time left and the target temperature, named
// as a target; nothing but a stale note when the machine stops reporting or the
// screen loses the hub; and Stop only for the person whose brew it is.
// `livePanel` is driven with a fake page, a fake EventSource and a fake hub.
// Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { STREAM_PATH, livePanel, liveView, ringSvg, stateKey, stopNote, targetText } from "../../src/finjan/api/i18n/live.js";

const BREWING = {
  sequence: 12,
  phase: "brewing",
  brew_id: 7,
  profile: "hakim",
  recipe_id: "r-1",
  recipe_name: "House omni",
  pour: 1,
  pours: 2,
  target_temperature: 93.0,
  grams: 120.5,
  water_ml: 151.6,
  water_of_ml: 240,
  pours_ml: [90, 150],
  grinding: false,
  seconds_left: 95,
  seconds_left_estimated: false,
  stale: false,
  last_report_at: "2026-12-27T07:00:05Z",
  message: null,
};
const STALE = {
  ...BREWING,
  sequence: 13,
  pour: null,
  target_temperature: null,
  grams: null,
  water_ml: null,
  seconds_left: null,
  stale: true,
};

const rows = (view) => view.rows.map((row) => [row.label, row.value]);

test("a running brew shows its pour, water, time left and target temperature", () => {
  const view = liveView(BREWING, "en", { viewer: "hakim" });
  assert.equal(view.pour, "Pour 1 of 2");
  assert.deepEqual(rows(view), [
    ["Time left", "1:35"],
    ["Target temperature", "93 °C"],
  ]);
  assert.equal(view.recipe, "House omni");
  assert.equal(view.stale, false);
  assert.equal(view.brewId, 7);
});

test("the ring has an arc for each pour, filled by the water the machine poured", () => {
  const { ring, state } = liveView({ ...BREWING, pour: 2 }, "en");
  assert.deepEqual(ring.parts, [{ ml: 90, poured: 90 }, { ml: 150, poured: 151.6 - 90 }]);
  assert.deepEqual([ring.poured, ring.total, ring.busy, state], ["152", "of 240 ml", false, "Pouring"]);
  const svg = ringSvg(ring);
  assert.equal(svg.match(/class="track"/g).length, 2);
  assert.equal(svg.match(/class="fill"/g).length, 2);
  assert.doesNotMatch(svg, /sweep|NaN/);
  // The arcs and their gaps go around once.
  const tracks = [...svg.matchAll(/class="track".*?dasharray="([\d.]+)/g)].map(([, length]) => Number(length));
  assert.ok(Math.abs(tracks[0] + tracks[1] + 48 - 2 * Math.PI * 86) < 0.2);
  assert.match(ringSvg(liveView({ ...BREWING, pour: null, water_ml: 0 }, "en").ring), /sweep/);
  // A recipe the hub doesn't know is one arc, or no ring.
  assert.equal(liveView({ ...BREWING, pours_ml: null }, "en").ring.parts.length, 1);
  assert.equal(liveView({ ...BREWING, pours_ml: null, water_of_ml: null }, "en").ring, null);
});

test("the words say what the machine is doing", () => {
  const at = (fields) => stateKey({ ...BREWING, ...fields });
  assert.equal(at({ pour: null, grinding: true }), "live.grinding");
  assert.equal(at({ pour: null, grinding: false }), "live.ready_soon");
  assert.equal(at({ pour: 1, water_ml: 40 }), "live.pouring");
  assert.equal(at({ pour: 1, water_ml: 90 }), "live.resting");
  assert.equal(at({ pour: 2, water_ml: 90 }), "live.pouring");
  assert.equal(at({ pour: 2, water_ml: 240 }), "live.last_drops");
  assert.equal(at({ pour: 2, water_ml: null }), "live.pouring");
});

test("temperature is always the recipe's target, named as a target", () => {
  assert.equal(targetText(93, "en"), "93 °C");
  assert.equal(targetText(92.5, "ar"), "92.5 °م");
  assert.equal(targetText("boiling point", "en"), "Boiling point");
  assert.equal(targetText("room temperature", "ar"), "حرارة الغرفة");
  const view = liveView({ ...BREWING, target_temperature: "boiling point" }, "en");
  assert.deepEqual(view.rows[1], { label: "Target temperature", value: "Boiling point" });
  for (const lang of ["en", "ar"]) {
    const label = liveView(BREWING, lang).rows[1].label;
    assert.match(label, lang === "en" ? /Target/ : /المستهدفة/);
  }
});

test("a reading the machine hasn't sent yet says so, and a worked-out time left says about", () => {
  const early = { ...BREWING, pour: null, water_ml: null, seconds_left: null, target_temperature: null };
  const view = liveView(early, "en");
  assert.equal(view.pour, null);
  assert.equal(view.state, "Getting ready");
  assert.equal(view.ring.poured, "0");
  assert.equal(liveView({ ...BREWING, water_ml: null }, "en").ring.poured, "–");
  assert.deepEqual(rows(view).map(([, value]) => value), [
    "Not reported yet",
    "Not reported yet",
  ]);
  const estimated = liveView({ ...BREWING, seconds_left_estimated: true, seconds_left: 61.4 }, "en");
  assert.equal(estimated.rows[0].value, "About 1:01");
  assert.equal(liveView({ ...BREWING, pours: null }, "en").pour, "Pour 1");
});

test("when the machine stops reporting, the panel says so and shows no numbers", () => {
  const view = liveView(STALE, "en", { viewer: "hakim" });
  assert.equal(view.stale, true);
  assert.equal(view.staleTitle, "The machine stopped reporting");
  assert.match(view.staleMessage, /no numbers/);
  assert.equal(view.pour, null);
  assert.deepEqual(view.rows, []);
  // Even with old readings still in the status, a stale one shows none.
  assert.deepEqual(liveView({ ...BREWING, stale: true }, "en").rows, []);
  // The person can still stop it.
  assert.equal(view.canStop, true);
});

test("when the screen loses the hub, it shows no numbers either", () => {
  const view = liveView(BREWING, "en", { viewer: "hakim", lost: true });
  assert.equal(view.stale, true);
  assert.equal(view.staleTitle, "This screen lost the hub");
  assert.deepEqual(view.rows, []);
});

test("no brew running, no panel", () => {
  assert.equal(liveView(null, "en"), null);
  for (const phase of ["idle", "finished", "stopped", "failed"]) {
    assert.equal(liveView({ ...BREWING, phase }, "en"), null, phase);
  }
});

test("on a phone, only the person whose brew it is gets Stop", () => {
  assert.equal(liveView(BREWING, "en", { viewer: "hakim" }).canStop, true);
  assert.equal(liveView(BREWING, "en", { viewer: "hakim" }).stopHint, null);
  const brother = liveView(BREWING, "en", { viewer: "brother" });
  assert.equal(brother.canStop, false);
  assert.equal(brother.stopHint, "Only the person whose brew this is can stop it here. Anyone can stop it on the Pi's screen.");
  const nobody = liveView(BREWING, "en");
  assert.equal(nobody.canStop, false);
  assert.equal(nobody.stopHint, "To stop your own brew, tap your name.");
  // Not before the hub has saved the brew: there is no id to stop yet.
  assert.equal(liveView({ ...BREWING, brew_id: null }, "en", { viewer: "hakim" }).canStop, false);
});

test("on the Pi, anyone gets Stop for any running brew (#36)", () => {
  for (const viewer of ["hakim", "brother", null]) {
    const view = liveView(BREWING, "en", { viewer, anyone: true });
    assert.equal(view.canStop, true);
    assert.equal(view.stopHint, null);
  }
  const unsaved = liveView({ ...BREWING, brew_id: null }, "en", { anyone: true });
  assert.equal(unsaved.canStop, false);
});

test("in Arabic the panel reads in Arabic, with Western digits", () => {
  const view = liveView(BREWING, "ar", { viewer: "brother" });
  assert.equal(view.pour, "الصبّة 1 من 2");
  assert.deepEqual(rows(view), [
    ["الوقت المتبقي", "1:35"],
    ["درجة الحرارة المستهدفة", "93 °م"],
  ]);
  assert.match(view.stopHint, /[\u0600-\u06ff]/);
  const stale = liveView(STALE, "ar");
  for (const text of [stale.staleTitle, stale.staleMessage]) {
    assert.match(text, /[\u0600-\u06ff]/);
    assert.doesNotMatch(text, /[A-Za-z]/);
  }
});

test("after a Stop tap, the note says it was sent or why not", () => {
  assert.deepEqual(stopNote({ ok: true, status: 202, data: {} }, "en"), {
    text: "Stop sent. The machine is ending the brew.",
    again: false,
  });
  const failed = {
    ok: false,
    status: 502,
    data: { error: { code: "brew_not_stopped", message: "Stop it at the machine now.", details: [] } },
  };
  assert.deepEqual(stopNote(failed, "en"), { text: "Stop it at the machine now.", again: true });
  assert.match(stopNote(failed, "ar").text, /أوقف التحضير من الآلة/);
  const notYours = {
    ok: false,
    status: 403,
    data: { error: { code: "not_your_brew_to_stop", message: "Only the person.", details: [] } },
  };
  assert.equal(stopNote(notYours, "en").again, false);
  assert.match(stopNote(notYours, "ar").text, /صاحبه/);
  assert.equal(stopNote(null, "en").again, true);
  assert.match(stopNote(null, "en").text, /didn't reach the hub/);
});

// --- The panel on a fake page --------------------------------------------------

class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.hidden = true;
    this.disabled = false;
    this.textContent = "";
    this.children = [];
    this.listeners = {};
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  addEventListener(kind, listener) {
    (this.listeners[kind] ??= []).push(listener);
  }
  tap() {
    for (const listener of this.listeners.click ?? []) listener({});
  }
}

const IDS = ["live", "live-recipe", "live-pour", "live-state", "live-ring", "live-arcs", "live-water", "live-total", "live-readings", "live-stale", "live-hint", "live-note", "stop"];

class FakeEventSource {
  static last = null;
  constructor(url) {
    this.url = url;
    FakeEventSource.last = this;
  }
  send(status) {
    this.onmessage({ data: JSON.stringify(status) });
  }
  fail() {
    this.onerror({});
  }
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

function page({ viewer = "hakim", answer = async () => ({ ok: true, status: 202, data: {} }) } = {}) {
  const elements = new Map(IDS.map((id) => [id, new FakeElement()]));
  const calls = [];
  const panel = livePanel({
    $: (id) => elements.get(id),
    doc: { createElement: (tag) => new FakeElement(tag) },
    call: async (path, options) => {
      calls.push({ path, ...options });
      return answer(path, options);
    },
    lang: () => "en",
    viewer: () => viewer,
    stopPath: (brewId, profile) => `/profiles/${profile}/brews/${brewId}/stop`,
    EventSourceImpl: FakeEventSource,
  });
  panel.start();
  return { $: (id) => elements.get(id), calls, panel, stream: FakeEventSource.last };
}

const readings = ($) => $("live-readings").children.map((child) => child.textContent);

test("the panel listens to the hub's stream and shows each new status", () => {
  const { $, stream } = page();
  assert.equal(stream.url, STREAM_PATH);
  assert.equal($("live").hidden, true);
  stream.send(BREWING);
  assert.equal($("live").hidden, false);
  assert.equal($("live-pour").textContent, "Pour 1 of 2");
  assert.deepEqual(readings($), ["Time left", "1:35", "Target temperature", "93 °C"]);
  assert.equal($("stop").hidden, false);
  stream.send({ ...BREWING, sequence: 14, pour: 2, water_ml: 240, target_temperature: "boiling point" });
  assert.deepEqual(readings($), ["Time left", "1:35", "Target temperature", "Boiling point"]);
  // An older status that arrives late is dropped.
  stream.send({ ...BREWING, sequence: 13 });
  assert.equal($("live-pour").textContent, "Pour 2 of 2");
  stream.send({ ...BREWING, sequence: 15, phase: "finished" });
  assert.equal($("live").hidden, true);
});

test("stale, the panel drops the numbers and says the machine stopped reporting", () => {
  const { $, stream } = page();
  stream.send(BREWING);
  stream.send(STALE);
  assert.equal($("live-stale").hidden, false);
  assert.match($("live-stale").textContent, /^The machine stopped reporting\. /);
  assert.equal($("live-readings").hidden, true);
  assert.deepEqual(readings($), []);
  assert.equal($("live-pour").hidden, true);
  stream.send({ ...BREWING, sequence: 14 });
  assert.equal($("live-stale").hidden, true);
  assert.equal(readings($).length, 4);
});

test("losing the hub hides the numbers until the stream is back", () => {
  const { $, stream } = page();
  stream.send(BREWING);
  stream.fail();
  assert.match($("live-stale").textContent, /lost the hub/);
  assert.deepEqual(readings($), []);
  // After a reconnect the first event is the status now, whatever its number.
  stream.send({ ...BREWING, sequence: 1 });
  assert.equal($("live-stale").hidden, true);
  assert.equal(readings($).length, 4);
});

test("Stop sends one stop for the person's own brew and says it was sent", async () => {
  let answered;
  const answer = () => new Promise((resolve) => (answered = resolve));
  const { $, stream, calls } = page({ answer });
  stream.send(BREWING);
  $("stop").tap();
  // The tap shows at once (NFR-19), and a second tap sends nothing more.
  assert.equal($("live-note").textContent, "Stopping…");
  assert.equal($("stop").disabled, true);
  $("stop").tap();
  answered({ ok: true, status: 202, data: {} });
  await settle();
  assert.deepEqual(calls, [{ path: "/profiles/hakim/brews/7/stop", method: "POST" }]);
  assert.equal($("live-note").textContent, "Stop sent. The machine is ending the brew.");
  assert.equal($("stop").hidden, true);
});

test("a stop the machine didn't take says to stop it at the machine, and Stop stays", async () => {
  const answer = async () => ({
    ok: false,
    status: 502,
    data: { error: { code: "brew_not_stopped", message: "Stop the brew at the machine now.", details: [] } },
  });
  const { $, stream, calls } = page({ answer });
  stream.send(BREWING);
  $("stop").tap();
  await settle();
  assert.equal(calls.length, 1, "never retried by itself");
  assert.equal($("live-note").textContent, "Stop the brew at the machine now.");
  assert.equal($("stop").hidden, false);
  assert.equal($("stop").disabled, false);
});

test("someone else's brew shows, with no Stop", () => {
  const { $, stream, calls } = page({ viewer: "brother" });
  stream.send(BREWING);
  assert.equal($("live").hidden, false);
  assert.equal($("stop").hidden, true);
  assert.equal($("live-hint").textContent, "Only the person whose brew this is can stop it here. Anyone can stop it on the Pi's screen.");
  $("stop").tap();
  assert.deepEqual(calls, []);
});

test("a page with no EventSource shows no panel and calls nothing", () => {
  const elements = new Map(IDS.map((id) => [id, new FakeElement()]));
  const panel = livePanel({
    $: (id) => elements.get(id),
    doc: { createElement: (tag) => new FakeElement(tag) },
    call: async () => assert.fail("must not call"),
    lang: () => "en",
    viewer: () => "hakim",
    stopPath: () => "/x",
    EventSourceImpl: null,
  });
  const saved = globalThis.EventSource;
  delete globalThis.EventSource;
  try {
    panel.start();
  } finally {
    if (saved !== undefined) globalThis.EventSource = saved;
  }
  assert.equal(elements.get("live").hidden, true);
});
