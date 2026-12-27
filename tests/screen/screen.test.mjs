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
  tap() {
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
  return {
    elements,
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

function hub(onBrew) {
  const calls = [];
  const fetch = async (url, options = {}) => {
    calls.push({ url, ...options });
    if (url === "/api/v1/recipes") return jsonAnswer(200, RECIPES);
    if (url === "/api/v1/machine") return jsonAnswer(200, { busy: false, firmware_warning: null });
    if (url === "/api/v1/queue") return jsonAnswer(200, { busy: false, running: null, waiting: [] });
    if (url === "/api/v1/brews?limit=1") return jsonAnswer(200, { brews: [] });
    if (url === "/api/v1/brews" && options.method === "POST") return onBrew(options);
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

  $("brew").tap();
  // The screen answers the tap before the hub does (NFR-19).
  assert.equal($("progress").hidden, false);
  assert.equal($("result-title").textContent, "Starting");
  assert.equal($("done").hidden, true);

  const posts = fake.calls.filter((call) => call.method === "POST");
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(posts[0].body), { recipe_id: "r-1" });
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
