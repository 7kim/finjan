// The blind taste test (#102), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { liveView } from "../../src/finjan/api/i18n/live.js";
import { partners, resultLines, showBlindTest } from "../../src/finjan/api/iphone_app/blind_test.js";

globalThis.document = {
  createElement: (tag) => ({ tag, children: [], append(...given) { this.children.push(...given); } }),
};

const CHOICES = [
  { id: "r-1", name: "House", dripper: "omni", dose_g: 15 },
  { id: "r-2", name: "Sweet", dripper: "omni", dose_g: 15 },
  { id: "r-3", name: "Big", dripper: "omni", dose_g: 18 },
  { id: "r-4", name: "Bigger", dripper: "omni", dose_g: 18 },
];
const RESULT = { started_at: "2026-12-31T18:00:00Z", recipes: ["Sweet", "House"], scores: [3, 5] };
const cup = (brew_id = null, score = null) => ({ brew_id, score });
const running = (cups, next) => ({
  test: { recipes: ["House", "Sweet"], cups, next, recipe_id: next === null ? null : "blind-1-a", water_ml: 300 },
  choices: CHOICES,
  results: [],
});
const none = (results = []) => ({ test: null, choices: CHOICES, results });

function page(state) {
  const els = {};
  const $ = (id) => (els[id] ??= { children: [], replaceChildren(...given) { this.children = given; } });
  const hub = { state, refuse: null };
  const sent = [];
  const brews = [];
  let lang = "en";
  const call = async (path, { method = "GET", body } = {}) => {
    if (method !== "GET") sent.push({ path, method, body });
    if (method !== "GET" && hub.refuse) return { ok: false, status: 409, data: { error: { code: hub.refuse } } };
    if (method !== "GET") hub.after?.();
    return { ok: true, status: 200, data: hub.state };
  };
  const screen = showBlindTest({ call, $, lang: () => lang, problem() {}, onBrew: (one) => brews.push(one) });
  const all = (nodes) => nodes.flatMap((node) => [node, ...all(node.children)]);
  const shown = () => all($("blind-test-body").children);
  return {
    $, screen, hub, sent, brews, shown,
    words: () => shown().map(({ textContent }) => textContent).filter(Boolean),
    tap: (name) => shown().find(({ textContent, onclick }) => onclick && textContent === name).onclick(),
    speak: (to) => (lang = to),
  };
}

test("it offers only recipes that can be compared, and follows the first choice", async () => {
  const { screen, hub, sent, shown, tap, words } = page(none());
  await screen.open("hakim");
  const selects = () => shown().filter(({ tag }) => tag === "select");
  assert.deepEqual(selects()[1].children.map(({ value }) => value), ["r-2"]);
  const [first] = selects();
  first.value = "r-4";
  first.onchange();
  assert.equal(selects()[1].value, "r-3");
  hub.after = () => (hub.state = running([cup(), cup()], 0));
  await tap("Start the test");
  assert.deepEqual(sent, [{ path: "/phone/blind-test", method: "POST", body: { recipe_ids: ["r-4", "r-3"] } }]);
  assert.ok(words().includes("House or Sweet?"));
  assert.deepEqual(partners(CHOICES, "gone"), []);
});

test("Brew only hands the cup on, under its stand-in name", async () => {
  const { screen, sent, brews, tap } = page(running([cup(7, 4), cup()], 1));
  await screen.open("hakim");
  await tap("Brew Cup B");
  assert.deepEqual(brews, [{ name: "Cup B", recipe_id: "blind-1-a", water_ml: 300 }]);
  assert.deepEqual(sent, []);
});

test("the last rating shows which was which", async () => {
  const { screen, hub, sent, tap, words } = page(running([cup(7, 3), cup(8)], null));
  await screen.open("hakim");
  assert.ok(!words().some((line) => /was/.test(line) && /House/.test(line)));
  hub.after = () => (hub.state = none([RESULT]));
  await tap("5");
  assert.deepEqual(sent, [{ path: "/phone/brews/8/rating", method: "PUT", body: { score: 5 } }]);
  assert.deepEqual(words().slice(0, 4), [
    "Which was which", "Cup A was Sweet: 3 of 5", "Cup B was House: 5 of 5", "You liked House more.",
  ]);
  screen.leave();
  await screen.open("hakim");
  assert.ok(!words().includes("Which was which"));
  assert.ok(words().includes("Past tests"));
});

test("a rating given after the brew reveals it here too", async () => {
  const { screen, hub, words } = page(running([cup(7, 3), cup()], 1));
  await screen.open("hakim");
  hub.state = none([RESULT]);
  await screen.open("hakim");
  assert.equal(words()[0], "Which was which");
});

test("Stop gives no result, and a refusal says why", async () => {
  const { $, screen, hub, sent, tap, words } = page(running([cup(), cup()], 0));
  await screen.open("hakim");
  hub.refuse = "blind_test_not_now";
  await tap("Stop the test");
  assert.match($("blind-test-message").textContent, /can't be done now/);
  hub.refuse = null;
  hub.after = () => (hub.state = none());
  await tap("Stop the test");
  assert.deepEqual(sent.at(-1), { path: "/phone/blind-test", method: "DELETE", body: undefined });
  assert.ok(!words().includes("Which was which"));
});

test("both languages have the words, and a tie is said", async () => {
  const { screen, speak, words } = page(running([cup(7), cup()], 1));
  await screen.open("hakim");
  speak("ar");
  screen.redraw();
  assert.ok(words().includes("تحضير الكوب ب"));
  assert.equal(resultLines({ recipes: ["X", "Y"], scores: [4, 4] })[2], "You liked them the same.");
});

test("with nothing to compare it says what is missing", async () => {
  const { screen, words } = page({ test: null, choices: [], results: [] });
  await screen.open("hakim");
  assert.match(words()[0], /You need two recipes/);
});

test("the live panel shows a hidden cup's name and no numbers", () => {
  const status = {
    phase: "brewing", brew_id: 3, profile: "hakim", recipe_id: "blind-1-a", recipe_name: "Cup A",
    pour: null, pours: null, target_temperature: null, grams: null, seconds_left: null, stale: false,
  };
  const view = liveView(status, "en", { viewer: "hakim" });
  assert.deepEqual([view.recipe, view.canStop, view.rows], ["Cup A", true, []]);
  assert.match(view.pour, /hidden/);
});
