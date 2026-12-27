// Tests for rating a cup on the Pi touchscreen after it brews, or skipping (#55).
//
// It loads screen.js against the ids in index.html, with a fake fetch that
// answers like the hub API, brews a recipe to the end and checks: the five
// scores and Skip show only after a finished brew; one tap saves the score for
// that brew, and shows at once; a second tap changes it; Skip sends nothing;
// a skipped or unsaved rating never holds up the next brew; and the panel reads
// in Arabic. Since #32 the Pi brews for the person who tapped their name, and
// the rating follows the brew. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { SCORES, canRate, ratingNote, ratingPath } from "../../src/finjan/api/pi_screen/rating.js";

const SCREEN = new URL("../../src/finjan/api/pi_screen/", import.meta.url);

class FakeElement {
  constructor(tag, id = null) {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.className = "";
    this.children = [];
    this.listeners = {};
    this.attributes = {};
    this.classList = { add() {}, toggle() {}, contains: () => false };
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  addEventListener(kind, listener) {
    (this.listeners[kind] ??= []).push(listener);
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name] ?? null;
  }
  tap() {
    for (const listener of this.listeners.click ?? []) listener({ preventDefault() {} });
  }
  tick() {
    this.checked = true;
    for (const listener of this.listeners.change ?? []) listener({});
  }
  find(predicate) {
    for (const child of this.children) {
      if (predicate(child)) return child;
      const inner = child.find?.(predicate);
      if (inner) return inner;
    }
    return null;
  }
}

function fakePage() {
  const html = readFileSync(new URL("index.html", SCREEN), "utf-8");
  const elements = new Map();
  for (const match of html.matchAll(/<(\w+)[^>]*\sid="([^"]+)"[^>]*>/g)) {
    const element = new FakeElement(match[1], match[2]);
    element.hidden = /\shidden[\s>]/.test(match[0]);
    elements.set(match[2], element);
  }
  const marked = [];
  for (const match of html.matchAll(/<(\w+)\s[^>]*data-i18n[^>]*>/g)) {
    const id = match[0].match(/\sid="([^"]+)"/)?.[1];
    const element = (id && elements.get(id)) || new FakeElement(match[1]);
    element.dataset = {
      i18n: match[0].match(/\sdata-i18n="([^"]+)"/)?.[1],
      i18nLabel: match[0].match(/\sdata-i18n-label="([^"]+)"/)?.[1],
    };
    element.setAttribute = (name, value) => (element[name] = value);
    marked.push(element);
  }
  return {
    elements,
    documentElement: { lang: "en", dir: "ltr" },
    querySelectorAll: (selector) =>
      marked.filter((el) => (selector === "[data-i18n]" ? el.dataset.i18n : el.dataset.i18nLabel)),
    getElementById: (id) => elements.get(id) ?? null,
    createElement: (tag) => new FakeElement(tag),
    addEventListener() {},
  };
}

const RECIPES = {
  recipes: [{ id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null }],
  last_sync: null,
};
const READY_ITEMS = ["beans", "filter", "water", "cup"];

function done(brew) {
  return { request_id: 4, status: "done", position: null, message: null, brew };
}

const FINISHED_CUP = {
  id: 41,
  profile: "hakim",
  status: "finished",
  failure: null,
  message: null,
  machine_reasons: [],
  grams: 240,
  seconds: 200,
  firmware_warning: null,
};

const json = (status, body) => ({ ok: status < 400, status, json: async () => body });
const settle = () => new Promise((resolve) => setImmediate(resolve));

const PROFILES = [
  { id: "hakim", name: "Hakim", role: "owner", keeps_data: true, language: "en", usual_recipe_id: null, favourite_recipe_ids: [] },
  { id: "brother", name: "Brother", role: "member", keeps_data: true, language: "en", usual_recipe_id: null, favourite_recipe_ids: [] },
  { id: "guest", name: "Guest", role: "guest", keeps_data: false, language: "en", usual_recipe_id: null, favourite_recipe_ids: [] },
];

function hub({ brew = FINISHED_CUP, onRate = () => json(200, {}) } = {}) {
  const calls = [];
  const fetch = async (url, options = {}) => {
    const method = options.method ?? "GET";
    calls.push({ url, method, ...options });
    if (url === "/api/v1/machine") return json(200, { busy: false, firmware_warning: null });
    if (url === "/api/v1/queue") return json(200, { busy: false, running: null, waiting: [] });
    if (url === "/api/v1/brews?limit=1") return json(200, { brews: [] });
    if (url === "/api/v1/profiles") return json(200, { profiles: PROFILES });
    if (url.endsWith("/rating") && method === "PUT") return onRate(url, options);
    const mine = url.match(/^\/api\/v1\/profiles\/(\w+)(\/[^?]*)?/);
    if (mine) {
      const [, id, rest = ""] = mine;
      const profile = PROFILES.find((one) => one.id === id);
      if (rest === "" && method === "GET") return json(200, profile);
      if (rest === "/recipes") return json(200, RECIPES);
      if (rest === "/language" && method === "PUT") return json(200, profile);
      if (rest === "/brews" && method === "POST") return json(202, done({ ...brew, profile: id }));
    }
    throw new Error(`unexpected call ${method} ${url}`);
  };
  return { calls, fetch };
}

const hasText = (node, text) =>
  node.textContent === text || node.children.some((child) => hasText(child, text));
const button = (page, list, name) =>
  page.elements.get(list).find((node) => node.tagName === "BUTTON" && hasText(node, name));

async function brewToTheEnd(fake, person = "Hakim") {
  const page = fakePage();
  globalThis.document = page;
  globalThis.fetch = fake.fetch;
  globalThis.setInterval = () => 0;
  await import(`${new URL("screen.js", SCREEN)}?run=${Math.random()}`);
  await settle();
  await settle();
  const $ = (id) => page.elements.get(id);
  assert.equal($("rating").hidden, true, "no rating before a brew");
  await brewAgain(page, person);
  return { $, page };
}

async function brewAgain(page, person = "Hakim") {
  const $ = (id) => page.elements.get(id);
  if (!$("who").hidden) {
    button(page, "people", person).tap();
    await settle();
    await settle();
  }
  button(page, "recipes", "House omni").tap();
  for (const item of READY_ITEMS) $(`confirm-ready-${item}`).tick();
  $("brew").tap();
  await settle();
  await settle();
}

const scores = ($) => $("rating-scores").children;
const ratings = (fake) => fake.calls.filter((call) => call.method === "PUT" && call.url.endsWith("/rating"));

test("the scores are 1 to 5, and only a finished cup of a person's own can be rated", () => {
  assert.deepEqual(SCORES, [1, 2, 3, 4, 5]);
  assert.equal(canRate(FINISHED_CUP), true);
  assert.equal(canRate({ ...FINISHED_CUP, status: "failed" }), false);
  assert.equal(canRate({ ...FINISHED_CUP, status: "started" }), false);
  assert.equal(canRate({ ...FINISHED_CUP, profile: "guest" }), false);
  assert.equal(canRate({ ...FINISHED_CUP, id: undefined }), false);
  assert.equal(canRate(null), false);
  assert.equal(ratingPath(41), "/brews/41/rating");
});

test("each line under the scores reads in English and Arabic", () => {
  assert.equal(ratingNote("idle", null), null);
  assert.equal(ratingNote("saving", 4), "Saving your rating…");
  assert.equal(ratingNote("saved", 4), "Thanks. You gave this cup 4 out of 5. Tap another score to change it.");
  assert.equal(ratingNote("failed", 4), "Finjan couldn't save your rating. Tap a score to try again.");
  for (const status of ["saving", "saved", "failed"]) {
    assert.doesNotMatch(ratingNote(status, 4, "ar"), /[A-Za-z]/, status);
  }
  assert.match(ratingNote("saved", 4, "ar"), /4 من 5/);
});

test("after a finished brew, one tap rates the cup for that brew", async () => {
  let saved;
  const answered = new Promise((resolve) => (saved = resolve));
  const fake = hub({ onRate: () => answered });
  const { $ } = await brewToTheEnd(fake);

  assert.equal($("result-title").textContent, "Finished");
  assert.equal($("rating").hidden, false);
  assert.deepEqual(scores($).map((button) => button.textContent), ["1", "2", "3", "4", "5"]);
  assert.equal(scores($)[0].getAttribute("aria-label"), "1 out of 5");
  assert.ok(scores($).every((button) => button.getAttribute("aria-pressed") === "false"));
  assert.equal(ratings(fake).length, 0, "nothing is sent before a tap");

  scores($)[3].tap();
  // The tapped score shows before the hub answers (NFR-19).
  assert.equal(scores($)[3].getAttribute("aria-pressed"), "true");
  assert.equal($("rating-note").textContent, "Saving your rating…");
  const [put] = ratings(fake);
  assert.equal(put.url, "/api/v1/brews/41/rating");
  assert.deepEqual(JSON.parse(put.body), { score: 4 });
  assert.equal(put.headers["Finjan-Surface"], "pi");

  saved(json(200, { brew_id: 41, profile: "hakim", recipe_id: "r-1", score: 4 }));
  await settle();
  assert.match($("rating-note").textContent, /You gave this cup 4 out of 5/);
  assert.equal($("done").hidden, false, "Done works whether or not the cup is rated");
});

test("a second tap changes the score, and only the newest answer counts", async () => {
  const answers = [];
  const fake = hub({ onRate: () => new Promise((resolve) => answers.push(resolve)) });
  const { $ } = await brewToTheEnd(fake);
  scores($)[1].tap();
  scores($)[4].tap();
  answers[1](json(200, {}));
  await settle();
  answers[0](json(500, null)); // the older tap's answer arrives last, and is dropped
  await settle();
  assert.deepEqual(ratings(fake).map((put) => JSON.parse(put.body).score), [2, 5]);
  assert.equal(scores($)[4].getAttribute("aria-pressed"), "true");
  assert.match($("rating-note").textContent, /5 out of 5/);
});

test("Skip hides the scores and sends nothing", async () => {
  const fake = hub();
  const { $ } = await brewToTheEnd(fake);
  $("rating-skip").tap();
  assert.equal($("rating").hidden, true);
  assert.equal(ratings(fake).length, 0);
  assert.equal($("done").hidden, false);
});

test("a skipped rating doesn't hold up the next brew", async () => {
  const fake = hub();
  const { $, page } = await brewToTheEnd(fake);
  $("rating-skip").tap();
  $("done").tap();
  // A finished brew goes back to "Who's brewing?" (#32), with no rating left on screen.
  assert.equal($("who").hidden, false);
  assert.equal($("rating").hidden, true);
  await brewAgain(page);
  // The next brew is asked for at once, and its cup is offered again once it finishes.
  const brews = fake.calls.filter((call) => call.url === "/api/v1/profiles/hakim/brews");
  assert.equal(brews.length, 2);
  assert.equal($("rating").hidden, false);
  assert.equal(ratings(fake).length, 0);
});

test("the brother's cup is rated for the brew, which is his", async () => {
  const fake = hub();
  const { $ } = await brewToTheEnd(fake, "Brother");
  assert.equal($("rating").hidden, false);
  scores($)[2].tap();
  const [put] = ratings(fake);
  // The route names only the brew: the hub rates it for the brew's own profile.
  assert.equal(put.url, "/api/v1/brews/41/rating");
  assert.deepEqual(JSON.parse(put.body), { score: 3 });
});

test("a rating the hub couldn't save says so, and a tap tries again", async () => {
  let tries = 0;
  const fake = hub({
    onRate: () => {
      tries += 1;
      if (tries === 1) throw new TypeError("offline");
      return json(200, {});
    },
  });
  const { $ } = await brewToTheEnd(fake);
  scores($)[2].tap();
  await settle();
  assert.equal($("rating-note").textContent, "Finjan couldn't save your rating. Tap a score to try again.");
  scores($)[2].tap();
  await settle();
  assert.match($("rating-note").textContent, /3 out of 5/);
});

test("a brew that didn't finish offers no rating", async () => {
  const fake = hub({ brew: { ...FINISHED_CUP, status: "stopped", stop_reason: "whole_beans", message: "Stopped." } });
  const { $ } = await brewToTheEnd(fake);
  assert.equal($("rating").hidden, true);
});

test("the scores follow the switch into Arabic", async () => {
  const fake = hub();
  const { $ } = await brewToTheEnd(fake);
  scores($)[4].tap();
  await settle();
  $("language").tap();
  await settle();
  assert.equal(scores($)[0].getAttribute("aria-label"), "1 من 5");
  assert.equal(scores($)[4].getAttribute("aria-pressed"), "true", "the score stays tapped");
  assert.match($("rating-note").textContent, /5 من 5/);
  assert.doesNotMatch($("rating-note").textContent, /[A-Za-z]/);
});
