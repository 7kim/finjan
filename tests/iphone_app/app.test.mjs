// Tests for the iPhone web app's page script (#30), on a small fake page.
//
// It loads app.js against the ids in index.html, with a fake fetch that answers
// like the hub, and checks: a signed-in phone opens on its own profile with no
// picker; a new phone is asked for the code and signs in with it; a wrong code
// is shown; signing out takes two taps; a phone without Tailscale is told so;
// and an unreachable hub offers "Try again". Brew my usual (#34): the home shows
// the usual with a Brew button; Confirm comes first; the brew names no profile or
// recipe; a double tap is one brew; a queued brew asks for a new Confirm at its turn; and a retry after the hub couldn't be reached sends the same key. Every
// value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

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

async function load(fetch, extra = {}) {
  const page = Object.assign(fakePage(), extra);
  lastPage = page;
  globalThis.document = page;
  globalThis.fetch = fetch;
  await import(`${new URL("app.js", APP)}?run=${Math.random()}`);
  await settle();
  await settle();
  return page.elements;
}

const VIEWS = ["loading", "signin", "home", "check", "progress", "problem"];
const shown = (els) => VIEWS.filter((id) => !els.get(id).hidden);
const FREE_QUEUE = { busy: false, running: null, waiting: [] };
const MACHINE = {
  "GET /api/v1/machine": () => answer(200, { connected: true, busy: false }),
  "GET /api/v1/queue": () => answer(200, FREE_QUEUE),
};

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

// --- Brew my usual (#34) ------------------------------------------------------

const USUAL = {
  id: "r-1",
  name: "House omni",
  dripper: "omni",
  brewable: true,
  not_brewable_reason: null,
};
const WITH_USUAL = { ...HAKIMS_PHONE, usual: USUAL };
const FINISHED = {
  request_id: 4,
  profile: "hakim",
  recipe_id: "r-1",
  status: "done",
  position: null,
  message: null,
  ready_check_answer_by: null,
  brew: { id: 9, profile: "hakim", status: "finished", ok: true, grams: 241.5, seconds: 185 },
};
const ITEMS = ["beans", "filter", "water", "cup"];


test("the home shows the profile's usual with a Brew button", async () => {
  const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, WITH_USUAL), ...MACHINE });
  const els = await load(fetch);
  assert.deepEqual(shown(els), ["home"]);
  assert.equal(els.get("usual-name").textContent, "House omni");
  assert.equal(els.get("brew").hidden, false);
});

test("with no usual yet there is no Brew button", async () => {
  const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE), ...MACHINE });
  const els = await load(fetch);
  assert.equal(els.get("usual-name").textContent, "No usual yet");
  assert.match(els.get("usual-note").textContent, /on the Pi/);
  assert.equal(els.get("brew").hidden, true);
});

test("two taps brew the usual: Brew, then Confirm", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  assert.deepEqual(shown(els), ["check"]);
  assert.equal(els.get("check-recipe").textContent, "House omni");
  assert.equal(els.get("check-title").hidden, true);
  assert.equal(els.get("check-brew").textContent, "Confirm");
  assert.equal(calls.filter((call) => call.method === "POST").length, 0);

  // A double tap of Confirm is one brew (#251).
  els.get("check-brew").fire("click");
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.equal(calls.filter((call) => call.method === "POST").length, 1);
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Finished");
  assert.equal(els.get("result-detail").textContent, "In the cup: 242 ml · Time: 3:05");
  const post = calls.find((call) => call.method === "POST");
  assert.equal(post.url, "/api/v1/phone/usual/brews");
  // No profile and no recipe: the hub takes both from this phone's cookie.
  assert.deepEqual(JSON.parse(post.body), {
    ready: { said_by: "person", in_place: ITEMS },
  });
  assert.equal(post.headers["Finjan-Surface"], "iphone");
  assert.equal(post.headers["Finjan-AI"], undefined);
  assert.ok(post.headers["Idempotency-Key"].length >= 16);
  assert.equal(post.credentials, "same-origin");

  els.get("done").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["home"]);
});

/** The app with Gahwaji's card for an iced brew on the chat's screen. ``tap`` presses its button. */
async function withBrewCard(routes = {}, phone = WITH_USUAL) {
  const card = {
    id: "c-2", action: "brew", name: "House omni", recipe_id: "r-1", water_ml: 150, one_time: null,
    changes: null, adjusts: null, bag: null, then_brew: false,
    recipe: { dripper: "omni", dose_g: 15, ratio: 10, grind: 50, grinder_speed_rpm: 90, pours: [], bypass: null, ice_g: 90 },
  };
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, phone),
    "POST /api/v1/phone/chat": () => answer(200, { text: "Here it is.", card, did: null, queue: null }),
    "POST /api/v1/phone/cards/c-2/confirm": () => answer(200, { brew: FINISHED, can_undo: false, next: null }),
    ...MACHINE,
    ...routes,
  });
  const els = await load(fetch);
  els.get("open-chat").fire("click");
  els.get("chat-text").value = "Brew it";
  await els.get("chat-form").onsubmit({ preventDefault() {} });
  clock += 1000; // the person reads the card
  const all = (node) => [node, ...node.children.flatMap(all)];
  const box = all(els.get("chat-turns"));
  const confirm = box.find((node) => node.textContent === "Confirm");
  return { els, confirm, texts: box.map((node) => node.textContent), posts: (end) => calls.filter((call) => call.method === "POST" && call.url.endsWith(end)) };
}

test("Confirm on Gahwaji's brew card starts one brew, with no second check (#251)", async () => {
  const { els, confirm, texts, posts } = await withBrewCard();
  assert.ok(texts.includes("Confirm that these are in place"));
  assert.ok(texts.includes("A cup with 90 g of ice under the dripper"));
  confirm.onclick();
  confirm.onclick();
  await settle();
  await settle();
  const [post, ...more] = posts("/confirm");
  assert.equal(more.length, 0);
  assert.deepEqual(JSON.parse(post.body), { ready: { said_by: "person", in_place: ITEMS } });
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Finished");
});

test("while a filter rinse runs, neither the screen's Confirm nor the card's starts a brew", async () => {
  const phone = { ...WITH_USUAL, profile: { ...WITH_USUAL.profile, rinse_ml: 60 } };
  let rinsed;
  const { els, confirm, posts } = await withBrewCard(
    { "POST /api/v1/phone/rinse": () => new Promise((resolve) => (rinsed = resolve)) },
    phone,
  );
  els.get("chat-back").fire("click");
  await settle();
  await settle();
  els.get("brew").fire("click");
  els.get("rinse-start").onclick();
  els.get("check-brew").fire("click");
  els.get("check-back").fire("click");
  await settle();
  await settle();
  els.get("open-chat").fire("click");
  clock += 1000;
  confirm.onclick();
  assert.deepEqual(shown(els), ["check"]);
  assert.equal(els.get("check-brew").disabled, true);
  els.get("check-brew").fire("click");
  await settle();
  assert.equal(posts("/brews").length + posts("/confirm").length, 0);

  rinsed(answer(202, FINISHED));
  await settle();
  await settle();
  assert.equal(els.get("check-brew").disabled, false);
  els.get("check-brew").fire("click");
  await settle();
  assert.equal(posts("/confirm").length, 1);
});

test("the second tap of a double tap on a recipe never presses Confirm (#251)", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  const posts = () => calls.filter((call) => call.method === "POST").length;
  els.get("brew").fire("click");
  els.get("check-brew").fire("click", 600);
  assert.equal(posts(), 0);
  assert.deepEqual(shown(els), ["check"]);
  els.get("check-brew").fire("click", 100);
  await settle();
  assert.equal(posts(), 1);
});

test("after a lost answer, Confirm unlocks only once a read shows the same turn (#251)", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const waiting = { ...FINISHED, status: "waiting", position: 1, brew: null };
  const asking = { ...waiting, status: "running", position: 0, ready_check_answer_by: "2026-12-27T08:05:00Z" };
  let reads = 0;
  let oldRead;
  let answers = 0;
  const { fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, waiting),
    "GET /api/v1/queue/4": () => {
      reads += 1;
      return reads === 2 ? new Promise((resolve) => (oldRead = resolve)) : answer(200, asking);
    },
    "POST /api/v1/queue/4/ready": () => {
      answers += 1;
      if (answers === 1) throw new TypeError("Load failed");
      return answer(200, FINISHED);
    },
    ...MACHINE,
  });
  const els = await load(fetch);
  const confirm = els.get("check-brew");
  const poll = async () => {
    t.mock.timers.tick(1000);
    await settle();
    await settle();
  };
  els.get("brew").fire("click");
  confirm.fire("click");
  await settle();
  await settle();
  await poll();
  assert.deepEqual(shown(els), ["check"]);
  // A double tap that reaches the turn's Confirm as it opens is no answer.
  confirm.fire("click", 600);
  assert.equal(answers, 0);

  await poll(); // a read from before the answer, still on its way
  confirm.fire("click", 100); // the polls haven't kept Confirm blocked
  await settle();
  await settle();
  assert.equal(answers, 1);
  oldRead(answer(200, asking));
  await settle();
  await settle();
  assert.equal(confirm.disabled, true, "an old read says nothing about the answer");
  confirm.fire("click");
  assert.equal(answers, 1);

  await poll();
  assert.equal(confirm.disabled, false);
  assert.equal(els.get("check-note").hidden, true);
  confirm.fire("click");
  await settle();
  await settle();
  assert.equal(answers, 2);
  assert.equal(els.get("result-title").textContent, "Finished");
});

test("the hub's not-ready answer is shown, with a way back", async () => {
  const { fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () =>
      answer(409, { error: { code: "not_ready", message: "The cup isn't in place." } }),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.equal(els.get("result-title").textContent, "Not ready to brew");
  assert.equal(els.get("result-message").textContent, "The cup isn't in place.");
  assert.equal(els.get("done").hidden, false);
  assert.equal(els.get("brew-retry").hidden, true);
});

test("a retry after the hub couldn't be reached sends the same key", async () => {
  let reachable = false;
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => {
      if (!reachable) throw new TypeError("Load failed");
      return answer(202, FINISHED);
    },
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.equal(els.get("result-title").textContent, "Can't reach Finjan");
  assert.equal(els.get("brew-retry").hidden, false);
  reachable = true;
  els.get("brew-retry").fire("click");
  await settle();
  await settle();
  assert.equal(els.get("result-title").textContent, "Finished");
  const [first, again] = calls.filter((call) => call.method === "POST");
  assert.equal(again.headers["Idempotency-Key"], first.headers["Idempotency-Key"]);
});

test("a second tap of Brew is a second brew, with a new key", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  for (let i = 0; i < 2; i += 1) {
    els.get("brew").fire("click");
    els.get("check-brew").fire("click");
    await settle();
    await settle();
    els.get("done").fire("click");
    await settle();
    await settle();
  }
  const [first, second] = calls.filter((call) => call.method === "POST");
  assert.notEqual(first.headers["Idempotency-Key"], second.headers["Idempotency-Key"]);
});

test("a queued brew waits, then asks for one Confirm at its turn", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const waiting = { ...FINISHED, status: "waiting", position: 1, brew: null };
  const asking = {
    ...FINISHED,
    status: "running",
    position: 0,
    brew: null,
    ready_check_answer_by: "2026-12-27T08:05:00Z",
  };
  let reads = 0;
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, waiting),
    "GET /api/v1/queue/4": () => {
      reads += 1;
      return answer(200, asking);
    },
    "POST /api/v1/queue/4/ready": () => answer(200, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Waiting its turn");
  assert.match(els.get("result-message").textContent, /next/);

  t.mock.timers.tick(1000);
  await settle();
  await settle();
  assert.equal(reads, 1);
  assert.deepEqual(shown(els), ["check"]);
  assert.equal(els.get("check-title").hidden, false);
  assert.equal(els.get("check-title").textContent, "Your turn");
  assert.equal(els.get("check-first").hidden, false);
  assert.equal(els.get("check-first").textContent, "The cup before yours is done. Take it out first.");
  assert.ok(!calls.some((call) => call.url.endsWith("/ready")), "the first Confirm doesn't count");
  assert.equal(els.get("check-back").hidden, true);

  els.get("check-brew").fire("click");
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Finished");
  const [answered, ...more] = calls.filter((call) => call.url === "/api/v1/queue/4/ready");
  assert.equal(more.length, 0);
  assert.deepEqual(JSON.parse(answered.body), { said_by: "person", in_place: ITEMS });
  assert.equal(answered.headers["Finjan-Surface"], "iphone");
  // Only one brew was asked for: the turn's answer goes to the same request.
  assert.equal(calls.filter((call) => call.url === "/api/v1/phone/usual/brews").length, 1);
});

test("the usual and its Confirm screen read in Arabic on an Arabic profile", async () => {
  const arabic = { ...WITH_USUAL, profile: { ...WITH_USUAL.profile, language: "ar" } };
  const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, arabic), ...MACHINE });
  const els = await load(fetch);
  // The recipe keeps its own name; the words around it are Arabic.
  assert.equal(els.get("usual-name").textContent, "House omni");
  assert.match(els.get("usual-note").textContent, /[\u0600-\u06ff]/);
  els.get("brew").fire("click");
  const words = (key) => lastPage.marked.find((el) => el.dataset.i18n === key).textContent;
  assert.equal(words("ready.legend"), "أكّد أن هذه في مكانها");
  assert.equal(els.get("check-brew").textContent, "تأكيد");
  assert.equal(els.get("check-first").textContent, "انتهى الكوب الذي قبلك. أخرجه أولًا.");
  assert.equal(lastPage.documentElement.dir, "rtl");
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

test("Send to the Pi sends the recipe and version on screen, and nothing brews", async () => {
  const sent = { id: 1, name: "Brother's tea", expires_at: "2026-12-31T08:00:00Z" };
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, BROTHERS_PHONE),
    "PUT /api/v1/phone/sent-recipe": () => answer(200, { sent }),
    ...RECIPE_ROUTES,
    ...MACHINE,
  });
  const els = await load(fetch);
  const button = els.get("recipes").children[0].children.find((b) => b.textContent === "Send to the Pi");
  button.fire("click");
  await settle();
  assert.equal(els.get("sent-name").textContent, "Brother's tea");
  const [change, ...others] = calls.filter((call) => call.method !== "GET");
  assert.equal(change.url, "/api/v1/phone/sent-recipe");
  assert.equal(JSON.parse(change.body).recipe_id, listed("name").recipes.find((r) => r.brewable).id);
  assert.deepEqual(others, []);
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
  sequence: 9,
  phase: "brewing",
  brew_id: 7,
  profile: "hakim",
  recipe_id: "r-1",
  recipe_name: "House omni",
  pour: 1,
  pours: 2,
  target_temperature: 93,
  grams: 80,
  water_ml: 96,
  water_of_ml: 150,
  pours_ml: [90, 60],
  grinding: false,
  seconds_left: 125,
  seconds_left_estimated: false,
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

const values = (els) => els.get("live-readings").children.map((child) => child.textContent);

test("a running brew shows live, and Stop stops it for this phone's own person", async () => {
  await withStream(async () => {
    const { calls, fetch } = hub({
      "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE),
      ...MACHINE,
      "POST /api/v1/phone/brews/7/stop": () =>
        answer(202, { id: 7, status: "started", stop_reason: "person" }),
    });
    const els = await load(fetch);
    assert.equal(FakeEventSource.last.url, "/api/v1/live-brew/stream");
    FakeEventSource.last.send(LIVE);
    assert.equal(els.get("live").hidden, false);
    assert.equal(els.get("live-pour").textContent, "Pour 1 of 2");
    assert.deepEqual(values(els), ["Time left", "2:05", "Target temperature", "93 °C"]);
    assert.equal(els.get("stop").hidden, false);
    els.get("stop").fire("click");
    await settle();
    await settle();
    const [stop] = calls.filter((call) => call.method === "POST");
    assert.equal(stop.url, "/api/v1/phone/brews/7/stop");
    assert.equal(stop.headers["Finjan-Surface"], "iphone");
    // The phone names no profile: the hub takes it from the phone's cookie.
    assert.equal(stop.body, undefined);
    assert.equal(els.get("live-note").textContent, "Stop sent. The machine is ending the brew.");
  });
});

test("someone else's brew shows on the phone, with no Stop", async () => {
  await withStream(async () => {
    const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE), ...MACHINE });
    const els = await load(fetch);
    FakeEventSource.last.send({ ...LIVE, profile: "brother" });
    assert.equal(els.get("live").hidden, false);
    assert.equal(els.get("stop").hidden, true);
    assert.equal(els.get("live-hint").textContent, "Only the person whose brew this is can stop it here. Anyone can stop it on the Pi's screen.");
  });
});

test("when the machine stops reporting, the phone says so and shows no numbers", async () => {
  await withStream(async () => {
    const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE), ...MACHINE });
    const els = await load(fetch);
    FakeEventSource.last.send(LIVE);
    FakeEventSource.last.send({ ...LIVE, sequence: 10, stale: true, pour: null, grams: null });
    assert.equal(els.get("live-stale").hidden, false);
    assert.match(els.get("live-stale").textContent, /The machine stopped reporting/);
    assert.deepEqual(values(els), []);
  });
});

test("a phone that isn't signed in sees no one's brew", async () => {
  await withStream(async () => {
    const { fetch } = hub({ "GET /api/v1/phone": () => answer(401, NOT_SIGNED_IN) });
    const els = await load(fetch);
    FakeEventSource.last.send(LIVE);
    assert.equal(els.get("signin").hidden, false);
    assert.equal(els.get("live").hidden, true);
  });
});

test("in Arabic the phone's live panel reads in Arabic", async () => {
  await withStream(async () => {
    const arabic = { ...HAKIMS_PHONE, profile: { ...HAKIMS_PHONE.profile, language: "ar" } };
    const { fetch } = hub({ "GET /api/v1/phone": () => answer(200, arabic), ...MACHINE });
    const els = await load(fetch);
    FakeEventSource.last.send(LIVE);
    assert.equal(lastPage.documentElement.dir, "rtl");
    assert.equal(els.get("live-pour").textContent, "الصبّة 1 من 2");
    assert.equal(els.get("stop").textContent, "أوقف التحضير");
  });
});

// --- Who is brewing and each place in the queue (#33) -----------------------

const person = (profile, name, guest = false) => ({ profile, name, guest });
const BUSY_QUEUE = {
  busy: true,
  running: { request_id: 7, status: "running", position: 0, who: person("brother", "Omar") },
  waiting: [
    { request_id: 8, status: "waiting", position: 1, who: person("guest", "Guest", true) },
    { request_id: 9, status: "waiting", position: 2, who: person("hakim", "Hakim") },
  ],
};

test("home names whose brew is running and each waiting request's place", async () => {
  const { fetch } = hub({
    "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE),
    "GET /api/v1/machine": () => answer(200, { connected: true, busy: true }),
    "GET /api/v1/queue": () => answer(200, BUSY_QUEUE),
  });
  const els = await load(fetch);
  assert.equal(
    els.get("machine").textContent,
    "The machine is brewing for Omar. Waiting: 1. Guest, 2. Hakim.",
  );
  els.get("language").fire("click");
  await settle();
  assert.equal(
    els.get("machine").textContent,
    "الآلة تحضّر الآن لـ Omar. في الانتظار: الدور 1: ضيف، الدور 2: Hakim.",
  );
});

test("home reads the queue again while the app is on screen, and not in a pocket", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let busy = false;
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, HAKIMS_PHONE),
    "GET /api/v1/machine": () => answer(200, { connected: true, busy }),
    "GET /api/v1/queue": () => answer(200, busy ? BUSY_QUEUE : FREE_QUEUE),
  });
  const page = { visibilityState: "visible" };
  const els = await load(fetch, page);
  assert.equal(els.get("machine").textContent, "The machine is ready.");
  busy = true;
  t.mock.timers.tick(3000);
  await settle();
  await settle();
  assert.match(els.get("machine").textContent, /brewing for Omar/);
  const reads = () => calls.filter((call) => call.url === "/api/v1/queue").length;
  assert.equal(reads(), 2);
  lastPage.visibilityState = "hidden";
  t.mock.timers.tick(3000);
  await settle();
  await settle();
  t.mock.timers.tick(3000);
  await settle();
  assert.equal(reads(), 3, "one more read was already due, then none while hidden");
});

test("only the owner sees Setup, and the selected profile receives the owner's saves", async () => {
  const owner = { ...HAKIMS_PHONE, profile: { ...HAKIMS_PHONE.profile, admin: true } };
  const member = { ...HAKIMS_PHONE, profile: { id: "brother", name: "Brother", admin: false } };
  const brother = { id: "brother", name: "Brother", connected: false };
  const { fetch, calls } = hub({
    "GET /api/v1/phone": () => answer(200, owner),
    "GET /api/v1/phone/setup": () => answer(200, { profiles: [owner.profile, brother] }),
    "GET /api/v1/phone/ai": () => answer(200, { connections: [] }),
    "PUT /api/v1/phone/setup/brother/name": () =>
      answer(200, { ...brother, name: "Omar" }),
    "PUT /api/v1/phone/setup/brother/xbloom": () =>
      answer(200, { ...brother, name: "Omar", connected: true, sync_error: "xBloom is unavailable." }),
    ...MACHINE,
  });
  const els = await load(fetch);
  assert.equal(els.get("open-setup").hidden, false);
  els.get("open-setup").fire("click");
  await settle();
  assert.equal(els.get("setup").hidden, false);
  assert.equal(els.get("setup-profile").children.length, 2);
  els.get("setup-profile").value = "brother";
  els.get("setup-profile").fire("change");
  assert.equal(els.get("setup-name").value, "Brother");
  els.get("setup-name").value = "Omar";
  els.get("setup-name-form").fire("submit");
  await settle();
  assert.equal(els.get("setup-profile").children[1].textContent, "Omar");
  els.get("setup-email").value = "brother@example.invalid";
  els.get("setup-password").value = "fake-test-password";
  els.get("setup-account-form").fire("submit");
  assert.equal(els.get("setup-password").value, "");
  await settle();
  assert.match(els.get("setup-sync-status").textContent, /Login saved.*No successful sync/);
  assert.match(els.get("setup-sync-error").textContent, /xBloom is unavailable/);
  assert.deepEqual(calls.filter(({ method }) => method === "PUT").map(({ body }) => JSON.parse(body)), [
    { name: "Omar" },
    { email: "brother@example.invalid", password: "fake-test-password" },
  ]);
  const memberHub = hub({ "GET /api/v1/phone": () => answer(200, member), ...MACHINE });
  const memberEls = await load(memberHub.fetch);
  assert.equal(memberEls.get("open-setup").hidden, true);
});
