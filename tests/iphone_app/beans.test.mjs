// Tests for the shared beans on the iPhone (#51): the panel, the add-a-bag form and their words.
//
// The logic is plain functions; the panel runs against a small fake page built
// from the ids in index.html, with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  bagDraftFromForm,
  bagSaveProblem,
  newBagForm,
  offeredBag,
  shownBags,
  stockLine,
} from "../../src/finjan/api/iphone_app/beans_logic.js";
import { bagLine, bagStatus } from "../../src/finjan/api/i18n/strings.js";
import { showBeans } from "../../src/finjan/api/iphone_app/beans.js";
import { localProblems } from "../../src/finjan/api/iphone_app/editor_logic.js";

const BAG = {
  id: 1,
  name: "Ethiopia Guji",
  origin: "Guji",
  roast_date: "2026-12-20",
  weight_g: 250,
  grams_left: 205,
  price: 65.5,
  added_by: "hakim",
  added_at: "2026-12-27T07:00:00Z",
  in_use: true,
  low: false,
  brews: 3,
  rest_from_days: 7,
  rest_to_days: 30,
  status: "ready",
  ready_from: "2026-12-27",
  ready_until: "2027-01-19",
};
const NO_REST = { rest_from_days: null, rest_to_days: null, status: "unknown", ready_from: null, ready_until: null };
const SECOND = { ...BAG, id: 2, name: "Kenya AA", in_use: false, roast_date: null, grams_left: 250, ...NO_REST };
const STOCK = { bags: [BAG, SECOND], in_use_bag_id: 1, offered_bag_id: 1, grams_left: 205, low: false, low_below_g: 50 };
const EMPTY = { bags: [], in_use_bag_id: null, offered_bag_id: null, grams_left: null, low: false, low_below_g: 50 };

test("the panel's line names the bag in use and what it has left", () => {
  assert.deepEqual(stockLine(STOCK, "en"), { text: "In use: Ethiopia Guji, 205 g left", low: false });
  assert.deepEqual(stockLine(STOCK, "ar"), { text: "المستخدم الآن: Ethiopia Guji، المتبقي 205 غ", low: false });
});

test("a low bag says so in words, not only in colour", () => {
  const low = { ...STOCK, bags: [{ ...BAG, grams_left: 40, low: true }, SECOND], low: true };
  assert.deepEqual(stockLine(low, "en"), { text: "Running low: 40 g left in Ethiopia Guji", low: true });
  assert.match(stockLine(low, "ar").text, /أوشك على النفاد/);
});

test("with no bag, the panel says how to start", () => {
  assert.equal(stockLine(EMPTY, "en").low, false);
  assert.match(stockLine(EMPTY, "en").text, /^No bags yet/);
  assert.match(stockLine(EMPTY, "ar").text, /لا توجد أكياس/);
});

test("each bag shows what it has left of its weight, and its roast date when known", () => {
  assert.equal(bagLine(BAG, "en"), "205 g of 250 g left · Roasted 20 Dec 2026");
  assert.equal(bagLine(SECOND, "en"), "250 g of 250 g left");
  assert.doesNotMatch(bagLine(BAG, "ar"), /[\u0660-\u0669]/, "Western digits in Arabic too");
});

test("the form sends what was typed, and only name and weight are needed", () => {
  const { draft, problems } = bagDraftFromForm(
    { name: " Ethiopia Guji ", origin: "", roast_date: "2026-12-20", weight_g: "250", price: "" },
    "brother",
  );
  assert.deepEqual(problems, []);
  assert.deepEqual(draft, {
    name: "Ethiopia Guji",
    weight_g: 250,
    origin: null,
    variety: null,
    process: null,
    roast_date: "2026-12-20",
    price: null,
    rest_from_days: null,
    rest_to_days: null,
    profile_id: "brother",
  });
  assert.equal(newBagForm().weight_g, "250");
});

test("the form catches a missing name and a weight that isn't a number", () => {
  const { problems } = bagDraftFromForm({ ...newBagForm(), weight_g: "lots", price: "abc" }, "hakim");
  assert.deepEqual(
    problems.map((p) => p.field),
    ["name", "weight_g", "price"],
  );
  assert.equal(localProblems(problems, "ar").get("name"), "املأ هذا الحقل.");
});

test("an Arabic keyboard's digits count as numbers", () => {
  const { draft } = bagDraftFromForm({ ...newBagForm(), name: "بن", weight_g: "٢٥٠" }, "hakim");
  assert.equal(draft.weight_g, 250);
});

test("the hub's refusal shows Finjan's words next to each field, in both languages", () => {
  const refused = {
    data: {
      error: {
        code: "bean_bag_invalid",
        fields: [
          { field: "weight_g", message: "must be more than 0 g" },
          { field: "roast_date", message: "can't be in the future" },
        ],
      },
    },
  };
  const en = bagSaveProblem(refused, "en");
  assert.equal(en.fields.get("weight_g"), "Type a weight above 0 g, up to 5000 g.");
  assert.equal(en.fields.get("roast_date"), "The roast date can't be in the future.");
  assert.match(bagSaveProblem(refused, "ar").fields.get("weight_g"), /[\u0600-\u06ff]/);
  const unreachable = bagSaveProblem(null, "en");
  assert.equal(unreachable.fields.size, 0);
  assert.equal(unreachable.message, "Finjan couldn't save that. Try again.");
});

// --- The panel, on a fake page ------------------------------------------------------

class FakeElement {
  constructor(tag, id = null) {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.value = "";
    this.className = "";
    this.children = [];
    this.listeners = {};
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
  click() {
    if (this.onclick) return this.onclick();
    return Promise.all((this.listeners.click ?? []).map((listener) => listener()));
  }
}

function fakePage() {
  const html = readFileSync(new URL("../../src/finjan/api/iphone_app/index.html", import.meta.url), "utf-8");
  const elements = new Map();
  for (const match of html.matchAll(/<(\w+)[^>]*\sid="([^"]+)"[^>]*>/g)) {
    elements.set(match[2], new FakeElement(match[1], match[2]));
  }
  globalThis.document = { createElement: (tag) => new FakeElement(tag), activeElement: null };
  return (id) => {
    const found = elements.get(id);
    if (!found) throw new Error(`no #${id} on the page`);
    return found;
  };
}

function fakeHub(routes) {
  const calls = [];
  const call = async (path, options = {}) => {
    const method = options.method ?? "GET";
    calls.push({ path, method, body: options.body });
    const route = routes[`${method} ${path}`];
    if (!route) throw new Error(`unexpected ${method} ${path}`);
    return route(options.body);
  };
  return { calls, call };
}

function panel(routes) {
  const $ = fakePage();
  const hub = fakeHub(routes);
  const views = [];
  let homes = 0;
  const beans = showBeans({
    call: hub.call,
    $,
    profileId: "hakim",
    lang: () => "en",
    show: (view) => views.push(view),
    home: () => {
      homes += 1;
    },
  });
  return { $, hub, views, beans, homes: () => homes };
}

test("the panel shows every bag, with the one in use marked and a button on the others", async () => {
  const { $, beans } = panel({ "GET /beans": () => ({ ok: true, data: STOCK }) });
  await beans.loaded;
  assert.equal($("beans-line").textContent, "In use: Ethiopia Guji, 205 g left");
  assert.equal($("beans-line").className, "note");
  const [first, second] = $("bags").children;
  assert.equal(first.children.at(-1).textContent, "In use");
  assert.equal(second.children.at(-1).textContent, "Use this bag");
  assert.equal($("field-low_grams").value, "50");
});

test("a low bag in use shows the warning", async () => {
  const low = { ...STOCK, bags: [{ ...BAG, grams_left: 30, low: true }, SECOND], low: true };
  const { $, beans } = panel({ "GET /beans": () => ({ ok: true, data: low }) });
  await beans.loaded;
  assert.equal($("beans-line").className, "note warning");
  assert.equal($("beans-line").textContent, "Running low: 30 g left in Ethiopia Guji");
});

test("Use this bag chooses it for every brew, as this phone's person", async () => {
  const chosen = {
    ...STOCK,
    in_use_bag_id: 2,
    bags: [{ ...BAG, in_use: false }, { ...SECOND, in_use: true }],
  };
  const { $, hub, beans } = panel({
    "GET /beans": () => ({ ok: true, data: STOCK }),
    "PUT /beans/in-use": () => ({ ok: true, data: chosen }),
  });
  await beans.loaded;
  await $("bags").children[1].children.at(-1).click();
  assert.deepEqual(hub.calls.at(-1), {
    path: "/beans/in-use",
    method: "PUT",
    body: { bag_id: 2, profile_id: "hakim" },
  });
  assert.equal($("beans-line").textContent, "In use: Kenya AA, 250 g left");
});

test("adding a bag sends the typed fields and goes back home", async () => {
  const { $, hub, beans, views, homes } = panel({
    "GET /beans": () => ({ ok: true, data: EMPTY }),
    "POST /beans/bags": () => ({ ok: true, data: BAG }),
  });
  await beans.loaded;
  assert.match($("beans-line").textContent, /^No bags yet/);
  await $("add-bag").click();
  assert.deepEqual(views, ["bag"]);
  $("bag-field-name").value = "Ethiopia Guji";
  $("bag-field-origin").value = "Guji";
  $("bag-field-variety").value = " Geisha ";
  $("bag-field-roast_date").value = "2026-12-20";
  $("bag-field-weight_g").value = "250";
  $("bag-field-price").value = "65.5";
  $("bag-field-rest_from_days").value = "7";
  $("bag-field-rest_to_days").value = "30";
  await $("bag-save").click();
  assert.deepEqual(hub.calls.at(-1).body, {
    name: "Ethiopia Guji",
    weight_g: 250,
    origin: "Guji",
    variety: "Geisha",
    process: null,
    roast_date: "2026-12-20",
    price: 65.5,
    rest_from_days: 7,
    rest_to_days: 30,
    profile_id: "hakim",
  });
  assert.equal(homes(), 1);
});

test("a bag the hub refuses stays open, with the problem next to its field", async () => {
  const { $, beans, homes } = panel({
    "GET /beans": () => ({ ok: true, data: EMPTY }),
    "POST /beans/bags": () => ({
      ok: false,
      data: { error: { code: "bean_bag_invalid", fields: [{ field: "weight_g", message: "x" }] } },
    }),
  });
  await beans.loaded;
  await $("add-bag").click();
  $("bag-field-name").value = "Ethiopia Guji";
  $("bag-field-weight_g").value = "0";
  await $("bag-save").click();
  assert.equal(homes(), 0);
  assert.equal($("bag-error-weight_g").hidden, false);
  assert.equal($("bag-error-weight_g").textContent, "Type a weight above 0 g, up to 5000 g.");
  assert.equal($("bag-error-name").hidden, true);
});

test("the low level saves, and says what it is now", async () => {
  const { $, hub, beans } = panel({
    "GET /beans": () => ({ ok: true, data: STOCK }),
    "PUT /beans/low-level": (body) => ({ ok: true, data: { ...STOCK, low_below_g: body.grams } }),
  });
  await beans.loaded;
  $("field-low_grams").value = "80";
  await $("low-save").click();
  assert.deepEqual(hub.calls.at(-1).body, { grams: 80, profile_id: "hakim" });
  assert.equal($("low-note").textContent, "Saved. Finjan warns below 80 g.");
  $("field-low_grams").value = "a lot";
  await $("low-save").click();
  assert.equal($("error-low_grams").textContent, "Type a level from 0 to 5000 g.");
});

test("a hub it can't read leaves a plain line, and no bags", async () => {
  const { $, beans } = panel({});
  await beans.loaded;
  assert.equal($("beans-message").hidden, false);
  assert.equal($("beans-message").textContent, "Finjan couldn't read the beans just now.");
});

// --- Resting and the oldest first (#52) -----------------------------------------------

test("a bag's status names its dates, or says why it is unknown", () => {
  assert.equal(bagStatus(BAG, "en"), "Ready: 27 Dec 2026 to 19 Jan 2027");
  assert.equal(bagStatus({ ...BAG, status: "resting" }, "en"), "Resting: ready from 27 Dec 2026");
  assert.equal(bagStatus({ ...BAG, status: "past" }, "en"), "Past its range: 27 Dec 2026 to 19 Jan 2027");
  assert.equal(bagStatus(SECOND, "en"), "Rest unknown: no roast date");
  assert.equal(bagStatus({ ...SECOND, roast_date: "2026-12-20" }, "en"), "Rest unknown: no resting range");
});

test("bags sort and filter by status, and the hub's list stays as it was", () => {
  const bags = ["past", "unknown", "resting", "ready", "past"].map((status, id) => ({ id, status }));
  const ids = (sort, filter) => shownBags(bags, sort, filter).map((bag) => bag.id);
  assert.deepEqual(ids("roast", "all"), [0, 1, 2, 3, 4]);
  assert.deepEqual(ids("status", "all"), [3, 0, 4, 2, 1]);
  assert.deepEqual(ids("status", "past"), [0, 4]);
  assert.deepEqual(ids("roast", "ready"), [3]);
  assert.deepEqual(bags.map((bag) => bag.id), [0, 1, 2, 3, 4]);
});

test("the panel offers the oldest rested bag, and one tap uses it", async () => {
  const waiting = { ...STOCK, offered_bag_id: 2 };
  const { $, hub, beans } = panel({
    "GET /beans": () => ({ ok: true, data: waiting }),
    "PUT /beans/in-use": () => ({ ok: true, data: { ...waiting, in_use_bag_id: 2 } }),
  });
  await beans.loaded;
  assert.equal(offeredBag(STOCK), null); // it is already in use
  assert.equal($("beans-offer").textContent, "Use next: Kenya AA, the oldest that has finished resting.");
  await $("beans-offer-use").click();
  assert.deepEqual(hub.calls.at(-1).body, { bag_id: 2, profile_id: "hakim" });
  assert.equal($("beans-offer").hidden, true);
});

test("a filter with no bags says so, and changes nothing on the hub", async () => {
  const { $, hub, beans } = panel({ "GET /beans": () => ({ ok: true, data: STOCK }) });
  await beans.loaded;
  $("bags-filter").value = "resting";
  $("bags-filter").onchange();
  assert.equal($("bags").children.length, 0);
  assert.equal($("bags-none").hidden, false);
  assert.equal(hub.calls.length, 1);
});

test("a bag's resting days can be changed later, and cleared", async () => {
  const { $, hub, beans, views, homes } = panel({
    "GET /beans": () => ({ ok: true, data: STOCK }),
    "PUT /beans/bags/1/resting": () => ({ ok: true, data: BAG }),
  });
  await beans.loaded;
  const edit = () =>
    $("bags").children[0].children.find((node) => node.textContent === "Resting days").click();
  await edit();
  assert.deepEqual(views, ["bag-rest"]);
  assert.equal($("rest-field-rest_from_days").value, "7");
  $("rest-field-rest_from_days").value = "soon";
  await $("rest-save").click();
  assert.equal($("rest-error-rest_from_days").hidden, false);
  assert.equal(homes(), 0);
  $("rest-field-rest_from_days").value = "";
  $("rest-field-rest_to_days").value = "";
  await $("rest-save").click();
  assert.deepEqual(hub.calls.at(-1).body, { rest_from_days: null, rest_to_days: null, profile_id: "hakim" });
  assert.equal(homes(), 1);
});

test("a bag's variety and process are saved on their own", async () => {
  const { $, hub, beans, views, homes } = panel({
    "GET /beans": () => ({ ok: true, data: STOCK }),
    "PUT /beans/bags/1/coffee": () => ({ ok: true, data: BAG }),
  });
  await beans.loaded;
  const button = $("bags").children[0].children.find((child) => child.textContent === "Variety and process");
  await button.click();
  assert.deepEqual(views, ["bag-coffee"]);
  $("coffee-field-variety").value = "Geisha";
  $("coffee-field-process").value = " ";
  await $("coffee-save").click();
  assert.deepEqual(hub.calls.at(-1).body, { variety: "Geisha", process: null, profile_id: "hakim" });
  assert.equal(homes(), 1);
});
