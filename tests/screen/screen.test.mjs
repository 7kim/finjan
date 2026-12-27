// Tests for the Pi touchscreen's page script (#20), on a small fake page.
//
// It loads screen.js against the ids in index.html, with a fake fetch that
// answers like the hub API, and taps through: pick a recipe, tap Brew, see
// the result. It checks each tap changes the screen before the hub answers
// (NFR-19), that Brew sends one idempotency key, and that "Try again" sends
// the same key again. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const SCREEN = new URL("../../src/finjan/api/pi_screen/", import.meta.url);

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
    addEventListener() {},
  };
}

const RECIPES = {
  recipes: [
    { id: "r-1", name: "House omni", dripper: "omni", brewable: true, not_brewable_reason: null },
    { id: "r-2", name: "Odd one", dripper: "x", brewable: false, not_brewable_reason: "Bad grind." },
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

function hub(onBrew, onReady = () => assert.fail("must not answer"), onRead = onReady) {
  const calls = [];
  const fetch = async (url, options = {}) => {
    calls.push({ url, ...options });
    if (url === "/api/v1/recipes") return jsonAnswer(200, RECIPES);
    if (url === "/api/v1/machine") return jsonAnswer(200, { busy: false, firmware_warning: null });
    if (url === "/api/v1/queue") return jsonAnswer(200, { busy: false, running: null, waiting: [] });
    if (url === "/api/v1/brews?limit=1") return jsonAnswer(200, { brews: [] });
    if (url === "/api/v1/brews" && options.method === "POST") return onBrew(options);
    if (url.endsWith("/ready") && options.method === "POST") return onReady(url, options);
    if (url.startsWith("/api/v1/queue/")) return onRead(url, options);
    throw new Error(`unexpected call ${url}`);
  };
  return { calls, fetch };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

async function loadScreen(fetch) {
  const page = fakePage();
  globalThis.document = page;
  globalThis.fetch = fetch;
  globalThis.setInterval = () => 0;
  // A fresh copy of the script for each test.
  await import(`${new URL("screen.js", SCREEN)}?run=${Math.random()}`);
  await settle();
  await settle();
  return page;
}

const READY_ITEMS = ["beans", "filter", "water", "cup"];
const ALL_IN_PLACE = { said_by: "person", in_place: READY_ITEMS };

/** Tick the ready check's four boxes, as a person does before Brew (#28). */
function tickAll(page, name = "confirm-ready") {
  for (const item of READY_ITEMS) page.elements.get(`${name}-${item}`).tick();
}

function recipeButton(page, name) {
  return page.elements.get("recipes").find((node) => node.tagName === "BUTTON" &&
    node.children.some((child) => child.textContent === name));
}

test("pick a recipe, tap Brew, see it finish", async () => {
  let answer;
  const brewAnswered = new Promise((resolve) => (answer = resolve));
  const fake = hub(() => brewAnswered);
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);

  assert.equal($("recipes").children.length, 2);
  assert.equal($("no-recipes").hidden, true);

  recipeButton(page, "House omni").tap();
  assert.equal($("confirm").hidden, false);
  assert.equal($("confirm-name").textContent, "House omni");
  assert.equal($("brew").hidden, false);
  // Brew waits for the ready check: all four ticked (#28).
  assert.equal($("brew").disabled, true);
  tickAll(page);
  assert.equal($("brew").disabled, false);

  $("brew").tap();
  // The screen answers the tap before the hub does (NFR-19).
  assert.equal($("progress").hidden, false);
  assert.equal($("result-title").textContent, "Starting");
  assert.equal($("done").hidden, true);

  const posts = fake.calls.filter((call) => call.method === "POST");
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(posts[0].body), { recipe_id: "r-1", ready: ALL_IN_PLACE });
  assert.ok(posts[0].headers["Idempotency-Key"]);
  assert.equal(posts[0].headers["Finjan-Surface"], "pi");

  answer(jsonAnswer(202, FINISHED));
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  assert.equal($("result-lines").children.length, 2);
  assert.equal($("done").hidden, false);

  $("done").tap();
  assert.equal($("home").hidden, false);
});

test("a refusal shows the hub's plain message and is not retried", async () => {
  const fake = hub(async () =>
    jsonAnswer(409, {
      error: { code: "not_on_standby", message: "Go back to the home screen.", details: [] },
    }),
  );
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  recipeButton(page, "House omni").tap();
  tickAll(page);
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Go back to the home screen");
  assert.equal($("result-message").textContent, "Go back to the home screen.");
  assert.equal($("retry").hidden, true);
  assert.equal(fake.calls.filter((call) => call.method === "POST").length, 1);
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
  recipeButton(page, "House omni").tap();
  tickAll(page);
  $("brew").tap();
  await settle();
  assert.equal($("result-title").textContent, "Can't reach Finjan");
  assert.equal($("retry").hidden, false);

  $("retry").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  const keys = fake.calls
    .filter((call) => call.method === "POST")
    .map((call) => call.headers["Idempotency-Key"]);
  assert.equal(keys.length, 2);
  assert.equal(keys[0], keys[1]);
});

test("a recipe that can't brew shows why and has no Brew button", async () => {
  const fake = hub(async () => assert.fail("must not brew"));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  recipeButton(page, "Odd one").tap();
  assert.equal($("brew").hidden, true);
  assert.match($("confirm-detail").textContent, /Bad grind\./);
});

test("skip the check sends an override for this one brew, said by a person", async () => {
  const fake = hub(async () => jsonAnswer(202, FINISHED));
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  recipeButton(page, "House omni").tap();
  $("confirm-ready-cup").tick();
  $("skip-check").tap();
  await settle();
  const posts = fake.calls.filter((call) => call.method === "POST");
  assert.deepEqual(JSON.parse(posts[0].body), {
    recipe_id: "r-1",
    ready: { said_by: "person", in_place: ["cup"], override: true },
  });
  assert.equal(posts[0].headers["Finjan-Surface"], "pi");
  assert.equal(posts[0].headers["Finjan-AI"], undefined);
});

test("a queued brew asks the ready check again when its turn comes", async () => {
  const waiting = { request_id: 7, status: "waiting", position: 1, message: null, brew: null };
  const asking = {
    request_id: 7,
    status: "running",
    position: 0,
    message: null,
    brew: null,
    ready_check_answer_by: "2026-12-27T08:05:00Z",
  };
  const readyCalls = [];
  const fake = hub(
    async () => jsonAnswer(202, waiting),
    async (url, options) => {
      readyCalls.push({ url, options });
      return jsonAnswer(200, { ...FINISHED, request_id: 7 });
    },
    async () => jsonAnswer(200, asking),
  );
  const timers = [];
  const page = await loadScreen(fake.fetch);
  const { setTimeout: realSetTimeout, clearTimeout: realClearTimeout } = globalThis;
  globalThis.setTimeout = (fn) => {
    timers.push(fn);
    return timers.length;
  };
  globalThis.clearTimeout = () => {};
  const $ = (id) => page.elements.get(id);
  recipeButton(page, "House omni").tap();
  tickAll(page);
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Waiting its turn");

  // The next read (the newest timer: the poll) finds its turn has come and it asks again.
  await timers.at(-1)();
  await settle();
  assert.equal($("turn").hidden, false);
  assert.equal($("turn-brew").disabled, true);
  tickAll(page, "turn-ready");
  $("turn-brew").tap();
  await settle();
  await settle();
  assert.equal(readyCalls.length, 1);
  assert.equal(readyCalls[0].url, "/api/v1/queue/7/ready");
  assert.deepEqual(JSON.parse(readyCalls[0].options.body), ALL_IN_PLACE);
  assert.equal($("result-title").textContent, "Finished");
  globalThis.setTimeout = realSetTimeout;
  globalThis.clearTimeout = realClearTimeout;
});

// --- Arabic and English (#31) -------------------------------------------------

/** The hub, with Hakim's profile in `language` and a PUT that saves a new one. */
function hubWithLanguage(language, saves = true) {
  const fake = hub(() => assert.fail("must not brew"));
  const profile = { id: "hakim", name: "Hakim", language };
  const fetch = async (url, options = {}) => {
    if (url === "/api/v1/profiles/hakim") {
      fake.calls.push({ url, ...options });
      return jsonAnswer(200, profile);
    }
    if (url === "/api/v1/profiles/hakim/language" && options.method === "PUT") {
      fake.calls.push({ url, ...options });
      if (!saves) return jsonAnswer(500, { error: { code: "internal_error", message: "No." } });
      profile.language = JSON.parse(options.body).language;
      return jsonAnswer(200, profile);
    }
    return fake.fetch(url, options);
  };
  return { calls: fake.calls, fetch };
}

const markedText = (page, key) => page.marked.find((el) => el.dataset.i18n === key).textContent;

test("the Pi opens in its profile's language, and Arabic runs right to left", async () => {
  const page = await loadScreen(hubWithLanguage("ar").fetch);
  const $ = (id) => page.elements.get(id);
  await settle();
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(markedText(page, "pi.pick"), "اختر وصفة");
  assert.equal(markedText(page, "ready.cup"), "كوب تحت المقطّر");
  assert.equal($("brew").textContent, "حضّر");
  assert.equal($("busy").textContent, "الآلة متاحة.");
  // The switch names English, in English.
  assert.equal($("language").textContent, "English");
  assert.equal($("language").lang, "en");
  // A recipe's own name stays as written; Finjan's words around it are Arabic.
  const button = recipeButton(page, "House omni");
  assert.equal(button.children[0].dir, "auto");
  assert.equal(button.children[1].textContent, "مقطّر Omni");
  recipeButton(page, "Odd one").tap();
  assert.equal($("confirm-detail").textContent, "لا يمكن تحضير هذه الوصفة. Bad grind.");
});

test("one tap switches the Pi's language and saves it to the profile", async () => {
  const fake = hubWithLanguage("en");
  const page = await loadScreen(fake.fetch);
  const $ = (id) => page.elements.get(id);
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
  assert.equal($("language").textContent, "العربية");
  assert.equal($("brew").textContent, "Brew");

  $("language").tap();
  // The screen changes before the hub answers (NFR-19).
  assert.deepEqual(page.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal($("brew").textContent, "حضّر");
  await settle();
  const put = fake.calls.find((call) => call.method === "PUT");
  assert.equal(put.url, "/api/v1/profiles/hakim/language");
  assert.deepEqual(JSON.parse(put.body), { language: "ar" });
  assert.equal(put.headers["Finjan-Surface"], "pi");
  assert.equal($("language-note").hidden, true);

  $("language").tap();
  await settle();
  assert.deepEqual(page.documentElement, { lang: "en", dir: "ltr" });
  assert.equal(markedText(page, "pi.pick"), "Pick a recipe");
});

test("a result on screen shows again in the new language", async () => {
  const fake = hubWithLanguage("en");
  const brewed = hub(() => jsonAnswer(202, FINISHED));
  const fetch = async (url, options = {}) =>
    url === "/api/v1/brews" && options.method === "POST" ? brewed.fetch(url, options) : fake.fetch(url, options);
  const page = await loadScreen(fetch);
  const $ = (id) => page.elements.get(id);
  recipeButton(page, "House omni").tap();
  tickAll(page);
  $("brew").tap();
  await settle();
  await settle();
  assert.equal($("result-title").textContent, "Finished");
  $("language").tap();
  assert.equal($("result-title").textContent, "انتهى");
  assert.equal($("done").textContent, "تم");
  const lines = $("result-lines").children.map((item) => item.textContent);
  assert.deepEqual(lines, ["الوزن: 240 غ", "الوقت: 3:20"]);
});

test("a language the hub couldn't save says so, and the screen keeps it", async () => {
  const page = await loadScreen(hubWithLanguage("en", false).fetch);
  const $ = (id) => page.elements.get(id);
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
    if (url === "/api/v1/recipes?sort=most_used") {
      base.calls.push({ url, ...options });
      return jsonAnswer(200, SORTED);
    }
    if (url === "/api/v1/recipes?sort=rating") return jsonAnswer(200, NO_RATINGS);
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
  assert.ok(fake.calls.some((call) => call.url === "/api/v1/recipes?sort=most_used"));
  assert.ok(fake.calls.every((call) => !call.method || call.method === "GET"));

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
  assert.equal($("sort-note").hidden, true);
  sortButton(page, "Rating").tap();
  await settle();
  await settle();
  assert.equal($("sort-note").hidden, false);
  assert.equal($("sort-note").textContent, "No cup ratings yet, so this list is in name order.");
});

test("in Arabic, the sort buttons, each line and the note read in Arabic", async () => {
  const page = await loadScreen(sortingHub(hubWithLanguage("ar")).fetch);
  const $ = (id) => page.elements.get(id);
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
