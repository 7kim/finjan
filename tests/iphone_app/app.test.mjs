// Tests for the iPhone web app's page script (#30), on a small fake page.
//
// It loads app.js against the ids in index.html, with a fake fetch that answers
// like the hub, and checks: a signed-in phone opens on its own profile with no
// picker; a new phone is asked for the code and signs in with it; a wrong code
// is shown; signing out takes two taps; a phone without Tailscale is told so;
// and an unreachable hub offers "Try again". Brew my usual (#34): the home shows
// the usual with a Brew button; the ready check comes first; the brew names no
// profile or recipe; an override is a person's; a queued brew asks again at its
// turn; and a retry after the hub couldn't be reached sends the same key. Every
// value is fake.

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
    this.checked = false;
    this.className = "";
    this.listeners = {};
  }
  addEventListener(kind, listener) {
    (this.listeners[kind] ??= []).push(listener);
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
  return { elements, getElementById: (id) => elements.get(id) ?? null };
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

async function load(fetch) {
  const page = fakePage();
  globalThis.document = page;
  globalThis.fetch = fetch;
  await import(`${new URL("app.js", APP)}?run=${Math.random()}`);
  await settle();
  await settle();
  return page.elements;
}

const VIEWS = ["loading", "signin", "home", "check", "progress", "problem"];
const shown = (els) => VIEWS.filter((id) => !els.get(id).hidden);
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

function tick(els, ...items) {
  for (const item of items) {
    els.get(`ready-${item}`).checked = true;
    els.get(`ready-${item}`).fire("change");
  }
}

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

test("the ready check comes first, and Brew works once all four are ticked", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  assert.deepEqual(shown(els), ["check"]);
  assert.equal(els.get("check-recipe").textContent, "House omni");
  assert.equal(els.get("check-brew").disabled, true);
  tick(els, "beans", "filter", "water");
  assert.equal(els.get("check-brew").disabled, true);
  assert.equal(calls.filter((call) => call.method === "POST").length, 0);
  tick(els, "cup");
  assert.equal(els.get("check-brew").disabled, false);

  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Finished");
  assert.equal(els.get("result-detail").textContent, "241.5 g, 3:05");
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

test("skipping the check this once sends a person's override", async () => {
  const { calls, fetch } = hub({
    "GET /api/v1/phone": () => answer(200, WITH_USUAL),
    "POST /api/v1/phone/usual/brews": () => answer(202, FINISHED),
    ...MACHINE,
  });
  const els = await load(fetch);
  els.get("brew").fire("click");
  els.get("check-skip").fire("click");
  await settle();
  await settle();
  const post = calls.find((call) => call.method === "POST");
  assert.deepEqual(JSON.parse(post.body), {
    ready: { said_by: "person", in_place: [], override: true },
  });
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
  tick(els, ...ITEMS);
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
  tick(els, ...ITEMS);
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
    els.get("check-skip").fire("click");
    await settle();
    await settle();
    els.get("done").fire("click");
    await settle();
    await settle();
  }
  const [first, second] = calls.filter((call) => call.method === "POST");
  assert.notEqual(first.headers["Idempotency-Key"], second.headers["Idempotency-Key"]);
});

test("a queued brew waits, then asks the ready check again at its turn", async (t) => {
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
  tick(els, ...ITEMS);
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
  assert.equal(els.get("check-title").textContent, "Your turn: ready check");
  // The ticks from the first ask don't count: the cup and filter may have changed.
  assert.ok(ITEMS.every((item) => !els.get(`ready-${item}`).checked));
  assert.equal(els.get("check-brew").disabled, true);
  assert.equal(els.get("check-back").hidden, true);

  tick(els, ...ITEMS);
  els.get("check-brew").fire("click");
  await settle();
  await settle();
  assert.deepEqual(shown(els), ["progress"]);
  assert.equal(els.get("result-title").textContent, "Finished");
  const answered = calls.find((call) => call.url === "/api/v1/queue/4/ready");
  assert.deepEqual(JSON.parse(answered.body), { said_by: "person", in_place: ITEMS });
  assert.equal(answered.headers["Finjan-Surface"], "iphone");
  // Only one brew was asked for: the turn's answer goes to the same request.
  assert.equal(calls.filter((call) => call.url === "/api/v1/phone/usual/brews").length, 1);
});
