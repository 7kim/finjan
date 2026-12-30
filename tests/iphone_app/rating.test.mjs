// Tests for rating a cup in the iPhone web app after it brews, or skipping (#55).
//
// It loads app.js against the ids in index.html, with a fake fetch that answers
// like the hub, brews the phone's usual to the end and checks: the five scores
// and Skip show after a finished brew; one tap saves the score through the
// phone's own route, so the hub takes the profile from the phone's sign-in;
// Skip sends nothing and the next brew starts as before; and the panel reads in
// Arabic. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { canRate, ratingPath } from "../../src/finjan/api/iphone_app/rating.js";

const APP = new URL("../../src/finjan/api/iphone_app/", import.meta.url);

class FakeElement {
  constructor(tag, id) {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.value = "";
    this.checked = false;
    this.className = "";
    this.listeners = {};
    this.children = [];
    this.attributes = {};
  }
  addEventListener(kind, listener) {
    (this.listeners[kind] ??= []).push(listener);
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name] ?? null;
  }
  fire(kind) {
    for (const listener of this.listeners[kind] ?? []) listener({ preventDefault() {} });
  }
}

function fakePage() {
  const html = readFileSync(new URL("index.html", APP), "utf-8");
  const elements = new Map();
  for (const match of html.matchAll(/<(\w+)[^>]*\sid="([^"]+)"[^>]*>/g)) {
    const element = new FakeElement(match[1], match[2]);
    element.hidden = /\shidden[\s>]/.test(match[0]);
    elements.set(match[2], element);
  }
  // Every element marked with its words (#31), the same object when it has an id.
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
    marked,
    documentElement: { lang: "en", dir: "ltr" },
    querySelectorAll: (selector) =>
      marked.filter((el) => (selector === "[data-i18n]" ? el.dataset.i18n : el.dataset.i18nLabel)),
    getElementById: (id) => elements.get(id) ?? null,
    createElement: (tag) => new FakeElement(tag, null),
  };
}

const PHONE = {
  phone: { id: 3, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z", last_seen_at: "x" },
  profile: { id: "hakim", name: "Hakim", language: "en" },
  usual: { id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null },
};
const CUP = { id: 9, profile: "hakim", status: "finished", ok: true, grams: 241.5, seconds: 185 };
const FINISHED = {
  request_id: 4,
  profile: "hakim",
  recipe_id: "r-1",
  status: "done",
  position: null,
  message: null,
  ready_check_answer_by: null,
  brew: CUP,
};
const ITEMS = ["beans", "filter", "water", "cup"];

const answer = (status, body) => ({ ok: status < 400, status, json: async () => body });
const settle = () => new Promise((resolve) => setImmediate(resolve));

function hub({ phone = PHONE, finished = FINISHED, onRate = () => answer(200, {}) } = {}) {
  const calls = [];
  const fetch = async (url, options = {}) => {
    const method = options.method ?? "GET";
    calls.push({ url, method, ...options });
    if (method === "GET" && url === "/api/v1/phone") return answer(200, phone);
    if (method === "GET" && url.includes("/insights?")) return answer(503, null);
    if (method === "GET" && url === "/api/v1/machine") return answer(200, { connected: true, busy: false });
    if (method === "GET" && url.startsWith("/api/v1/profiles/")) {
      return answer(200, { recipes: [], last_sync: null, sort: "name", sort_note: null });
    }
    if (method === "PUT" && url.endsWith("/language")) return answer(200, {});
    if (method === "POST" && url === "/api/v1/phone/usual/brews") return answer(202, finished);
    if (method === "PUT" && url.endsWith("/rating")) return onRate(url, options);
    throw new Error(`unexpected call ${method} ${url}`);
  };
  return { calls, fetch };
}

async function brewTheUsual(fake) {
  const page = fakePage();
  globalThis.document = page;
  globalThis.fetch = fake.fetch;
  await import(`${new URL("app.js", APP)}?run=${Math.random()}`);
  await settle();
  await settle();
  const els = page.elements;
  assert.equal(els.get("rating").hidden, true, "no rating before a brew");
  els.get("brew").fire("click");
  for (const item of ITEMS) {
    els.get(`ready-${item}`).checked = true;
    els.get(`ready-${item}`).fire("change");
  }
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  return els;
}

const scores = (els) => els.get("rating-scores").children;
const ratings = (fake) => fake.calls.filter((call) => call.method === "PUT" && call.url.endsWith("/rating"));

test("the phone rates through its own route, never naming a profile", () => {
  assert.equal(ratingPath(9), "/phone/brews/9/rating");
  assert.equal(canRate(CUP), true);
  assert.equal(canRate({ ...CUP, profile: "guest" }), false);
});

test("after the usual brews, one tap rates the cup", async () => {
  const fake = hub();
  const els = await brewTheUsual(fake);
  assert.equal(els.get("result-title").textContent, "Finished");
  assert.equal(els.get("rating").hidden, false);
  assert.deepEqual(scores(els).map((button) => button.textContent), ["1", "2", "3", "4", "5"]);

  scores(els)[4].fire("click");
  assert.equal(scores(els)[4].getAttribute("aria-pressed"), "true");
  const [put] = ratings(fake);
  assert.equal(put.url, "/api/v1/phone/brews/9/rating");
  assert.deepEqual(JSON.parse(put.body), { score: 5 });
  assert.equal(put.headers["Finjan-Surface"], "iphone");
  assert.equal(put.credentials, "same-origin");
  await settle();
  assert.match(els.get("rating-note").textContent, /You gave this cup 5 out of 5/);
});

test("Skip sends nothing, and the next brew starts as before", async () => {
  const fake = hub();
  const els = await brewTheUsual(fake);
  els.get("rating-skip").fire("click");
  assert.equal(els.get("rating").hidden, true);
  els.get("done").fire("click");
  await settle();
  await settle();
  els.get("brew").fire("click");
  for (const item of ITEMS) {
    els.get(`ready-${item}`).checked = true;
    els.get(`ready-${item}`).fire("change");
  }
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.equal(fake.calls.filter((call) => call.method === "POST").length, 2);
  assert.equal(ratings(fake).length, 0);
});

test("another person's cup is refused by the hub, and the phone says it wasn't saved", async () => {
  const refused = { error: { code: "not_your_brew", message: "Someone else's." } };
  const fake = hub({ onRate: () => answer(403, refused) });
  const els = await brewTheUsual(fake);
  scores(els)[0].fire("click");
  await settle();
  assert.equal(els.get("rating-note").textContent, "Finjan couldn't save your rating. Tap a score to try again.");
});

test("on an Arabic profile the scores read in Arabic", async () => {
  const fake = hub({ phone: { ...PHONE, profile: { ...PHONE.profile, language: "ar" } } });
  const els = await brewTheUsual(fake);
  assert.equal(scores(els)[2].getAttribute("aria-label"), "3 من 5");
  scores(els)[2].fire("click");
  await settle();
  assert.match(els.get("rating-note").textContent, /3 من 5/);
  assert.doesNotMatch(els.get("rating-note").textContent, /[A-Za-z]/);
});
