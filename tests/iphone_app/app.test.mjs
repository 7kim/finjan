// Tests for the iPhone web app's page script (#30), on a small fake page.
//
// It loads app.js against the ids in index.html, with a fake fetch that answers
// like the hub, and checks: a signed-in phone opens on its own profile with no
// picker; a new phone is asked for the code and signs in with it; a wrong code
// is shown; signing out takes two taps; a phone without Tailscale is told so;
// and an unreachable hub offers "Try again". Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const APP = new URL("../../src/finjan/api/iphone_app/", import.meta.url);

class FakeElement {
  constructor(tag, id) {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.value = "";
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

const HAKIMS_PHONE = {
  phone: { id: 3, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z", last_seen_at: "x" },
  profile: { id: "hakim", name: "Hakim" },
};
const NOT_SIGNED_IN = { error: { code: "phone_not_signed_in", message: "Not signed in." } };

const answer = (status, body) => ({ ok: status < 400, status, json: async () => body });
const settle = () => new Promise((resolve) => setImmediate(resolve));

function hub(routes) {
  const calls = [];
  const fetch = async (url, options = {}) => {
    const method = options.method ?? "GET";
    calls.push({ url, method, ...options });
    const route = routes[`${method} ${url}`];
    if (!route) throw new Error(`unexpected call ${method} ${url}`);
    return route(options);
  };
  return { calls, fetch };
}

let lastPage = null;

async function load(fetch) {
  const page = fakePage();
  lastPage = page;
  globalThis.document = page;
  globalThis.fetch = fetch;
  await import(`${new URL("app.js", APP)}?run=${Math.random()}`);
  await settle();
  await settle();
  return page.elements;
}

const shown = (els) => ["loading", "signin", "home", "problem"].filter((id) => !els.get(id).hidden);
const MACHINE = { "GET /api/v1/machine": () => answer(200, { connected: true, busy: false }) };

test("a signed-in phone opens on its own profile, with no picker", async () => {
  const { calls, fetch } = hub({ "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE), ...MACHINE });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["home"]);
  assert.equal(els.get("hello").textContent, "Hello, Hakim");
  assert.equal(els.get("who").textContent, "Hakim");
  assert.equal(els.get("machine").textContent, "The machine is ready.");
  assert.ok(calls.every((call) => call.url.startsWith("/api/v1/")));
  assert.ok(calls.every((call) => call.credentials === "same-origin"));
});

test("a new phone signs in once with the code from the Pi", async () => {
  let signedIn = false;
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => (signedIn ? answer(200, HAKIMS_PHONE) : answer(401, NOT_SIGNED_IN)),
    "POST /api/v1/phone/sign-in": () => {
      signedIn = true;
      return answer(200, HAKIMS_PHONE);
    },
    ...MACHINE,
  });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["signin"]);
  els.get("code").value = "123 456";
  els.get("signin-form").fire("submit");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["home"]);
  const post = calls.find((call) => call.method === "POST");
  assert.deepEqual(JSON.parse(post.body), { code: "123456" });
  assert.equal(post.headers["Finjan-Surface"], "iphone");
  assert.equal(els.get("code").value, "");
});

test("a short code is caught before anything is sent", async () => {
  const { calls, fetch } = hub({ "GET /api/v1/phone": () => answer(401, NOT_SIGNED_IN) });
  const els = await load(fetch);
  els.get("code").value = "12";
  els.get("signin-form").fire("submit");
  await settle();
  assert.equal(els.get("signin-message").hidden, false);
  assert.match(els.get("signin-message").textContent, /6 digits/);
  assert.equal(calls.filter((call) => call.method === "POST").length, 0);
});

test("a wrong code shows the hub's message and lets them try again", async () => {
  const { fetch } = hub({
    "GET /api/v1/phone": () => answer(401, NOT_SIGNED_IN),
    "POST /api/v1/phone/sign-in": () =>
      answer(403, { error: { code: "sign_in_code_wrong", message: "That code didn't work." } }),
  });
  const els = await load(fetch);
  els.get("code").value = "000000";
  els.get("signin-form").fire("submit");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["signin"]);
  assert.equal(els.get("signin-message").textContent, "That code didn't work.");
  assert.equal(els.get("signin-button").disabled, false);
});

test("signing out asks first, then shows the sign-in", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE),
    "DELETE /api/v1/phone": () => answer(200, HAKIMS_PHONE.phone),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("signout").fire("click");
  assert.equal(els.get("signout-confirm").hidden, false);
  els.get("signout-no").fire("click");
  assert.equal(els.get("signout-confirm").hidden, true);
  assert.equal(calls.filter((call) => call.method === "DELETE").length, 0);
  els.get("signout").fire("click");
  els.get("signout-yes").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["signin"]);
  const signOut = calls.find((call) => call.method === "DELETE");
  assert.equal(signOut.headers["Finjan-Surface"], "iphone");
});

test("a phone without Tailscale is told to turn it on", async () => {
  const { fetch } = hub({
    "GET /api/v1/phone": () =>
      answer(403, { error: { code: "not_over_tailscale", message: "Turn on Tailscale." } }),
  });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["problem"]);
  assert.equal(els.get("problem-title").textContent, "Turn on Tailscale");
});

test("an unreachable hub offers Try again, which asks again", async () => {
  let reachable = false;
  const { fetch } = hub({
    "GET /api/v1/phone": () => {
      if (!reachable) throw new TypeError("Load failed");
      return answer(200, HAKIMS_PHONE);
    },
    ...MACHINE,
  });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["problem"]);
  assert.equal(els.get("problem-title").textContent, "Can't reach Finjan");
  reachable = true;
  els.get("retry").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["home"]);
});

// --- Arabic and English (#31) -------------------------------------------------

const markedText = (key) => lastPage.marked.find((el) => el.dataset.i18n === key).textContent;

function withNavigatorLanguages(languages) {
  Object.defineProperty(globalThis, "navigator", { value: { languages }, configurable: true });
}

test("a signed-in phone opens in its profile's language, right to left for Arabic", async () => {
  const arabic = { ...HAKIMS_PHONE, profile: { ...HAKIMS_PHONE.profile, language: "ar" } };
  const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, arabic), ...MACHINE });
  const els = await load(fetch);
  assert.deepEqual(lastPage.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(els.get("hello").textContent, "أهلًا، Hakim");
  assert.equal(els.get("machine").textContent, "الآلة جاهزة.");
  assert.equal(els.get("signout").textContent, "سجّل خروج هذا الهاتف");
  assert.equal(markedText("app.this_phone"), "هذا الهاتف");
  assert.match(els.get("phone-note").textContent, /^هذا هاتف Hakim، سُجّل دخوله في 27 /);
  assert.equal(els.get("language").textContent, "English");
});

test("the switch changes the app at once and saves it to the phone's profile", async () => {
  const saved = [];
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE),
    "PUT /api/v1/profiles/hakim/language": (options) => {
      saved.push(JSON.parse(options.body).language);
      return answer(200, { id: "hakim", name: "Hakim", language: saved.at(-1) });
    },
    ...MACHINE,
  });
  const els = await load(fetch);
  assert.deepEqual(lastPage.documentElement, { lang: "en", dir: "ltr" });
  els.get("language").fire("click");
  assert.deepEqual(lastPage.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(els.get("hello").textContent, "أهلًا، Hakim");
  await settle();
  assert.deepEqual(saved, ["ar"]);
  const put = calls.find((call) => call.method === "PUT");
  assert.equal(put.headers["Finjan-Surface"], "iphone");
  assert.equal(els.get("language-note").hidden, true);
});

test("before it signs in, a phone set to Arabic shows the sign-in in Arabic", async () => {
  withNavigatorLanguages(["ar-AE"]);
  try {
    const { calls, fetch } = hub({ "GET /api/v1/phone": () => answer(401, NOT_SIGNED_IN) });
    const els = await load(fetch);
    assert.deepEqual(shown(els), ["signin"]);
    assert.deepEqual(lastPage.documentElement, { lang: "ar", dir: "rtl" });
    assert.equal(markedText("app.signin_title"), "سجّل دخول هذا الهاتف");
    assert.equal(els.get("signin-button").textContent, "تسجيل الدخول");
    els.get("code").value = "12";
    els.get("signin-form").fire("submit");
    assert.equal(els.get("signin-message").textContent, "اكتب الأرقام الستة كلها من الرمز الظاهر على جهاز Pi.");
    // Switching before sign-in changes only this page: there is no profile to save to.
    els.get("language").fire("click");
    assert.deepEqual(lastPage.documentElement, { lang: "en", dir: "ltr" });
    assert.equal(els.get("signin-message").textContent, "Type all 6 digits of the code from the Pi.");
    await settle();
    assert.ok(calls.every((call) => call.method === "GET"));
  } finally {
    withNavigatorLanguages(["en-US"]);
  }
});

// --- The phone's own recipe list, sorted (#46) --------------------------------

const BROTHERS_PHONE = {
  phone: { id: 5, profile: "brother", signed_in_at: "2026-12-27T07:00:00Z", last_seen_at: "x" },
  profile: { id: "brother", name: "Brother", language: "en" },
};
const listed = (sort, sortNote = null) => ({
  recipes: [
    { id: "b-2", name: "Odd one", dripper: "x", brewable: false, not_brewable_reason: "Bad.",
      favourite: false, brews: 0, last_brewed_at: null, rating: null },
    { id: "b-1", name: "Brother's tea", dripper: "tea", brewable: true,
      not_brewable_reason: null, favourite: true, brews: 3, last_brewed_at: "x", rating: null },
  ],
  last_sync: null,
  sort,
  sort_note: sortNote,
});
const RECIPE_ROUTES = {
  "GET /api/v1/profiles/brother/recipes?sort=name": () => answer(200, listed("name")),
  "GET /api/v1/profiles/brother/recipes?sort=most_used": () => answer(200, listed("most_used")),
  "GET /api/v1/profiles/brother/recipes?sort=rating": () =>
    answer(200, listed("rating", "No cup ratings yet, so this list is in name order.")),
};

test("the phone lists its own profile's recipes, in the sort it keeps", async () => {
  const kept = new Map();
  globalThis.localStorage = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => kept.set(key, value),
  };
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, BROTHERS_PHONE),
    ...RECIPE_ROUTES,
    ...MACHINE,
  });
  const els = await load(fetch);
  const sorts = els.get("sort").children;
  assert.deepEqual(sorts.map((b) => b.textContent),
    ["Name", "Favourites", "Rating", "Recent", "Most used"]);
  assert.equal(sorts[0].getAttribute("aria-pressed"), "true");
  assert.ok(sorts.every((b) => b.className.startsWith("button ")));

  sorts.find((b) => b.textContent === "Most used").fire("click");
  await settle();
  const items = els.get("recipes").children;
  // The brewable one first; each line says what its place comes from.
  assert.deepEqual(items.map((item) => item.children[0].textContent), ["Brother's tea", "Odd one"]);
  assert.equal(items[0].children[1].textContent, "Tea · Favourite · Brewed 3 times");
  assert.equal(kept.get("finjan.recipeSort.brother"), "most_used");
  assert.equal(els.get("sort-note").hidden, true);

  els.get("sort").children.find((b) => b.textContent === "Rating").fire("click");
  await settle();
  assert.equal(els.get("sort-note").hidden, false);
  assert.match(els.get("sort-note").textContent, /No cup ratings yet/);

  // Only this phone's own profile is ever asked for, and nothing is changed.
  const recipeCalls = calls.filter((call) => call.url.includes("/recipes"));
  assert.ok(recipeCalls.every((call) => call.url.startsWith("/api/v1/profiles/brother/")));
  assert.ok(calls.every((call) => call.method === "GET"));

  // Opened again, the phone starts on the sort it kept.
  const again = await load(fetch);
  const chosen = again.get("sort").children.find((b) => b.getAttribute("aria-pressed") === "true");
  assert.equal(chosen.textContent, "Rating");
  delete globalThis.localStorage;
});

test("the recipe list follows the switch into Arabic", async () => {
  const { fetch } = hub({
    "GET /api/v1/phone": () => answer(200, BROTHERS_PHONE),
    "PUT /api/v1/profiles/brother/language": () => answer(200, {}),
    ...RECIPE_ROUTES,
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("sort").children.find((b) => b.textContent === "Rating").fire("click");
  await settle();
  els.get("language").fire("click");
  await settle();
  const sorts = els.get("sort").children.map((b) => b.textContent);
  assert.deepEqual(sorts, ["الاسم", "المفضّلة", "التقييم", "الأحدث", "الأكثر استخدامًا"]);
  // The hub's English note is shown in Arabic, by its sort.
  assert.equal(els.get("sort-note").textContent,
    "لا توجد تقييمات للأكواب بعد، لذلك القائمة مرتّبة حسب الاسم.");
  assert.equal(els.get("recipes").children[0].children[1].textContent, "شاي · مفضّلة");
});

test("when the recipes can't be read, the rest of the home screen still shows", async () => {
  const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE), ...MACHINE });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["home"]);
  assert.equal(els.get("machine").textContent, "The machine is ready.");
  assert.equal(els.get("recipes-message").hidden, false);
  assert.equal(els.get("recipes-message").textContent,
    "Finjan couldn't read your recipes just now.");
});
