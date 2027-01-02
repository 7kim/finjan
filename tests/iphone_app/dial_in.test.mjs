// Dial in a bean (#93), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { cupLine, startingRecipes } from "../../src/finjan/api/i18n/dial_in_lines.js";
import { showDialIn } from "../../src/finjan/api/iphone_app/dial_in.js";

globalThis.document = {
  createElement: (tag) => ({
    tag,
    children: [],
    append(...given) {
      this.children.push(...given);
    },
  }),
};

const POUR = { water_ml: 240, temperature: 92, pattern: "spiral", flow_ml_s: 3, pause_s: 0 };
const recipe = (grind) => ({
  dripper: "omni", dose_g: 15, ratio: 16, grind, grinder_speed_rpm: 90, pours: [POUR], bypass: null,
});
const next = (grind) => ({
  recipe_id: "r-1", name: "House omni", recipe: recipe(grind), water_ml: 240, by: grind - 50,
});
const cup = (grind, brew_id = null, score = null) => ({ grind, brew_id, score });
const running = (cups, more = {}) => ({
  dial_in: { bean: "Guji", bag_id: 1, of: 3, cups, next: null, best: null, ...more },
});
const RATED = [cup(50, 1, 3), cup(46, 2, 5), cup(42, 3, 4)];

function page(dialIn, bag = { id: 1, name: "Guji", grams_left: 250, in_use: true }) {
  const els = {};
  const $ = (id) =>
    (els[id] ??= { children: [], replaceChildren(...given) { this.children = given; } });
  const hub = { state: dialIn, refuse: null };
  const sent = [];
  const brews = [];
  let lang = "en";
  const call = async (path, { method = "GET", body } = {}) => {
    if (method !== "GET") sent.push({ path, method, body });
    if (method !== "GET" && hub.refuse) {
      return { ok: false, status: 409, data: { error: { code: hub.refuse } } };
    }
    if (method !== "GET") hub.after?.();
    if (path === "/beans") return { ok: true, status: 200, data: { bags: bag ? [bag] : [] } };
    if (path.endsWith("/recipes")) {
      const recipes = [
        { id: "x", name: "Pod", brewable: true, dripper: "xpod" },
        { id: "r-1", name: "House omni", brewable: true, dripper: "omni" },
      ];
      return { ok: true, status: 200, data: { recipes } };
    }
    if (path.endsWith("/dial-in/recipe")) return { ok: true, status: 201, data: { name: "Guji" } };
    return { ok: true, status: 200, data: hub.state };
  };
  const screen = showDialIn({ call, $, lang: () => lang, problem() {}, onBrew: (one) => brews.push(one) });
  const all = (nodes) => nodes.flatMap((node) => [node, ...all(node.children)]);
  const shown = () => all($("dial-in-body").children);
  return {
    $, screen, hub, sent, brews,
    words: () => shown().map(({ textContent }) => textContent).filter(Boolean),
    tap: (name) => shown().find(({ textContent, onclick }) => onclick && textContent === name).onclick(),
    speak: (to) => (lang = to),
  };
}

test("it starts from a recipe that takes beans, on the bag in use", async () => {
  const { screen, hub, sent, words, tap } = page({ dial_in: null });
  await screen.open("hakim");
  assert.ok(words().includes("House omni"));
  assert.ok(!words().includes("Pod"));
  hub.after = () => (hub.state = running([cup(50)], { next: next(50) }));
  await tap("Start the test cups");
  assert.deepEqual(sent, [{ path: "/phone/dial-in", method: "POST", body: { recipe_id: "r-1" } }]);
  assert.ok(words().includes("Brew cup 1 of 3"));
  assert.deepEqual(startingRecipes([{ brewable: false, dripper: "omni" }]), []);
});

test("with no bag in use there is nothing to start", async () => {
  const { screen, words } = page({ dial_in: null }, null);
  await screen.open("hakim");
  assert.deepEqual(words(), ["No bag is in use. Add or choose one under Beans first."]);
});

test("each cup is a card that says what changes, and Confirm only hands it on", async () => {
  const { screen, sent, brews, words, tap } = page(
    running([cup(50, 1, 3), cup(46)], { next: next(46) }),
  );
  await screen.open("hakim");
  assert.ok(words().includes("Only the grind changes: 50 to 46, finer"));
  await tap("Confirm");
  assert.equal(brews[0].recipe.grind, 46);
  assert.deepEqual(sent, []);
});

test("another bag in use offers no brew", async () => {
  const other = { id: 2, name: "Other", grams_left: 9, in_use: true };
  const { screen, words } = page(running([cup(50)], { next: next(50) }), other);
  await screen.open("hakim");
  assert.ok(words().includes("Another bag is in use now. Under Beans, choose Guji to go on."));
  assert.ok(!words().includes("Confirm"));
});

test("a cup is rated here when it wasn't after its brew", async () => {
  const { screen, hub, sent, words, tap } = page(running([cup(50, 7)]));
  await screen.open("hakim");
  hub.after = () => (hub.state = running([cup(50, 7, 4), cup(46)], { next: next(46) }));
  await tap("4");
  assert.deepEqual(sent, [{ path: "/phone/brews/7/rating", method: "PUT", body: { score: 4 } }]);
  assert.ok(words().includes("Brew cup 2 of 3"));
});

test("the best is saved only on Confirm, and a refusal says why", async () => {
  const { $, screen, hub, sent, words, tap } = page(running(RATED, { best: 1 }));
  await screen.open("hakim");
  assert.ok(words().includes("The best was cup 2: grind 46, rated 5 of 5"));
  assert.equal(sent.length, 0);
  hub.refuse = "dial_in_not_now";
  await tap("Confirm");
  assert.match($("dial-in-message").textContent, /can't be done now/);
  hub.refuse = null;
  hub.after = () => (hub.state = { dial_in: null });
  await tap("Confirm");
  assert.equal(sent.at(-1).path, "/phone/dial-in/recipe");
  assert.equal(words()[0], "Saved as Guji, under Recipes you made.");
  assert.equal($("dial-in-message").hidden, true);
});

test("Stop saves nothing, and both languages have the words", async () => {
  const { screen, hub, sent, tap, words, speak } = page(running(RATED, { best: 1 }));
  await screen.open("hakim");
  speak("ar");
  screen.redraw();
  assert.ok(words().includes("حفظ وصفة هذه الحبوب"));
  speak("en");
  screen.redraw();
  hub.after = () => (hub.state = { dial_in: null });
  await tap("Stop the dial-in");
  assert.deepEqual(sent, [{ path: "/phone/dial-in", method: "DELETE", body: undefined }]);
  assert.equal(cupLine(cup(50), 0), "Cup 1: grind 50, still to brew");
});
