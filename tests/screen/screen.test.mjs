// Tests for the Pi touchscreen's page script (#20, #32), on a small fake page.
//
// It loads screen.js against the ids in index.html, with a fake fetch that
// answers like the hub API, and taps through: tap your name, pick a recipe or
// your usual, Confirm, see the result. It checks each tap changes
// the screen before the hub answers (NFR-19), that the usual brews in three
// taps from "Who's brewing?" for the person who tapped (NFR-17, FR-49), that
// Brew sends one idempotency key, and that "Try again" sends the same key
// again. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const SCREEN = new URL("../../src/finjan/api/pi_screen/", import.meta.url);

// The page's clock: each tap comes a second after the last, unless the test says how long.
let clock = 0;
performance.now = () => clock;

class FakeElement {
  constructor(tag, id = null) {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.className = "";
    this.type = "";
    this.children = [];
    this.style = {};
    this.listeners = {};
    const classes = new Set();
    this.classList = {
      add: (name) => classes.add(name),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
      contains: (name) => classes.has(name) || this.className.split(" ").includes(name),
    };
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
    (this.attributes ??= {})[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes?.[name] ?? null;
  }
  tap(after = 1000) {
    clock += after;
    globalThis.document.press?.(this);
    for (const listener of this.listeners.click ?? []) listener({ preventDefault() {} });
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
  for (const match of html.matchAll(/<(\w+)[^>]*\sid="([^"]+)"([^>]*)>/g)) {
    const element = new FakeElement(match[1], match[2]);
    element.hidden = /\shidden[\s>]/.test(`${match[0]}`);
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
    createElement: (tag) => new FakeElement(tag),
    listeners: {},
    addEventListener(kind, listener) {
      (this.listeners[kind] ??= []).push(listener);
    },
    /** A finger lands on `element`, before its click. */
    press(element) {
      const target = { closest: (id) => (id === "#link" && element?.id === "link-button" ? element : null) };
      for (const listener of this.listeners.pointerdown ?? []) listener({ target });
    },
  };
}

const RECIPES = {
  recipes: [
    { id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null },
    { id: "r-2", name: "Odd one", dripper: "x", brewable: false, not_brewable_reason: "Bad grind." },
  ],
  last_sync: null,
};
const BROTHERS_RECIPES = {
  recipes: [
    { id: "b-1", name: "Brother's V60", dripper: "omni", brewable: true, not_brewable_reason: null },
    { id: "b-2", name: "Brother's tea", dripper: "tea", brewable: true, not_brewable_reason: null },
  ],
  last_sync: null,
};
const FINISHED = {
  request_id: 4,
  status: "done",
  position: null,
  message: null,
  brew: {
    status: "finished",
    failure: null,
    message: null,
    machine_reasons: [],
    grams: 240,
    seconds: 200,
    firmware_warning: null,
  },
};

function jsonAnswer(status, body) {
  return { ok: status < 400, status, json: async () => body };
}

/** Hakim, his brother and the guest, as `GET /profiles` lists them (decision 0017). */
function makeProfiles({ language = "en", brotherLanguage = "en", hakimsUsual = null } = {}) {
  const profile = (id, name, role, keeps, lang, usual) => ({
    id,
    name,
    role,
    admin: role === "owner",
    keeps_data: keeps,
    language: lang,
    usual_recipe_id: usual,
    favourite_recipe_ids: [],
    has_xbloom_account: keeps,
  });
  return {
    hakim: profile("hakim", "Hakim", "owner", true, language, hakimsUsual),
    brother: profile("brother", "Brother", "member", true, brotherLanguage, "b-1"),
    guest: profile("guest", "Guest", "guest", false, "en", null),
  };
}

/**
 * A fake hub. `onBrew(options, profile)` answers `POST /profiles/{id}/brews`;
 * `onReady` a queued brew's turn; `onRead` a read of a request; `onCancel` a cancel.
 */
function hub(
  onBrew,
  onReady = () => assert.fail("must not answer"),
  onRead = onReady,
  {
    saves = true,
    onCancel = () => assert.fail("must not cancel"),
    onStop = () => assert.fail("must not stop"),
    idle = { next_brew: null, beans: null },
    guestMenu = [],
    stock = null,
    sent = {}, // what each person sent from their iPhone (#179), by profile id
    machine = { busy: false, firmware_warning: null },
    ...who
  } = {},
) {
  const calls = [];
  const profiles = makeProfiles(who);
  // The guest menu (#38): Hakim's recipes by id, in the order he added them.
  const menu = [...guestMenu];
  const menuBody = () => ({
    recipes: menu.map((id) => RECIPES.recipes.find((recipe) => recipe.id === id)),
    most: 6,
  });
  const fetch = async (url, options = {}) => {
    calls.push({ url, ...options });
    const method = options.method ?? "GET";
    if (url === "/api/v1/machine") return jsonAnswer(200, machine);
    if (url === "/api/v1/machine/connect") {
      machine.link &&= machine.off ? "not_found" : "connected";
      return jsonAnswer(200, machine);
    }
    if (url === "/api/v1/machine/disconnect") {
      machine.link &&= "disconnected";
      return jsonAnswer(200, machine);
    }
    if (url === "/api/v1/queue") return jsonAnswer(200, { busy: false, running: null, waiting: [] });
    if (url === "/api/v1/profiles") return jsonAnswer(200, { profiles: Object.values(profiles) });
    if (url === "/api/v1/idle") return jsonAnswer(200, typeof idle === "function" ? idle() : idle);
    if (url === "/api/v1/beans" && stock) return jsonAnswer(200, stock);
    if (url === "/api/v1/beans/in-use" && method === "PUT") {
      const { bag_id: id } = JSON.parse(options.body);
      const bags = stock.bags.map((bag) => ({ ...bag, in_use: bag.id === id }));
      return jsonAnswer(200, { ...stock, bags, in_use_bag_id: id });
    }
    if (url === "/api/v1/guest/menu") return jsonAnswer(200, menuBody());
    const mine = url.match(/^\/api\/v1\/profiles\/(\w+)(\/.*)?$/);
    if (mine) {
      const [, id, rest = ""] = mine;
      const profile = profiles[id];
      if (!profile) return jsonAnswer(404, { error: { code: "profile_not_found", message: "No." } });
      if (rest === "" && method === "GET") return jsonAnswer(200, profile);
      if (rest === "/recipes") return jsonAnswer(200, id === "brother" ? BROTHERS_RECIPES : RECIPES);
      if (rest === "/sent-recipe") return jsonAnswer(200, { sent: sent[id] ?? null });
      if (rest === "/sent-recipe/brews" && method === "POST") return onBrew(options, id);
      if (rest === "/brews" && method === "POST") return onBrew(options, id);
      const onMenu = rest.match(/^\/guest-menu\/([\w-]+)$/);
      if (onMenu && (method === "PUT" || method === "DELETE")) {
        if (id !== "hakim") return jsonAnswer(403, { error: { code: "owner_only", message: "No." } });
        const at = menu.indexOf(onMenu[1]);
        if (method === "PUT" && at === -1) menu.push(onMenu[1]);
        if (method === "DELETE" && at !== -1) menu.splice(at, 1);
        return jsonAnswer(200, menuBody());
      }
      if (rest.startsWith("/queue/") && method === "DELETE") return onCancel(url, options);
      if (/^\/brews\/\d+\/stop$/.test(rest) && method === "POST") return onStop(url, options);
      if (rest === "/language" && method === "PUT") {
        if (!saves) return jsonAnswer(500, { error: { code: "internal_error", message: "No." } });
        profile.language = JSON.parse(options.body).language;
        return jsonAnswer(200, profile);
      }
      if (rest === "/usual" && method === "PUT") {
        profile.usual_recipe_id = JSON.parse(options.body).recipe_id;
        return jsonAnswer(200, profile);
      }
    }
    if (url.endsWith("/ready") && method === "POST") return onReady(url, options);
    if (url.startsWith("/api/v1/queue/")) return onRead(url, options);
    throw new Error(`unexpected call ${method} ${url}`);
  };
  return { calls, fetch, profiles, menu };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

async function loadScreen(fetch, { intervals = [] } = {}) {
  const page = fakePage();
  globalThis.document = page;
  globalThis.fetch = fetch;
  globalThis.setInterval = (fn, ms) => {
    intervals.push({ fn, ms });
    return intervals.length;
  };
  // A fresh copy of the script for each test.
  await import(`${new URL("screen.js", SCREEN)}?run=${Math.random()}`);
  await settle();
  await settle();
  return page;
}

const READY_ITEMS = ["beans", "filter", "water", "cup"];
const ALL_IN_PLACE = { said_by: "person", in_place: READY_ITEMS };


const hasText = (node, text) =>
  node.textContent === text || node.children.some((child) => hasText(child, text));

function recipeButton(page, name, list = "recipes") {
  return page.elements.get(list).find((node) => node.tagName === "BUTTON" && hasText(node, name));
}

function personButton(page, name) {
  return page.elements.get("people").find((node) => node.tagName === "BUTTON" && hasText(node, name));
}

/** Tap a name on "Who's brewing?" and let the person's recipes arrive. */
async function tapName(page, name = "Hakim") {
  personButton(page, name).tap();
  await settle();
  await settle();
}

const linkCalls = (fake) =>
  fake.calls.filter((call) => /\/machine\/\w+$/.test(call.url)).map((call) => call.url.split("/").pop());
const posts = (fake) =>
  fake.calls.filter((call) => call.method === "POST" && !call.url.includes("/machine/"));

// --- Who's brewing? (#32, FR-49) ------------------------------------------------

test("the Pi opens on Who's brewing?, with a name for each person and none for the guest", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("who").hidden, false);
  assert.equal($("home").hidden, true);
  const names = $("people").children.map((item) => item.children[0].children[0].textContent);
  assert.deepEqual(names, ["Hakim", "Brother"]);
  assert.equal($("people").children[0].children[0].className, "button primary person");
  assert.equal($("no-people").hidden, true);
});

test("the usual brews in three taps from Who's brewing?, and counts for whoever tapped", async () => {
  let taps = 0;
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  const tap = (button) => {
    taps += 1;
    button.tap();
  };

  tap(personButton(page, "Brother"));
  // The tap shows his screen before the hub answers (NFR-19).
  assert.equal($("home").hidden, false);
  assert.equal($("hello").textContent, "Hello, Brother");
  await settle();
  await settle();
  assert.equal($("no-usual").hidden, true);
  tap(recipeButton(page, "Brother's V60", "usual"));
  assert.equal($("confirm").hidden, false);
  assert.equal($("confirm-name").textContent, "Brother's V60");
  assert.equal($("brew").textContent, "Confirm");
  assert.equal($("brew").disabled, false);
  assert.equal(posts(fake).length, 0, "nothing brews before Confirm");
  tap($("brew"));
  await settle();
  await settle();

  assert.equal(taps, 3);
  const sent = posts(fake);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].url, "/api/v1/profiles/brother/brews");
  assert.deepEqual(JSON.parse(sent[0].body), {
    recipe_id: "b-1",
    ready: ALL_IN_PLACE,
  });
  assert.equal(sent[0].headers["Finjan-Surface"], "pi");
  assert.equal(sent[0].headers["Finjan-AI"], undefined);
  assert.ok(sent[0].headers["Idempotency-Key"]);
  assert.equal($("result-title").textContent, "Finished");
});

test("a person's screen shows only their own recipes, with their usual on top", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, {
    hakimsUsual: "r-1",
  }).fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  assert.equal($("recipes").children.length, 2);
  assert.ok(recipeButton(page, "House omni", "usual"));
  assert.ok(recipeButton(page, "House omni", "usual").classList.contains("usual-recipe"));
  assert.equal(recipeButton(page, "Brother's V60"), null);

  $("not-me").tap();
  assert.equal($("who").hidden, false);
  await tapName(page, "Brother");
  assert.ok(recipeButton(page, "Brother's V60"));
  assert.equal(recipeButton(page, "House omni"), null);
});

test("with no usual yet, the screen says how to pick one, and one tap makes it", async () => {
  const fake = hub(() => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  assert.equal($("usual").children.length, 0);
  assert.equal($("no-usual").hidden, false);

  recipeButton(page, "House omni").tap();
  assert.equal($("make-usual").hidden, false);
  $("make-usual").tap();
  await settle();
  const put = fake.calls.find((call) => call.method === "PUT");
  assert.equal(put.url, "/api/v1/profiles/hakim/usual");
  assert.deepEqual(JSON.parse(put.body), { recipe_id: "r-1" });
  assert.equal(put.headers["Finjan-Surface"], "pi");
  assert.equal($("usual-note").textContent, "Saved as your usual.");
  assert.equal($("make-usual").hidden, true);
  $("back").tap();
  assert.ok(recipeButton(page, "House omni", "usual"));
  // A recipe that can't brew can't be the usual.
  recipeButton(page, "Odd one").tap();
  assert.equal($("make-usual").hidden, true);
});

test("Done after a finished brew goes back to Who's brewing?", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("done").textContent, "Done");
  $("done").tap();
  assert.equal($("who").hidden, false);
});

test("a person's screens go back to Who's brewing? after a while with no tap", async () => {
  const intervals = [];
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch, { intervals });
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  recipeButton(page, "Brother's V60").tap();
  const idle = intervals.find((interval) => interval.ms === 5000).fn;
  idle();
  assert.equal($("confirm").hidden, false, "a recent tap keeps the screen up");
  const realNow = Date.now;
  Date.now = () => realNow() + 90000;
  try {
    idle();
  } finally {
    Date.now = realNow;
  }
  assert.equal($("who").hidden, false);
});

// --- The idle screen (#37, FR-05) -------------------------------------------------

const pad = (value) => String(value).padStart(2, "0");
const clockOf = (date) => `${pad(date.getHours())}:${pad(date.getMinutes())}`;

/** Tomorrow at 07:00 on this machine's clock, as the schedule (#65) would give it. */
function tomorrowAtSeven() {
  const at = new Date();
  at.setDate(at.getDate() + 1);
  at.setHours(7, 0, 0, 0);
  return at;
}

test("Who's brewing? is the idle screen: the clock, nothing scheduled, and no beans yet", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("who").hidden, false);
  assert.equal($("idle").hidden, false);
  assert.match($("clock").textContent, /^\d\d:\d\d$/);
  assert.equal($("clock").textContent, clockOf(new Date()));
  assert.ok($("today").textContent.length > 0);
  assert.equal($("next-brew").textContent, "Nothing scheduled");
  // Bean bags (#51) aren't counted yet, so the beans are left out.
  assert.equal($("beans-line").hidden, true);
  // The idle screen sits above the names, which stay on the same screen.
  assert.ok($("people").children.length > 0);
});

test("the idle screen shows the next scheduled brew and the beans left when the hub has them", async () => {
  const at = tomorrowAtSeven();
  const idle = {
    next_brew: {
      at: at.toISOString(),
      profile_id: "hakim",
      profile_name: "Hakim",
      recipe_id: "r-1",
      recipe_name: "House omni",
    },
    beans: { grams: 182.5, low: false },
  };
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, { idle }).fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("next-brew").textContent, "Tomorrow at 07:00 · House omni for Hakim");
  assert.equal($("beans-line").hidden, false);
  assert.equal($("beans-left").textContent, "182.5 g");
  assert.equal($("beans-left").classList.contains("is-low"), false);
});

test("beans running low say so", async () => {
  const idle = { next_brew: null, beans: { grams: 40, low: true } };
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, { idle }).fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("beans-left").textContent, "40 g, running low");
  assert.equal($("beans-left").classList.contains("is-low"), true);
});

test("the idle screen says about how many cups are left, OK, or low", async () => {
  const left = async (tank) => {
    const idle = { next_brew: null, beans: null, care: [], tank };
    const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, { idle }).fetch);
    return page.elements.get("tank-left").textContent;
  };
  assert.equal(await left({ low: false, left_ml: 720, cups: 3, cup_ml: 240 }), "About 3 cups");
  assert.equal(await left({ low: false, left_ml: null, cups: null, cup_ml: 240 }), "OK");
  assert.equal(await left({ low: true, left_ml: null, cups: null, cup_ml: 240 }), "Low, fill the tank");
});

test("a person's page and Confirm say what is left in cups of their usual, with nothing to tap", async () => {
  const tanks = {
    "/api/v1/tank?profile_id=hakim": { low: false, left_ml: 500, cups: 2, cup_ml: 250 },
    "/api/v1/tank?profile_id=brother": { low: true, left_ml: null, cups: null, cup_ml: 240 },
  };
  const base = hub(() => assert.fail("must not brew"));
  const fetch = async (url, options) =>
    url in tanks ? { ok: true, status: 200, json: async () => tanks[url] } : base.fetch(url, options);
  const intervals = [];
  const page = await loadScreen(fetch, { intervals });
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  assert.equal($("usual-water").textContent, "Water left: About 2 cups");
  assert.equal($("confirm-water").textContent, "Water left: About 2 cups");
  $("not-me").tap();
  await tapName(page, "Brother");
  assert.equal($("usual-water").textContent, "Water left: Low, fill the tank");
  // Filled while the page is open: it follows by itself.
  tanks["/api/v1/tank?profile_id=brother"] = { low: false, left_ml: 946, cups: 3, cup_ml: 240 };
  intervals.find(({ ms }) => ms === 3000).fn();
  await settle();
  assert.equal($("usual-water").textContent, "Water left: About 3 cups");
  const html = readFileSync(new URL("../../src/finjan/api/pi_screen/index.html", import.meta.url), "utf8");
  assert.doesNotMatch(html, /id="(open-tank|tank-buttons)"/);
});

test("care that is due shows on the idle screen, by name", async () => {
  const idle = { next_brew: null, beans: null, care: ["descale", "clean_tank"], supplies_low: ["paper_filters", "descaler"] };
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, { idle }).fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("care-line").hidden, false);
  assert.equal($("care-due").textContent, "Descale the machine, Clean the water tank");
  assert.equal($("supplies-low").textContent, "Paper filters, Descaler");
  const quiet = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  assert.equal(quiet.elements.get("care-line").hidden, true);
  assert.equal(quiet.elements.get("supplies-line").hidden, true);
});

test("one tap of a name leaves the idle screen", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  const $ = (id) => page.elements.get(id);
  personButton(page, "Hakim").tap();
  assert.equal($("who").hidden, true);
  assert.equal($("home").hidden, false);
});

test("the clock keeps time, and the idle screen reads the hub again while it shows", async () => {
  const intervals = [];
  let reads = 0;
  const idle = () => {
    reads += 1;
    return { next_brew: null, beans: null };
  };
  const page = await loadScreen(
    hub(() => assert.fail("must not brew"), undefined, undefined, { idle }).fetch,
    { intervals },
  );
  const $ = (id) => page.elements.get(id);
  assert.equal(reads, 1);
  const tick = intervals.find((interval) => interval.ms === 1000).fn;
  const realDate = globalThis.Date;
  const later = new realDate(realDate.now() + 3 * 3600000);
  globalThis.Date = class extends realDate {
    constructor(...args) {
      super(...(args.length ? args : [later.getTime()]));
    }
    static now() {
      return later.getTime();
    }
  };
  try {
    tick();
  } finally {
    globalThis.Date = realDate;
  }
  assert.equal($("clock").textContent, clockOf(later));

  // The first 60-second timer is the idle screen's; the other reads people and recipes.
  const readAgain = intervals.filter((interval) => interval.ms === 60000)[0];
  assert.ok(readAgain);
  readAgain.fn();
  await settle();
  assert.equal(reads, 2);
  // On a person's own screens it doesn't read: nobody sees it there.
  await tapName(page, "Hakim");
  readAgain.fn();
  await settle();
  assert.equal(reads, 2);
  // Back on the names it reads at once.
  $("not-me").tap();
  await settle();
  assert.equal(reads, 3);
});

test("in Arabic, the idle screen reads in Arabic", async () => {
  const at = tomorrowAtSeven();
  const idle = {
    next_brew: { at: at.toISOString(), profile_id: "hakim", profile_name: "حكيم", recipe_id: "r-1", recipe_name: "قهوة البيت" },
    beans: { grams: 40, low: true },
  };
  const page = await loadScreen(
    hub(() => assert.fail("must not brew"), undefined, undefined, { idle, language: "ar" }).fetch,
  );
  const $ = (id) => page.elements.get(id);
  assert.equal(page.documentElement.dir, "rtl");
  assert.equal($("next-brew").textContent, "غدًا الساعة 07:00 · قهوة البيت لـ حكيم");
  assert.equal($("beans-left").textContent, "40 غ، أوشكت على النفاد");
  assert.doesNotMatch($("today").textContent, /[A-Za-z\u0660-\u0669]/);
  assert.equal($("clock").textContent, clockOf(new Date()));
});

// --- The screensaver and the Bluetooth link (decision 0063) --------------------

/** Run `fn` as if `ms` had passed since now. */
async function after(ms, fn) {
  const realNow = Date.now;
  Date.now = () => realNow() + ms;
  try {
    await fn();
  } finally {
    Date.now = realNow;
  }
}

async function withSaver(options = {}) {
  const intervals = [];
  const machine = { busy: false, firmware_warning: null, link: "disconnected" };
  const fake = hub(options.onBrew ?? (() => assert.fail("must not brew")), undefined, undefined, {
    machine,
    ...options,
  });
  const page = await loadScreen(fake.fetch, { intervals });
  const every = (ms) => intervals.find((interval) => interval.ms === ms).fn;
  return { fake, machine, page, $: (id) => page.elements.get(id), check: every(2000), poll: every(3000) };
}

test("the screensaver shows after two minutes, and the first touch only wakes the screen", async () => {
  const { fake, $, check, page } = await withSaver();
  await after(119000, check);
  assert.equal($("saver").hidden, true);
  await after(121000, check);
  assert.equal($("saver").hidden, false);
  assert.match($("saver-lit").getAttribute("d"), /^(M[\d.]+ [\d.]+h0)+$/);
  assert.notEqual($("saver-coffee").textContent, "", "an example, with no bag");
  assert.equal($("saver-label").textContent, "");
  assert.equal($("saver-next").textContent, "Nothing scheduled");
  assert.match($("saver-face").style.transform, /^translate\(/);
  assert.deepEqual(linkCalls(fake), [], "nobody touched it, so nothing connects");

  $("saver").tap();
  assert.equal($("saver").hidden, true);
  assert.equal($("who").hidden, false);
  assert.equal($("link-text").textContent, "Connecting to the machine…");
  await settle();
  assert.deepEqual(linkCalls(fake), ["connect"]);
  assert.equal($("link-text").textContent, "Connected to the machine");
  assert.equal($("link-button").textContent, "Disconnect");
  personButton(page, "Hakim").tap();
  assert.deepEqual(linkCalls(fake), ["connect"], "one wake asks once");
  assert.deepEqual(posts(fake), [], "waking never brews");
});

test("the screensaver goes back to the names from a person's screen", async () => {
  const { $, check, page } = await withSaver();
  await tapName(page);
  await after(121000, check);
  assert.equal($("saver").hidden, false);
  assert.equal($("who").hidden, false);
});

test("the screensaver stays away while the machine is busy, and leaves when a brew starts", async () => {
  const { $, check, poll, machine } = await withSaver();
  await after(121000, check);
  assert.equal($("saver").hidden, false);
  machine.busy = true;
  poll();
  await settle();
  check();
  assert.equal($("saver").hidden, true);
  assert.equal($("link").hidden, true, "there is nothing to disconnect during a brew");
  await after(121000, check);
  assert.equal($("saver").hidden, true);
});

test("the screensaver waits for a failure that can be tried again", async () => {
  const { $, check, page } = await withSaver({
    onBrew: async () => {
      throw new Error("the hub is away");
    },
  });
  await tapName(page);
  recipeButton(page, "House omni").tap();
  $("brew").tap();
  await settle();
  assert.equal($("retry").hidden, false);
  await after(121000, check);
  assert.equal($("saver").hidden, true);
});

test("after Disconnect, touches don't connect again until the screen has slept", async () => {
  const { fake, $, check, page } = await withSaver();
  page.press(null);
  await settle();
  assert.deepEqual(linkCalls(fake), ["connect"], "the first touch after a start connects");
  $("link-button").tap();
  assert.equal($("link-button").disabled, true);
  assert.notEqual($("link-text").textContent, "Connecting to the machine…");
  await settle();
  assert.equal($("link-text").textContent, "Not connected to the machine");
  await after(61000, () => page.press(null));
  assert.deepEqual(linkCalls(fake), ["connect", "disconnect"]);
  await after(300000, check);
  $("saver").tap();
  await settle();
  assert.deepEqual(linkCalls(fake), ["connect", "disconnect", "connect"]);
});

test("touches keep an open link, at most once a minute", async () => {
  const { fake, page, $ } = await withSaver();
  page.press(null);
  await settle();
  page.press(null);
  assert.equal(linkCalls(fake).length, 1);
  await after(61000, async () => {
    page.press(null);
    assert.equal($("link-text").textContent, "Connected to the machine", "nothing flickers");
    await settle();
    page.press(null);
  });
  assert.deepEqual(linkCalls(fake), ["connect", "connect"]);
});

test("a machine that can't be reached says so, and Connect tries again", async () => {
  const { fake, page, $, machine } = await withSaver();
  machine.off = true;
  page.press(null);
  await settle();
  assert.match($("link-text").textContent, /^Can't reach the machine/);
  assert.equal($("link").classList.contains("is-bad"), true);
  machine.off = false;
  $("link-button").tap();
  await settle();
  assert.equal($("link-text").textContent, "Connected to the machine");
  assert.deepEqual(linkCalls(fake), ["connect", "connect"]);
});

test("a hub with no machine shows no link line", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  assert.equal(page.elements.get("link").hidden, true);
});

// --- The brew itself (#20, #28) ---------------------------------------------

test("pick a recipe, tap Brew, see it finish", async () => {
  let answer;
  const brewAnswered = new Promise((resolve) => (answer = resolve));
  const fake = hub(() => brewAnswered);
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");

  assert.equal($("recipes").children.length, 2);
  assert.equal($("no-recipes").hidden, true);

  recipeButton(page, "House omni").tap();
  assert.equal($("confirm").hidden, false);
  assert.equal($("confirm-name").textContent, "House omni");
  assert.equal($("brew").hidden, false);

  // A double tap of Confirm is one brew (#251).
  $("brew").tap();
  $("brew").tap();
  // The screen answers the tap before the hub does (NFR-19).
  assert.equal($("progress").hidden, false);
  assert.equal($("result-title").textContent, "Starting");
  assert.equal($("done").hidden, true);

  const sent = posts(fake);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].url, "/api/v1/profiles/hakim/brews");
  assert.deepEqual(JSON.parse(sent[0].body), { recipe_id: "r-1", ready: ALL_IN_PLACE });
  assert.ok(sent[0].headers["Idempotency-Key"]);
  assert.equal(sent[0].headers["Finjan-Surface"], "pi");

  answer(jsonAnswer(202, FINISHED));
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  assert.equal($("result-lines").children.length, 2);
  assert.equal($("done").hidden, false);
});

test("a refusal shows the hub's plain message, is not retried, and goes back to your recipes", async () => {
  const fake = hub(async () =>
    jsonAnswer(409, {
      error: { code: "not_on_standby", message: "Go back to the home screen.", details: [] },
    }),
  );
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  recipeButton(page, "Brother's V60").tap();
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Go back to the home screen");
  assert.equal($("result-message").textContent, "Go back to the home screen.");
  assert.equal($("retry").hidden, true);
  assert.equal(posts(fake).length, 1);
  assert.equal($("done").textContent, "Back to recipes");
  $("done").tap();
  assert.equal($("home").hidden, false);
  assert.equal($("hello").textContent, "Hello, Brother");
});

test("when the hub can't be reached, Try again sends the same key", async () => {
  let tries = 0;
  const fake = hub(async () => {
    tries += 1;
    if (tries === 1) throw new TypeError("network down");
    return jsonAnswer(202, FINISHED);
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  $("brew").tap();
  await settle();
  assert.equal($("result-title").textContent, "Can't reach Finjan");
  assert.equal($("retry").hidden, false);

  $("retry").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  const sent = posts(fake);
  assert.equal(sent.length, 2);
  assert.equal(sent[0].headers["Idempotency-Key"], sent[1].headers["Idempotency-Key"]);
  assert.equal(sent[1].url, "/api/v1/profiles/hakim/brews");
});

test("a recipe that can't brew shows why and has no Brew button", async () => {
  const fake = hub(async () => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "Odd one").tap();
  assert.equal($("brew").hidden, true);
  assert.match($("confirm-detail").textContent, /Bad grind\./);
});

test("Confirm shows the coffee, water and temperatures, and what must be in place (#251)", async () => {
  const settings = { dripper: "omni", dose_g: 15, pours: [{ temperature: 93 }, { temperature: 93 }, { temperature: 90 }] };
  const { fetch } = hub(() => assert.fail("must not brew"));
  const page = await loadScreen((url, options) =>
    url.endsWith("/recipes/r-1/one-time")
      ? jsonAnswer(200, { settings, water_ml: 240, bag_dose_g: null })
      : fetch(url, options),
  );
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  assert.equal(markedText(page, "ready.legend"), "Confirm that these are in place");
  assert.equal(markedText(page, "ready.beans"), "Beans in the grinder");
  assert.equal(markedText(page, "ready.filter"), "A filter in the dripper");
  assert.equal($("confirm-ready-cup-text").textContent, "A cup under the dripper");
  await settle();
  assert.match($("confirm-cup").textContent, /^15 g of coffee · .*93 °C · 90 °C$/);
});

test("the second tap of a double tap on a recipe never presses Confirm (#251)", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  $("brew").tap(600);
  assert.equal(posts(fake).length, 0);
  assert.equal($("confirm").hidden, false);
  $("brew").tap(100);
  assert.equal(posts(fake).length, 1);
});

test("Confirm waits while a filter rinse runs, and works again after it (#160, #251)", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  fake.profiles.hakim.rinse_ml = 60;
  let rinsed;
  const page = await loadScreen((url, options) =>
    url.endsWith("/rinse") ? new Promise((resolve) => (rinsed = resolve)) : fake.fetch(url, options),
  );
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  assert.equal($("rinse").hidden, false);
  $("rinse-start").onclick();
  assert.equal($("brew").disabled, true);
  $("brew").tap();
  // Leaving and coming back doesn't unlock it.
  $("back").tap();
  recipeButton(page, "House omni").tap();
  assert.equal($("brew").disabled, true);
  $("brew").tap();
  await settle();
  assert.equal(posts(fake).length, 0);

  rinsed(jsonAnswer(202, FINISHED));
  await settle();
  await settle();
  assert.equal($("brew").disabled, false);
  assert.equal(posts(fake).length, 0, "the coffee never follows by itself");
  $("brew").tap();
  assert.equal(posts(fake).length, 1);
});

const WAITING = { request_id: 7, status: "waiting", position: 1, message: null, brew: null };

/** setTimeout and clearTimeout that only collect, so a test runs each poll itself. */
function holdTimers() {
  const timers = [];
  const real = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout };
  globalThis.setTimeout = (fn) => {
    timers.push(fn);
    return timers.length;
  };
  globalThis.clearTimeout = () => {};
  const restore = () => Object.assign(globalThis, real);
  return { timers, restore };
}

test("a queued brew asks for one Confirm when its turn comes", async () => {
  const asking = { ...WAITING, status: "running", position: 0, ready_check_answer_by: "2026-12-27T08:05:00Z" };
  const readyCalls = [];
  const fake = hub(
    async () => jsonAnswer(202, WAITING),
    async (url, options) => {
      readyCalls.push({ url, options });
      return jsonAnswer(200, { ...FINISHED, request_id: 7 });
    },
    async () => jsonAnswer(200, asking),
  );
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  const { timers, restore } = holdTimers();
  try {
    recipeButton(page, "Brother's V60").tap();
    $("brew").tap();
    await settle();
    await settle();
    assert.equal($("result-title").textContent, "Waiting its turn");

    // The next read (the newest timer: the poll) finds its turn has come and it asks again.
    await timers.at(-1)();
    await settle();
    assert.equal($("turn").hidden, false);
    assert.equal(posts(fake).length, 1, "nothing goes on without a new Confirm");
    assert.equal(markedText(page, "pi.turn_note"), "The cup before yours is done. Take it out first.");
    assert.equal($("turn-brew").textContent, "Confirm");
    // A tap already on its way when the turn opens is no answer. A later poll changes nothing.
    $("turn-brew").tap(600);
    await timers.at(-1)();
    assert.equal(readyCalls.length, 0);
    $("turn-brew").tap(100);
    $("turn-brew").tap();
    await settle();
    await settle();
    assert.equal(readyCalls.length, 1);
    assert.equal(readyCalls[0].url, "/api/v1/queue/7/ready");
    assert.deepEqual(JSON.parse(readyCalls[0].options.body), ALL_IN_PLACE);
    assert.equal($("result-title").textContent, "Finished");
  } finally {
    restore();
  }
});

test("after a lost answer, Confirm retries only once a poll confirms the same turn", async () => {
  const asking = { ...WAITING, status: "running", position: 0, ready_check_answer_by: "2026-12-27T08:05:00Z" };
  let answerAttempts = 0;
  let reads = 0;
  let resolveOldRead;
  const fake = hub(
    async () => jsonAnswer(202, WAITING),
    async () => {
      answerAttempts += 1;
      if (answerAttempts === 1) throw new TypeError("network down");
      return jsonAnswer(200, { ...FINISHED, request_id: 7 });
    },
    async () => {
      reads += 1;
      if (reads === 2) return new Promise((resolve) => { resolveOldRead = resolve; });
      return jsonAnswer(200, asking);
    },
  );
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  const { timers, restore } = holdTimers();
  try {
    recipeButton(page, "Brother's V60").tap();
    $("brew").tap();
    await settle();
    await timers.at(-1)();

    // A read issued before the submission cannot tell us whether the hub accepted it.
    const oldRead = timers.at(-1)();
    $("turn-brew").tap();
    await settle();
    const recheck = timers.at(-1);
    resolveOldRead(jsonAnswer(200, asking));
    await oldRead;
    assert.equal($("turn-brew").disabled, true);
    $("turn-brew").tap();
    assert.equal(answerAttempts, 1);

    await recheck();
    assert.equal($("turn-brew").disabled, false);
    assert.equal($("turn-note").hidden, true);
    assert.equal(answerAttempts, 1);

    $("turn-brew").tap();
    await settle();
    assert.equal($("result-title").textContent, "Finished");
    const sent = posts(fake);
    assert.equal(sent.length, 3);
    for (const retry of sent.slice(1)) {
      assert.equal(retry.url, "/api/v1/queue/7/ready");
      assert.deepEqual(JSON.parse(retry.body), ALL_IN_PLACE);
    }
  } finally {
    restore();
  }
});

test("cancelling a waiting brew cancels it for the person who tapped", async () => {
  const cancels = [];
  const fake = hub(
    async () => jsonAnswer(202, WAITING),
    () => assert.fail("must not answer"),
    async () => jsonAnswer(200, WAITING),
    {
      onCancel: async (url, options) => {
        cancels.push({ url, options });
        return jsonAnswer(200, { ...WAITING, status: "cancelled", position: null, message: "Cancelled." });
      },
    },
  );
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  const { restore } = holdTimers();
  try {
    recipeButton(page, "Brother's V60").tap();
    $("brew").tap();
    await settle();
    await settle();
    assert.equal($("cancel").hidden, false);
    $("cancel").tap();
    await settle();
    await settle();
  } finally {
    restore();
  }
  assert.equal(cancels.length, 1);
  assert.equal(cancels[0].url, "/api/v1/profiles/brother/queue/7");
  assert.equal(cancels[0].options.headers["Finjan-Surface"], "pi");
});

// --- Arabic and English (#31), following the person who tapped (#32) -----------

const markedText = (page, key) => page.marked.find((el) => el.dataset.i18n === key).textContent;

test("the Pi opens in the owner's language, and Arabic runs right to left", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, {
    language: "ar",
    brotherLanguage: "ar",
  }).fetch);
  const $ = (id) => page.elements.get(id);
  await settle();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(markedText(page, "pi.who"), "من سيحضّر؟");
  assert.equal(markedText(page, "pi.pick"), "اختر وصفة");
  assert.equal(markedText(page, "ready.cup"), "كوب تحت المقطّر");
  assert.equal($("brew").textContent, "تأكيد");
  assert.equal(markedText(page, "ready.legend"), "أكّد أن هذه في مكانها");
  assert.equal(markedText(page, "pi.turn_note"), "انتهى الكوب الذي قبلك. أخرجه أولًا.");
  assert.equal($("busy").textContent, "الآلة متاحة.");
  // The switch names English, in English.
  assert.equal($("language").textContent, "English");
  assert.equal($("language").lang, "en");
  // A person's own name and a recipe's own name stay as written.
  assert.equal(personButton(page, "Hakim").children[0].tagName, "BDI");
  await tapName(page, "Hakim");
  assert.equal($("hello").textContent, "مرحبًا، Hakim");
  const button = recipeButton(page, "House omni");
  assert.equal(button.children[0].dir, "auto");
  assert.equal(button.children[1].textContent, "مقطّر Omni");
  recipeButton(page, "Odd one").tap();
  assert.equal($("confirm-detail").textContent, "لا يمكن تحضير هذه الوصفة. Bad grind.");
});

test("a name tap shows that person's language, and Who's brewing? keeps it", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, {
    brotherLanguage: "ar",
  }).fetch);
  const $ = (id) => page.elements.get(id);
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
  personButton(page, "Brother").tap();
  // At once, before the hub answers (NFR-19).
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  await settle();
  await settle();
  assert.equal($("hello").textContent, "مرحبًا، Brother");
  $("not-me").tap();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  await tapName(page, "Hakim");
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
});

test("one tap switches the language and saves it to the person who tapped", async () => {
  const fake = hub(() => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  assert.equal($("language").textContent, "العربية");
  assert.equal($("brew").textContent, "Confirm");

  $("language").tap();
  // The screen changes before the hub answers (NFR-19).
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal($("brew").textContent, "تأكيد");
  await settle();
  const put = fake.calls.find((call) => call.method === "PUT");
  assert.equal(put.url, "/api/v1/profiles/brother/language");
  assert.deepEqual(JSON.parse(put.body), { language: "ar" });
  assert.equal(put.headers["Finjan-Surface"], "pi");
  assert.equal($("language-note").hidden, true);
  assert.equal(fake.profiles.hakim.language, "en");

  $("language").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
  assert.equal(markedText(page, "pi.pick"), "Pick a recipe");
});

test("before anyone taps their name, the switch changes only the screen", async () => {
  const fake = hub(() => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  page.elements.get("language").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(fake.calls.filter((call) => call.method === "PUT").length, 0);
});

test("a result on screen shows again in the new language", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  recipeButton(page, "House omni").tap();
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  $("language").tap();
  assert.equal($("result-title").textContent, "انتهى");
  assert.equal($("done").textContent, "تم");
  const lines = $("result-lines").children.map((item) => item.textContent);
  assert.deepEqual(lines, ["في الكوب: 240 مل", "الوقت: 3:20"]);
});

test("a language the hub couldn't save says so, and the screen keeps it", async () => {
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, { saves: false });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  $("language").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal($("language-note").hidden, false);
  assert.match($("language-note").textContent, /لم يتمكّن فنجان من حفظ اللغة/);
});

// --- Sorting the list (#46) ---------------------------------------------------

const SORTED = {
  recipes: [
    { id: "r-2", name: "Odd one", dripper: "x", brewable: false, not_brewable_reason: "Bad grind.",
      favourite: false, brews: 0, last_brewed_at: null, rating: null },
    { id: "r-3", name: "Zed omni", dripper: "omni", brewable: true, not_brewable_reason: null,
      favourite: true, brews: 4, last_brewed_at: "2026-12-27T06:00:00Z", rating: null },
    { id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null,
      favourite: false, brews: 1, last_brewed_at: "2026-12-26T06:00:00Z", rating: null },
  ],
  last_sync: null,
  sort: "most_used",
  sort_note: null,
};
const NO_RATINGS = {
  ...RECIPES,
  sort: "rating",
  sort_note: "No cup ratings yet, so this list is in name order.",
};

/** The hub, answering the sorted lists too. */
function sortingHub(base = hub(() => assert.fail("no brew"))) {
  const fetch = async (url, options = {}) => {
    if (url === "/api/v1/profiles/hakim/recipes?sort=most_used") {
      base.calls.push({ url, ...options });
      return jsonAnswer(200, SORTED);
    }
    if (url === "/api/v1/profiles/hakim/recipes?sort=rating") return jsonAnswer(200, NO_RATINGS);
    return base.fetch(url, options);
  };
  return { calls: base.calls, fetch };
}

function sortButton(page, label) {
  return page.elements.get("sort").children.find((node) => node.textContent === label);
}

test("a sort button lists the recipes in the hub's order and keeps the choice", async () => {
  const kept = new Map();
  globalThis.localStorage = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => kept.set(key, value),
  };
  const fake = sortingHub();
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  // Each person's own list, in their own order (#32, #46).
  await tapName(page, "Hakim");
  assert.deepEqual(
    $("sort").children.map((button) => button.textContent),
    ["Name", "Favourites", "Rating", "Recent", "Most used"],
  );
  assert.equal(sortButton(page, "Name").getAttribute("aria-pressed"), "true");

  sortButton(page, "Most used").tap();
  // The button shows as chosen at once, before the hub answers (NFR-19).
  assert.equal(sortButton(page, "Most used").getAttribute("aria-pressed"), "true");
  await settle();
  await settle();
  const names = $("recipes").children.map((item) => item.children[0].children[0].textContent);
  // In the hub's order, with the one that can't brew still last.
  assert.deepEqual(names, ["Zed omni", "House omni", "Odd one"]);
  const detail = $("recipes").children[0].children[0].children[1].textContent;
  assert.equal(detail, "Omni dripper · Favourite · Brewed 4 times");
  assert.equal(kept.get("finjan.recipeSort"), "most_used");
  assert.ok(fake.calls.some((call) => call.url === "/api/v1/profiles/hakim/recipes?sort=most_used"));
  const others = fake.calls.filter((call) => !call.url.includes("/machine/"));
  assert.ok(others.every((call) => !call.method || call.method === "GET"));

  // Opened again, the screen starts on the sort it kept.
  const again = await loadScreen(fake.fetch);
  assert.equal(
    again.elements.get("sort").children.find((b) => b.textContent === "Most used")
      .getAttribute("aria-pressed"),
    "true",
  );
  delete globalThis.localStorage;
});

test("a sort with nothing to go on says so", async () => {
  const page = await loadScreen(sortingHub().fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  assert.equal($("sort-note").hidden, true);
  sortButton(page, "Rating").tap();
  await settle();
  await settle();
  assert.equal($("sort-note").hidden, false);
  assert.equal($("sort-note").textContent, "No cup ratings yet, so this list is in name order.");
});

test("in Arabic, the sort buttons, each line and the note read in Arabic", async () => {
  const base = hub(() => assert.fail("no brew"), undefined, undefined, { language: "ar" });
  const page = await loadScreen(sortingHub(base).fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Hakim");
  assert.deepEqual(
    $("sort").children.map((button) => button.textContent),
    ["الاسم", "المفضّلة", "التقييم", "الأحدث", "الأكثر استخدامًا"],
  );
  sortButton(page, "التقييم").tap();
  await settle();
  await settle();
  assert.equal($("sort-note").textContent, "لا توجد تقييمات للأكواب بعد، لذلك القائمة مرتّبة حسب الاسم.");
  sortButton(page, "الأكثر استخدامًا").tap();
  await settle();
  await settle();
  const detail = $("recipes").children[0].children[0].children[1].textContent;
  assert.equal(detail, "مقطّر Omni · مفضّلة · حُضّرت 4 مرات");
});

// --- The live brew panel (#36, FR-04) ------------------------------------------

class FakeEventSource {
  static last = null;
  constructor(url) {
    this.url = url;
    FakeEventSource.last = this;
  }
  send(status) {
    this.onmessage({ data: JSON.stringify(status) });
  }
}

const LIVE = {
  sequence: 5,
  phase: "brewing",
  brew_id: 7,
  profile: "hakim",
  recipe_id: "r-1",
  recipe_name: "House omni",
  pour: 2,
  pours: 2,
  target_temperature: "boiling point",
  grams: 241.5,
  water_ml: 250,
  water_of_ml: 300,
  pours_ml: [40, 260],
  grinding: false,
  seconds_left: 65,
  seconds_left_estimated: true,
  stale: false,
  last_report_at: "2026-12-27T07:00:05Z",
  message: null,
};

async function withStream(run) {
  globalThis.EventSource = FakeEventSource;
  try {
    await run();
  } finally {
    delete globalThis.EventSource;
  }
}

const liveValues = (page) =>
  page.elements.get("live-readings").children.map((child) => child.textContent);

test("a running brew shows live on every view, and anyone at the Pi can stop it", async () => {
  await withStream(async () => {
    const stops = [];
    const fake = hub(() => assert.fail("must not brew"), undefined, undefined, {
      onStop: async (url, options) => {
        stops.push({ url, ...options });
        return jsonAnswer(202, { id: 7, status: "started", stop_reason: "person" });
      },
    });
    const page = await loadScreen(fake.fetch);
    const $ = (id) => page.elements.get(id);
    assert.equal(FakeEventSource.last.url, "/api/v1/live-brew/stream");
    assert.equal($("live").hidden, true);

    FakeEventSource.last.send(LIVE);
    // On "Who's brewing?": the readings, and Stop, since the Pi stops any brew.
    assert.equal($("live").hidden, false);
    assert.equal($("live-recipe").textContent, "House omni");
    assert.equal($("live-pour").textContent, "Pour 2 of 2");
    assert.deepEqual(liveValues(page), [
      "Time left",
      "About 1:05",
      "Target temperature",
      "Boiling point",
    ]);
    assert.equal($("stop").hidden, false);
    assert.equal($("live-hint").hidden, true);

    // Hakim's brew, on his brother's screen: he can stop it too (#36).
    await tapName(page, "Brother");
    assert.equal($("live").hidden, false, "the brew shows on his screen too");
    assert.equal($("stop").hidden, false);
    assert.equal($("live-hint").hidden, true);
    $("stop").tap();
    assert.equal($("live-note").textContent, "Stopping…");
    await settle();
    await settle();
    assert.equal(stops.length, 1);
    assert.equal(stops[0].url, "/api/v1/profiles/brother/brews/7/stop");
    assert.equal(stops[0].headers["Finjan-Surface"], "pi");
    assert.equal($("live-note").textContent, "Stop sent. The machine is ending the brew.");
    assert.equal($("stop").hidden, true);

    FakeEventSource.last.send({ ...LIVE, sequence: 6, phase: "stopped" });
    assert.equal($("live").hidden, true);
  });
});

test("on \"Who's brewing?\", Stop goes in the name of the brew's own person", async () => {
  await withStream(async () => {
    const stops = [];
    const fake = hub(() => assert.fail("must not brew"), undefined, undefined, {
      onStop: async (url, options) => {
        stops.push({ url, ...options });
        return jsonAnswer(202, { id: 7, status: "started", stop_reason: "person" });
      },
    });
    const page = await loadScreen(fake.fetch);
    const $ = (id) => page.elements.get(id);
    FakeEventSource.last.send(LIVE);
    $("stop").tap();
    await settle();
    await settle();
    assert.deepEqual(
      stops.map((stop) => stop.url),
      ["/api/v1/profiles/hakim/brews/7/stop"],
    );
    assert.equal($("live-note").textContent, "Stop sent. The machine is ending the brew.");
  });
});

test("when the machine stops reporting, the screen says so and shows no old numbers", async () => {
  await withStream(async () => {
    const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
    const $ = (id) => page.elements.get(id);
    FakeEventSource.last.send(LIVE);
    FakeEventSource.last.send({
      ...LIVE,
      sequence: 6,
      stale: true,
      pour: null,
      grams: null,
      seconds_left: null,
      target_temperature: null,
    });
    assert.equal($("live-stale").hidden, false);
    assert.match($("live-stale").textContent, /The machine stopped reporting/);
    assert.deepEqual(liveValues(page), []);
    assert.equal($("live-pour").hidden, true);
  });
});

test("a brew the Pi started shows live, stops, and ends as stopped by you", async () => {
  await withStream(async () => {
    const running = {
      ...FINISHED,
      status: "running",
      position: 0,
      brew: { ...FINISHED.brew, id: 7, status: "started", grams: null, seconds: null },
    };
    const stopped = {
      ...FINISHED,
      brew: {
        ...FINISHED.brew,
        id: 7,
        status: "stopped",
        stop_reason: "person",
        message: "The brew was stopped from Finjan, as asked.",
      },
    };
    let read = running;
    const fake = hub(async () => jsonAnswer(202, running), undefined, async () => jsonAnswer(200, read), {
      onStop: async () => {
        read = stopped;
        return jsonAnswer(202, { id: 7, status: "started", stop_reason: "person" });
      },
    });
    const page = await loadScreen(fake.fetch);
    const $ = (id) => page.elements.get(id);
    await tapName(page, "Hakim");
    recipeButton(page, "House omni").tap();
    $("brew").tap();
    await settle();
    await settle();
    assert.equal($("result-title").textContent, "Brewing");
    FakeEventSource.last.send(LIVE);
    assert.equal($("live").hidden, false);
    assert.equal($("stop").hidden, false);
    $("stop").tap();
    await settle();
    await settle();
    FakeEventSource.last.send({ ...LIVE, sequence: 6, phase: "stopped" });
    // The next read of the request shows how it ended.
    await new Promise((resolve) => setTimeout(resolve, 1100));
    await settle();
    assert.equal($("result-title").textContent, "Stopped");
    assert.equal($("result-message").textContent, "The brew was stopped from Finjan, as asked.");
    assert.equal($("live").hidden, true);
  });
});

test("in Arabic the live panel reads in Arabic, right to left", async () => {
  await withStream(async () => {
    const page = await loadScreen(hub(() => assert.fail("must not brew"), undefined, undefined, {
      language: "ar",
    }).fetch);
    FakeEventSource.last.send(LIVE);
    assert.equal(page.documentElement.dir, "rtl");
    assert.equal(page.elements.get("live-pour").textContent, "الصبّة 2 من 2");
    assert.deepEqual(liveValues(page), [
      "الوقت المتبقي",
      "حوالي 1:05",
      "درجة الحرارة المستهدفة",
      "درجة الغليان",
    ]);
  });
});

// --- Guest mode (#38, FR-06) ------------------------------------------------------

test("with nothing on the guest menu, Who's brewing? has no Guest button", async () => {
  const page = await loadScreen(hub(() => assert.fail("must not brew")).fetch);
  assert.equal(page.elements.get("guest").hidden, true);
});

test("a guest picks from the short menu Hakim chose, with nothing personal shown", async () => {
  // r-2 is on the menu but can't brew now, so a guest doesn't see it.
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, {
    guestMenu: ["r-1", "r-2"],
    hakimsUsual: "r-1",
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  assert.equal($("guest").hidden, false);
  assert.equal($("guest").textContent, "Guest");

  $("guest").tap();
  // The tap shows the guest menu before the hub answers (NFR-19).
  assert.equal($("guest-home").hidden, false);
  await settle();
  await settle();
  const shown = $("guest-menu").children.map((item) => item.children[0].children[0].textContent);
  assert.deepEqual(shown, ["House omni"]);
  assert.equal($("guest-empty").hidden, true);
  // No names, history or settings (FR-06): no hello, usual, sync, sort or Phones.
  assert.equal($("home").hidden, true);
  assert.equal($("phones").hidden, true);
  assert.equal(markedText(page, "pi.guest_title"), "Welcome");
  // The guest's own profile, recipes and history are never asked for.
  const asked = fake.calls.map((call) => call.url);
  assert.ok(!asked.some((url) => url.startsWith("/api/v1/profiles/guest")), asked.join(", "));

  recipeButton(page, "House omni", "guest-menu").tap();
  assert.equal($("confirm").hidden, false);
  assert.equal($("make-usual").hidden, true, "the guest keeps no usual");
  assert.equal($("brew").hidden, false);
});

test("a guest brew takes one Confirm, counts as the guest's and ends on the names", async () => {
  let taps = 0;
  const fake = hub(async () => jsonAnswer(202, FINISHED), undefined, undefined, {
    guestMenu: ["r-1"],
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  const tap = (button) => {
    taps += 1;
    button.tap();
  };
  tap($("guest"));
  await settle();
  tap(recipeButton(page, "House omni", "guest-menu"));
  tap($("brew"));
  await settle();
  await settle();

  const sent = posts(fake);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].url, "/api/v1/profiles/guest/brews");
  assert.deepEqual(JSON.parse(sent[0].body), { recipe_id: "r-1", ready: ALL_IN_PLACE });
  assert.equal(sent[0].headers["Finjan-Surface"], "pi");
  assert.ok(sent[0].headers["Idempotency-Key"]);
  assert.equal(taps, 3);
  assert.equal($("result-title").textContent, "Finished");

  $("done").tap();
  assert.equal($("who").hidden, false);
  assert.equal($("phones").hidden, false);
});

test("a refused guest brew goes back to the guest menu, not anyone's recipes", async () => {
  const refusal = { error: { code: "not_on_guest_menu", message: "That recipe isn't on the guest menu." } };
  const fake = hub(async () => jsonAnswer(404, refusal), undefined, undefined, {
    guestMenu: ["r-1"],
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  $("guest").tap();
  await settle();
  recipeButton(page, "House omni", "guest-menu").tap();
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Not on the guest menu");
  $("done").tap();
  assert.equal($("guest-home").hidden, false);
  assert.equal($("home").hidden, true);
});

test("a guest's language switch changes only the screen", async () => {
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, {
    guestMenu: ["r-1"],
    language: "ar",
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  // The Pi starts in Hakim's language, and guest mode keeps it (decision 0029).
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  $("guest").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal($("guest").textContent, "ضيف");
  $("language").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
  assert.equal(fake.calls.filter((call) => call.method === "PUT").length, 0);
});

test("the guest's screens go back to Who's brewing? after a while with no tap", async () => {
  const intervals = [];
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, { guestMenu: ["r-1"] });
  const page = await loadScreen(fake.fetch, { intervals });
  const $ = (id) => page.elements.get(id);
  $("guest").tap();
  await settle();
  const idle = intervals.find((interval) => interval.ms === 5000).fn;
  const realNow = Date.now;
  Date.now = () => realNow() + 90000;
  try {
    idle();
  } finally {
    Date.now = realNow;
  }
  assert.equal($("who").hidden, false);
  assert.equal($("phones").hidden, false);
});

test("Hakim picks the guest menu from his own screen; his brother can't", async () => {
  const fake = hub(() => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  assert.equal($("open-guest-settings").hidden, true);
  $("not-me").tap();

  await tapName(page, "Hakim");
  assert.equal($("open-guest-settings").hidden, false);
  $("open-guest-settings").tap();
  assert.equal($("guest-settings").hidden, false);
  await settle();
  // Only his brewable recipes can go on the menu.
  const choices = $("guest-choices").children.map((item) => item.children[0]);
  assert.deepEqual(
    choices.map((button) => button.children[0].textContent),
    ["House omni"],
  );
  assert.equal(choices[0].getAttribute("aria-pressed"), "false");
  assert.equal($("guest-count").textContent, "0 of 6 on the guest menu");

  choices[0].tap();
  await settle();
  const put = fake.calls.find((call) => call.method === "PUT");
  assert.equal(put.url, "/api/v1/profiles/hakim/guest-menu/r-1");
  assert.equal(put.headers["Finjan-Surface"], "pi");
  assert.deepEqual(fake.menu, ["r-1"]);
  const on = $("guest-choices").children[0].children[0];
  assert.equal(on.getAttribute("aria-pressed"), "true");
  assert.equal(on.children[1].textContent, "On the guest menu");
  assert.equal($("guest-count").textContent, "1 of 6 on the guest menu");
  assert.equal($("guest").hidden, false, "the Guest button shows once a recipe is on the menu");

  on.tap();
  await settle();
  const removed = fake.calls.find((call) => call.method === "DELETE");
  assert.equal(removed.url, "/api/v1/profiles/hakim/guest-menu/r-1");
  assert.deepEqual(fake.menu, []);
  assert.equal($("guest").hidden, true);

  $("guest-settings-back").tap();
  assert.equal($("home").hidden, false);
});

// --- Choosing beans (#52) -------------------------------------------------------------

const bean = (id, name, status, more = {}) => ({
  id,
  name,
  status,
  roast_date: status === "unknown" ? null : "2026-12-20",
  ready_from: status === "unknown" ? null : "2026-12-27",
  ready_until: status === "unknown" ? null : "2027-01-19",
  weight_g: 250,
  grams_left: 200,
  in_use: false,
  ...more,
});
const BEANS = {
  bags: [
    bean(4, "Empty", "past", { grams_left: 0 }),
    bean(1, "Fresh Kenya", "resting", { in_use: true }),
    bean(2, "Guji", "ready"),
    bean(3, "Mystery", "unknown"),
  ],
  in_use_bag_id: 1,
  offered_bag_id: 2,
};

test("the confirm screen shows the bag in use, and Change beans offers the oldest rested bag first", async () => {
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, { stock: BEANS });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page);
  recipeButton(page, "House omni").tap();
  await settle();
  assert.equal($("confirm-beans").hidden, false);
  assert.equal($("confirm-beans-name").textContent, "Beans: Fresh Kenya");
  assert.match($("confirm-beans-status").textContent, /Resting: ready from 27 Dec 2026$/);

  $("change-beans").tap();
  assert.equal($("beans").hidden, false);
  const choices = $("bean-choices").children.map((item) => item.children[0]);
  assert.deepEqual(
    choices.map((button) => button.children[0].textContent),
    ["Guji", "Fresh Kenya", "Mystery"],
  );
  assert.ok(hasText(choices[0], "Use next"));
  assert.ok(hasText(choices[1], "In use"));
  assert.ok(hasText(choices[2], "Rest unknown: no roast date"));
  choices[0].tap();
  await settle();
  const sent = fake.calls.find((call) => call.url === "/api/v1/beans/in-use");
  assert.deepEqual(JSON.parse(sent.body), { bag_id: 2, profile_id: "hakim" });
  assert.equal(sent.headers["Finjan-Surface"], "pi");
  assert.equal($("confirm").hidden, false);
  assert.equal($("confirm-beans-name").textContent, "Beans: Guji");
});

test("tea and guests see no beans to choose", async () => {
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, { stock: BEANS, guestMenu: ["r-1"] });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  await tapName(page, "Brother");
  recipeButton(page, "Brother's tea").tap();
  await settle();
  assert.equal($("confirm-beans").hidden, true);
  $("not-me").tap();
  $("guest").tap();
  await settle();
  recipeButton(page, "House omni", "guest-menu").tap();
  await settle();
  assert.equal($("confirm-beans").hidden, true);
});

// --- A recipe sent from the iPhone (#179) -------------------------------------------

const SENT = {
  id: 7,
  recipe_id: "r-1",
  name: "House omni",
  recipe: {
    dripper: "omni", dose_g: 15, ratio: 16, grind: 50, grinder_speed_rpm: 90, bypass: null,
    pours: [{ water_ml: 240, temperature: 92, pattern: "spiral", flow_ml_s: 3, pause_s: 0 }],
  },
  water_ml: 240,
  version: "2026-12-30T08:00:00Z",
  newer_version: true,
  expires_at: "2026-12-31T08:00:00Z",
};

test("a sent recipe shows only to its person, with what it would brew, and brews by its id", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED), undefined, undefined, {
    sent: { hakim: SENT },
    guestMenu: ["r-1"],
  });
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  const asked = () => fake.calls.filter((call) => call.url.includes("sent-recipe")).length;
  $("guest").tap();
  await settle();
  assert.equal(asked(), 0); // nobody's is read on the names or for a guest
  $("guest-back").tap();
  await tapName(page, "Brother");
  assert.equal($("sent-panel").hidden, true);
  $("not-me").tap();
  await tapName(page);
  assert.equal($("sent-panel").hidden, false);
  recipeButton(page, "House omni", "sent").tap();
  await settle();
  assert.match($("confirm-detail").textContent, /^Version of 30 Dec 2026/);
  assert.equal($("confirm-newer").hidden, false);
  const lines = $("confirm-lines").children.map((item) => item.textContent);
  assert.ok(lines.includes("Grind 50, 90 RPM"));
  assert.ok(lines.some((line) => line.includes("240 ml of water")));
  assert.equal($("open-adjust").hidden, true); // it brews exactly as it was sent
  assert.equal($("make-usual").hidden, true);
  $("brew").tap();
  await settle();
  const [brewed] = posts(fake);
  assert.equal(brewed.url, "/api/v1/profiles/hakim/sent-recipe/brews");
  assert.deepEqual(JSON.parse(brewed.body), { sent_id: 7, ready: ALL_IN_PLACE });
  $("done").tap();
  assert.equal($("sent").children.length, 0); // the names show nothing of it
});

test("one cancelled, replaced or out of time while open can't be brewed, and says so", async () => {
  const sent = { hakim: SENT };
  const intervals = [];
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, { sent });
  const page = await loadScreen(fake.fetch, { intervals });
  const $ = (id) => page.elements.get(id);
  const status = intervals.find(({ ms }) => ms === 3000).fn;
  await tapName(page);
  recipeButton(page, "House omni", "sent").tap();
  await settle();
  status();
  await settle();
  assert.equal($("confirm").hidden, false); // still the same one
  delete sent.hakim;
  status();
  await settle();
  assert.equal($("home").hidden, false);
  assert.equal($("sent-panel").hidden, true);
  assert.equal($("sent-left").hidden, false);
  // An ordinary recipe is untouched by it: its own details, and no version.
  recipeButton(page, "House omni").tap();
  assert.equal($("confirm-lines").hidden, true);
  assert.equal($("confirm-newer").hidden, true);
  assert.equal($("confirm-detail").textContent, "Omni dripper");
});

// --- The startup animation (#225, decision 0071) -------------------------------

const store = (kept = {}) => ({
  kept,
  getItem: (key) => kept[key] ?? null,
  setItem: (key, value) => (kept[key] = value),
});

/** Start the screen in a browser that can play, with what it kept from before. */
async function withSplash(
  { session = store(), local = store(), play = async () => {}, still = false, intervals = [], ...options } = {},
  then = () => {},
) {
  const before = ["sessionStorage", "localStorage", "matchMedia", "performance"].map((name) => [
    name,
    Object.getOwnPropertyDescriptor(globalThis, name),
  ]);
  const set = (name, value) => Object.defineProperty(globalThis, name, { value, configurable: true });
  set("sessionStorage", session);
  set("localStorage", local);
  set("matchMedia", () => ({ matches: still }));
  set("performance", { now: () => 100 });
  FakeElement.prototype.play = play;
  FakeElement.prototype.getComputedTextLength = function () {
    const px = parseFloat(this.style.fontSize);
    return this.textContent.length * (px * 0.6 + parseFloat(this.style.letterSpacing));
  };
  const fake = hub(() => assert.fail("must not brew"), undefined, undefined, {
    machine: { busy: false, firmware_warning: null, link: "disconnected" },
    ...options,
  });
  try {
    const page = await loadScreen(options.fetch ?? fake.fetch, { intervals });
    const shown = { fake, page, session, local, $: (id) => page.elements.get(id) };
    await then(shown);
    return shown;
  } finally {
    delete FakeElement.prototype.play;
    delete FakeElement.prototype.getComputedTextLength;
    for (const [name, was] of before) {
      if (was) Object.defineProperty(globalThis, name, was);
      else delete globalThis[name];
    }
  }
}

test("the animation covers a working screen, and a tap only takes it away", async () => {
  const { fake, page, $, local } = await withSplash();
  assert.equal($("splash").hidden, false);
  assert.match($("splash-film").src, /^splash\/(celestial-orbit|first-roast)\.mp4$/);
  assert.notEqual($("splash-coffee").textContent, "");
  assert.ok(personButton(page, "Hakim"), "the names are ready under it");
  assert.ok(JSON.parse(local.kept["finjan.splashLast"]));
  $("splash").tap();
  assert.equal($("splash").hidden, true);
  assert.equal($("who").hidden, false, "nothing under it was pressed");
  await settle();
  assert.deepEqual(linkCalls(fake), ["connect"], "the first touch still connects (#217)");
  assert.deepEqual(posts(fake), []);
});

test("Celestial Orbit is the screensaver, and the touch that ends it plays First Roast", async () => {
  const intervals = [];
  const { fake, page, $, local } = await withSplash({ intervals }, async ({ $, local }) => {
    $("splash").tap();
    await settle();
    const turn = JSON.parse(local.kept["finjan.splashLast"]).clip;
    await after(121000, intervals.find((interval) => interval.ms === 2000).fn);
    assert.equal($("saver").hidden, false);
    assert.equal($("saver-film").playbackRate, 0.5);
    assert.equal($("splash").hidden, true);
    const coffee = $("saver-coffee").textContent;
    $("saver").tap();
    assert.equal($("saver").hidden, true);
    assert.equal($("splash").hidden, false);
    assert.equal($("splash-coffee").textContent, coffee, "the coffee that was on the screensaver");
    assert.equal($("splash-film").src, "splash/first-roast.mp4");
    assert.equal(JSON.parse(local.kept["finjan.splashLast"]).clip, turn, "the next start keeps its turn");
    $("splash").tap();
    assert.equal($("splash").hidden, true, "a second tap skips it");
    await settle();
  });
  assert.equal($("who").hidden, false);
  assert.deepEqual(linkCalls(fake), ["connect", "connect"], "each wake connects");
  assert.deepEqual(posts(fake), []);
  assert.ok(personButton(page, "Hakim") && local);
});

test("the animation shows the owner's language", async () => {
  const { $ } = await withSplash({ language: "ar" });
  assert.match($("splash-coffee").textContent, /[\u0600-\u06ff]/);
  assert.equal($("splash-coffee").style.letterSpacing, "0px");
  $("splash").tap();
});

test("the animation plays once until the browser closes", async () => {
  const { session, local, $ } = await withSplash();
  $("splash").tap();
  const again = await withSplash({ session, local });
  assert.equal(again.$("splash").hidden, true);
});

test("the animation gives way to a brew, a lost hub, a failure and reduced motion", async () => {
  const hidden = async (options) => (await withSplash(options)).$("splash").hidden;
  assert.equal(await hidden({ machine: { busy: true, firmware_warning: null } }), true, "a brew");
  assert.equal(await hidden({ fetch: async () => Promise.reject(new Error("away")) }), true, "no hub");
  assert.equal(await hidden({ play: async () => Promise.reject(new Error("blocked")) }), true, "no autoplay");
  assert.equal(await hidden({ still: true }), true, "reduced motion");
  const { $ } = await withSplash();
  for (const listener of $("splash-film").listeners.error) listener({});
  assert.equal($("splash").hidden, true, "a missing file");
});

test("a browser that keeps nothing still shows the animation and can leave it", async () => {
  const broken = { getItem: () => assert.fail("no storage"), setItem: () => assert.fail("no storage") };
  const { $ } = await withSplash({ session: broken, local: broken });
  assert.equal($("splash").hidden, false);
  $("splash").tap();
  assert.equal($("splash").hidden, true);
});
