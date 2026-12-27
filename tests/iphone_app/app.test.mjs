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
