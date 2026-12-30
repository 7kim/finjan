// A recipe sent to the Pi (#179), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showSent } from "../../src/finjan/api/iphone_app/sent.js";

const RECIPE = { id: "r-1", name: "House omni", changed_at: "2026-12-30T06:00:00.123456Z" };
const waiting = (id) => ({ id, name: "House omni", expires_at: new Date(2026, 11, 31, 7, 5).toISOString() });

async function panel(first = null) {
  const els = {};
  const $ = (id) => (els[id] ??= {});
  const hub = { sent: first, refuse: null, down: false };
  const calls = [];
  let read = 0;
  let lang = "en";
  const call = async (path, { method = "GET", body } = {}) => {
    calls.push({ path, method, body });
    if (hub.down) throw new Error("away");
    if (hub.refuse) return { ok: false, status: 409, data: { error: { code: hub.refuse } } };
    if (method === "PUT") hub.sent = waiting((hub.sent?.id ?? 0) + 1);
    if (method === "DELETE") hub.sent = null;
    return { ok: true, status: 200, data: { sent: hub.sent } };
  };
  const sent = showSent({ call, $, lang: () => lang, onStale: () => (read += 1) });
  await sent.loaded;
  return { $, hub, sent, calls, read: () => read, speak: (to) => (lang = to) };
}

test("nothing waiting shows no panel, and home's reads ask nothing", async () => {
  const { $, sent, calls } = await panel();
  assert.equal($("sent-panel").hidden, true);
  await sent.refresh();
  assert.equal(calls.length, 1);
});

test("sending names the version on screen, then shows until when, and Cancel", async () => {
  const { $, sent, calls, speak } = await panel();
  await sent.send(RECIPE);
  assert.deepEqual(calls.at(-1), {
    path: "/phone/sent-recipe", method: "PUT", body: { recipe_id: "r-1", version: RECIPE.changed_at },
  });
  assert.equal($("sent-panel").hidden, false);
  assert.equal($("sent-name").textContent, "House omni");
  assert.match($("sent-until").textContent, /07:05/);
  assert.equal($("sent-note").hidden, true);
  speak("ar");
  sent.redraw();
  assert.match($("sent-until").textContent, /حتى 07:05/);
  speak("en");
  await $("sent-cancel").onclick();
  assert.equal(calls.at(-1).method, "DELETE");
  assert.match($("sent-note").textContent, /^Cancelled/);
  assert.equal($("sent-cancel").hidden, true);
});

test("once it is brewed or out of time, the phone says it is gone", async () => {
  const { $, hub, sent } = await panel(waiting(4));
  assert.equal($("sent-name").hidden, false);
  hub.sent = null;
  await sent.refresh();
  assert.match($("sent-note").textContent, /isn't waiting on the Pi any more/);
  assert.equal($("sent-name").hidden, true);
});

test("a recipe changed since is read again, and what waited still waits", async () => {
  const { $, hub, sent, read } = await panel(waiting(4));
  hub.refuse = "recipe_changed";
  await sent.send(RECIPE);
  assert.equal(read(), 1);
  assert.match($("sent-note").textContent, /changed since your phone read it/);
  assert.equal($("sent-name").textContent, "House omni");
  hub.refuse = "sent_recipe_gone";
  await $("sent-cancel").onclick();
  assert.equal($("sent-cancel").hidden, true);
});

test("a hub that can't be reached says so, and changes nothing", async () => {
  const { $, hub, sent } = await panel(waiting(4));
  hub.down = true;
  await sent.refresh();
  assert.equal($("sent-name").hidden, false);
  await sent.send(RECIPE);
  assert.match($("sent-note").textContent, /didn't reach the Pi/);
});
