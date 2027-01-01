// Tests for changing a recipe's dose and ratio for one cup (#171).
//
// It loads app.js against the ids in index.html, with a fake fetch that answers
// like the hub, and checks: each tap asks the hub, an answer outside the limits
// turns Brew once and Save off with the reason shown, Brew once goes to
// Confirm with the changed numbers, and Save as new opens the editor on them.
// Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { adjustLines, adjustPath } from "../../src/finjan/api/i18n/adjust.js";
import { oneTimeLines } from "../../src/finjan/api/i18n/strings.js";

const APP = new URL("../../src/finjan/api/iphone_app/", import.meta.url);

// The page's clock: each tap comes a second after the last, unless the test says how long.
let clock = 0;
performance.now = () => clock;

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
  fire(kind, after = 1000) {
    clock += after;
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
  phone: { id: 3, profile: "hakim", signed_in_at: "x", last_seen_at: "x" },
  profile: { id: "hakim", name: "Hakim", language: "en" },
  usual: { id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null },
};
const RECIPE = { id: "r-1", name: "House omni", dripper: "omni", brewable: true, favourite: false };

/** The hub's answer for one dose and ratio: a 40 ml and a 200 ml pour at 15 g, 1:16. */
function found(dose = 15, asked = 16, bag = null, ice = 0) {
  const ratio = Math.round(asked * (1 - ice / 100) * 2) / 2;
  const factor = (dose * ratio) / 240;
  const pours = [40, 200].map((saved) => ({
    saved_ml: saved,
    exact_ml: Math.round(saved * factor * 10) / 10,
    water_ml: Math.round(saved * factor),
  }));
  const pour = { temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 0 };
  return {
    name: "House omni",
    settings: {
      dripper: "omni",
      dose_g: dose,
      ratio,
      grind: 50,
      grinder_speed_rpm: 90,
      pours: pours.map(({ water_ml }) => ({ ...pour, water_ml, agitate_before: false, agitate_after: false })),
      bypass: null,
      ice_g: Math.round(dose * (asked - ratio)),
    },
    water_ml: dose * ratio,
    pours,
    problems: dose > 18 ? ["dose is 19 g; the most is 18 g"] : [],
    bag_dose_g: bag,
  };
}

const answer = (status, body) => ({ ok: status < 400, status, json: async () => body });
const settle = async () => {
  for (let turn = 0; turn < 3; turn += 1) await new Promise((resolve) => setImmediate(resolve));
};

async function openApp({ bag = null, decaf = null } = {}) {
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const method = options.method ?? "GET";
    calls.push({ url, method, body: options.body ? JSON.parse(options.body) : null });
    if (url === "/api/v1/phone") return answer(200, PHONE);
    if (url === "/api/v1/phone/brews") return answer(202, { request_id: 4, status: "waiting", position: 1 });
    if (url.includes("/decaf?") && decaf) return answer(200, decaf);
    if (url === "/api/v1/beans/in-use") return answer(200, { bags: [] });
    if (url.endsWith("/caffeine-cut-off")) return answer(200, {});
    if (url.includes("/one-time")) {
      const query = new URL(url, "http://hub").searchParams;
      return answer(200, found(Number(query.get("dose_g") ?? 15), Number(query.get("ratio") ?? 16), bag, Number(query.get("ice_percent") ?? 0)));
    }
    if (url.includes("/recipes?")) {
      return answer(200, { recipes: [RECIPE], last_sync: null, sort: "name", sort_note: null });
    }
    return answer(503, null);
  };
  const page = fakePage();
  globalThis.document = page;
  await import(`${new URL("app.js", APP)}?run=${Math.random()}`);
  await settle();
  const els = page.elements;
  return { els, calls, tap: async (id) => (els.get(id).onclick?.(), els.get(id).fire("click"), await settle()) };
}

async function openAdjust(app) {
  const [item] = app.els.get("recipes").children;
  item.children.find((child) => child.textContent === "Change or make iced").fire("click");
  await settle();
  assert.equal(app.els.get("adjust").hidden, false);
}

test("the numbers go to the hub, and each pour says what rounding did", () => {
  assert.equal(adjustPath("hakim", "r/1"), "/profiles/hakim/recipes/r%2F1/one-time");
  assert.equal(adjustPath("hakim", "r-1", { dose_g: 12, ratio: 15.5 }).split("?")[1], "dose_g=12&ratio=15.5");
  assert.deepEqual(adjustLines(found(13, 16), "en"), [
    "Pour 1: 35 ml (rounded from 34.7 ml)",
    "Pour 2: 173 ml (rounded from 173.3 ml)",
    "Total water: 208 ml",
  ]);
  assert.deepEqual(oneTimeLines({ one_time: true, settings: { dose_g: 12, ratio: 15 } }), [
    "For this cup only: 12 g at 1:15",
  ]);
  assert.deepEqual(oneTimeLines({ one_time: false, settings: { dose_g: 12, ratio: 15 } }), []);
});

test("Brew once sends the changed numbers after Confirm", async () => {
  const app = await openApp();
  await openAdjust(app);
  await app.tap("adjust-less-dose");
  await app.tap("adjust-less-ratio");
  assert.equal(app.els.get("adjust-dose").textContent, "14 g");
  assert.equal(app.els.get("adjust-ratio").textContent, "1:15.5");
  await app.tap("adjust-brew");
  assert.equal(app.els.get("check").hidden, false);
  assert.equal(app.els.get("check-change").textContent, "For this cup only: 14 g at 1:15.5");
  assert.equal(app.calls.filter((call) => call.method === "POST").length, 0, "nothing brews yet");
  await app.tap("check-brew");
  const [post] = app.calls.filter((call) => call.method === "POST");
  assert.equal(post.url, "/api/v1/phone/brews");
  assert.equal(post.body.recipe_id, "r-1");
  assert.deepEqual(post.body.one_time, { dose_g: 14, ratio: 15.5, ice_percent: 0 });
});

test("a recipe in the list brews as saved in two taps: Brew, then Confirm (#251)", async () => {
  const app = await openApp({ bag: 11 });
  const [item] = app.els.get("recipes").children;
  item.children.find((child) => child.textContent === "Brew").fire("click");
  await settle();
  assert.equal(app.els.get("check-recipe").textContent, "House omni");
  assert.match(app.els.get("check-cup").textContent, /^15 g of coffee.*93 °C$/);
  assert.equal(app.els.get("check-change").hidden, true);
  await app.tap("check-brew");
  const [post, ...more] = app.calls.filter((call) => call.method === "POST");
  assert.equal(more.length, 0);
  assert.equal(post.url, "/api/v1/phone/brews");
  assert.deepEqual(post.body, {
    recipe_id: "r-1",
    one_time: null,
    ready: { said_by: "person", in_place: ["beans", "filter", "water", "cup"] },
  });
});

test("Make it iced swaps water for ice, and the Confirm screen names the ice", async () => {
  const app = await openApp();
  await openAdjust(app);
  assert.equal(app.els.get("adjust-ice-row").hidden, true);
  await app.tap("adjust-ice-toggle");
  assert.equal(app.els.get("adjust-ice").textContent, "40%");
  assert.equal(app.els.get("adjust-ratio").textContent, "1:16", "the ratio tapped still counts the ice");
  await app.tap("adjust-less-ice");
  assert.equal(app.els.get("adjust-ice").textContent, "35%");
  assert.match(app.els.get("adjust-lines").children.map((line) => line.textContent).join("|"), /Ice you put in the cup: 83 g/);
  await app.tap("adjust-brew");
  assert.equal(app.els.get("ready-cup-text").textContent, "A cup with 83 g of ice under the dripper");
  assert.equal(app.els.get("check-change").textContent, "For this cup only: 15 g at 1:10.5 · 83 g of ice");
  await app.tap("check-brew");
  const [post] = app.calls.filter((call) => call.method === "POST");
  assert.deepEqual(post.body.one_time, { dose_g: 15, ratio: 16, ice_percent: 35 });
});

test("an iced recipe is saved with its ice and a name that says so, and can go hot again", async () => {
  const app = await openApp();
  await openAdjust(app);
  await app.tap("adjust-ice-toggle");
  await app.tap("adjust-ice-toggle");
  assert.equal(app.els.get("adjust-ice-row").hidden, true);
  await app.tap("adjust-ice-toggle");
  await app.tap("adjust-save");
  assert.equal(app.els.get("field-name").value, "House omni, iced");
  assert.equal(String(app.els.get("field-ice_g").value), "98");
});

test("outside the limits, the reason shows and nothing can be brewed or saved", async () => {
  const app = await openApp();
  await openAdjust(app);
  for (let tap = 0; tap < 4; tap += 1) await app.tap("adjust-more-dose");
  assert.match(app.els.get("adjust-problem").textContent, /outside the machine's limits.*most is 18 g/);
  assert.equal(app.els.get("adjust-brew").disabled, true);
  assert.equal(app.els.get("adjust-save").disabled, true);
  await app.tap("adjust-less-dose");
  assert.equal(app.els.get("adjust-problem").hidden, true);
  assert.equal(app.els.get("adjust-brew").disabled, false);
});

test("Save as new opens the editor on the changed settings", async () => {
  const app = await openApp();
  await openAdjust(app);
  await app.tap("adjust-less-dose");
  await app.tap("adjust-save");
  assert.equal(app.els.get("editor").hidden, false);
  assert.equal(String(app.els.get("field-dose_g").value), "14");
});

test("a bag too low for the usual is offered on its Confirm screen", async () => {
  const app = await openApp({ bag: 11 });
  await app.tap("brew");
  assert.equal(app.els.get("check-bag").textContent, "Use the 11 g left in the bag");
  await app.tap("check-bag");
  assert.equal(app.els.get("adjust-dose").textContent, "11 g");
  assert.equal(app.els.get("adjust-bag").hidden, true, "already used");
});

test("after the cut-off the Confirm screen suggests decaf, and Confirm is never held back (#78)", async () => {
  const decaf = { suggest: true, cut_off_hour: 15, bag_id: 4, bag_name: "Swiss Water" };
  const app = await openApp({ decaf });
  await app.tap("brew");
  assert.match(app.els.get("decaf-note").textContent, /past your 15:00 caffeine cut-off.*Swiss Water/);
  assert.equal(app.els.get("check-brew").disabled, false);
  await app.tap("decaf-use");
  const [put] = app.calls.filter((call) => call.method === "PUT");
  assert.deepEqual([put.url, put.body.bag_id], ["/api/v1/beans/in-use", 4]);
  assert.equal(app.els.get("decaf-note").hidden, true);
});

test("with no decaf bag there is a line and no button, and before the cut-off nothing (#78)", async () => {
  const late = await openApp({ decaf: { suggest: true, cut_off_hour: 15, bag_id: null, bag_name: null } });
  await late.tap("brew");
  assert.equal(late.els.get("decaf-note").hidden, false);
  assert.equal(late.els.get("decaf-use").hidden, true);
  const early = await openApp({ decaf: { suggest: false, cut_off_hour: 15, bag_id: null, bag_name: null } });
  await early.tap("brew");
  assert.equal(early.els.get("decaf-note").hidden, true);
});

test("each person sets their own cut-off hour (#78)", async () => {
  const app = await openApp();
  const hours = app.els.get("cut-off-hour");
  assert.equal(hours.children[0].textContent, "Never");
  assert.equal(hours.children.at(-1).textContent, "23:00");
  hours.value = "15";
  await hours.onchange();
  const [put] = app.calls.filter((call) => call.method === "PUT");
  assert.deepEqual([put.url, put.body], ["/api/v1/profiles/hakim/caffeine-cut-off", { hour: 15 }]);
  assert.equal(app.els.get("cut-off-note").textContent, "Saved.");
});
