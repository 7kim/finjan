// Tests for what the iPhone web app shows for each answer from the hub (#30).

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CODE_DIGITS,
  READY_ITEMS,
  allInPlace,
  brewAnywayAnswer,
  brewErrorView,
  brewUnreachableView,
  brewView,
  cleanCode,
  codeIsComplete,
  isOver,
  machineLine,
  newIdempotencyKey,
  phoneNote,
  problemView,
  readyAnswer,
  requestView,
  unreachableView,
  usualView,
} from "../../src/finjan/api/iphone_app/logic.js";

test("a code is six digits, typed with spaces or not", () => {
  assert.equal(CODE_DIGITS, 6);
  assert.equal(cleanCode(" 123 456 "), "123456");
  assert.equal(cleanCode(undefined), "");
  assert.ok(codeIsComplete("123456"));
  assert.ok(!codeIsComplete("12345"));
  assert.ok(!codeIsComplete("1234567"));
  assert.ok(!codeIsComplete("12a456"));
});

test("a phone without Tailscale is told to turn it on", () => {
  const view = problemView(403, {
    error: { code: "not_over_tailscale", message: "Turn on Tailscale on this phone." },
  });
  assert.equal(view.title, "Turn on Tailscale");
  assert.equal(view.message, "Turn on Tailscale on this phone.");
});

test("any other error shows the hub's own message", () => {
  const view = problemView(500, { error: { code: "internal_error", message: "Hub trouble." } });
  assert.deepEqual(view, { title: "Something went wrong", message: "Hub trouble." });
  assert.match(problemView(502, null).message, /502/);
});

test("an unreachable hub points at Tailscale and the Pi", () => {
  assert.match(unreachableView().message, /Tailscale/);
});

test("the machine line says ready, busy or not connected", () => {
  assert.equal(machineLine({ connected: true, busy: false }), "The machine is ready.");
  assert.equal(machineLine({ connected: true, busy: true }), "The machine is busy brewing.");
  assert.match(machineLine({ connected: false, busy: false }), /isn't connected/);
  assert.match(machineLine(null), /couldn't read/);
});

test("the phone note names whose phone it is", () => {
  const note = phoneNote({
    phone: { id: 1, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z" },
    profile: { id: "hakim", name: "Hakim" },
  });
  assert.equal(note, "This is Hakim's phone, signed in on 27 Dec 2026.");
});

// --- Brew my usual (#34) ------------------------------------------------------

test("the ready check asks for the same four things as the hub", () => {
  assert.deepEqual(READY_ITEMS, ["beans", "filter", "water", "cup"]);
  assert.ok(allInPlace(["cup", "water", "filter", "beans"]));
  assert.ok(!allInPlace(["beans", "filter", "water"]));
});

test("every answer is a person's, and an override is for this one brew", () => {
  assert.deepEqual(readyAnswer(["cup", "beans"]), { said_by: "person", in_place: ["beans", "cup"] });
  assert.deepEqual(readyAnswer([], true), { said_by: "person", in_place: [], override: true });
});

test("a key is made without randomUUID, which Safari keeps from plain HTTP", () => {
  const fill = (bytes) => bytes.fill(171);
  const key = newIdempotencyKey({ getRandomValues: fill });
  assert.equal(key, `iphone-${"ab".repeat(16)}`);
  assert.match(key, /^[!-~]{1,128}$/);
  assert.equal(newIdempotencyKey({ randomUUID: () => "a-uuid" }), "a-uuid");
  assert.notEqual(newIdempotencyKey(), newIdempotencyKey());
});

test("the usual shows its name, or what is missing", () => {
  const usual = { id: "r-1", name: "House omni", brewable: true, not_brewable_reason: null };
  assert.deepEqual(usualView({ usual }), {
    name: "House omni",
    note: "Tap Brew, then tick the ready check.",
    canBrew: true,
  });
  assert.deepEqual(usualView({ usual: null }), {
    name: "No usual yet",
    note: "Pick one of your recipes as your usual on the Pi, then brew it from here.",
    canBrew: false,
  });
  const broken = usualView({ usual: { ...usual, brewable: false, not_brewable_reason: "grind" } });
  assert.equal(broken.canBrew, false);
  assert.equal(broken.note, "This recipe can't brew. grind");
});

test("a brew request shows where it stands", () => {
  const request = { request_id: 4, status: "waiting", position: 2, brew: null };
  assert.equal(requestView(request).title, "Waiting its turn");
  assert.match(requestView(request).message, /number 2/);
  const asking = { ...request, status: "running", ready_check_answer_by: "2026-12-27T08:05:00Z" };
  assert.ok(requestView(asking).asking);
  assert.ok(!isOver(asking));
  const done = { ...request, status: "done", brew: { status: "finished", grams: 240, seconds: 61 } };
  assert.ok(isOver(done));
  assert.deepEqual(
    [requestView(done).title, requestView(done).lines, requestView(done).over],
    ["Finished", ["In the cup: 240 ml", "Time: 1:01"], true],
  );
  const low = brewView({ status: "failed", failure: "low_water", message: "Fill it." });
  assert.deepEqual([low.title, low.message], ["Water needed", "Fill it."]);
});

test("the low-water warning offers Brew anyway, with the usual's water (#39)", () => {
  const body = { error: { code: "low_water_warning", message: "Tank low, needs 520 ml.", details: [] } };
  const shown = brewErrorView(409, body, "en", { id: "r-1", water_ml: 520 });
  assert.deepEqual([shown.kind, shown.title, shown.message, shown.brewAnyway], [
    "warning",
    "Not enough water?",
    "Tank low, needs 520 ml.",
    true,
  ]);
  assert.match(brewErrorView(409, body, "ar", { water_ml: 520 }).message, /520 مل/);
  // With no recipe to read, Arabic still warns, without the number.
  assert.ok(brewErrorView(409, body, "ar").message.length > 0);
  const warned = brewView({ status: "failed", failure: "low_water_warning", message: "Tank low." });
  assert.deepEqual([warned.kind, warned.brewAnyway], ["warning", true]);
  const ready = readyAnswer(READY_ITEMS, true);
  assert.deepEqual(brewAnywayAnswer(ready), { ...ready, brew_on_low_water: true });
});

test("an error shows the hub's own message under a short title", () => {
  const shown = brewErrorView(409, { error: { code: "no_usual", message: "Pick one.", details: [] } });
  assert.deepEqual([shown.title, shown.message], ["No usual yet", "Pick one."]);
  assert.equal(brewErrorView(500, null).title, "Something went wrong");
  assert.ok(brewUnreachableView().retry);
});

// --- Who is brewing and each place in the queue (#33) -----------------------

test("the machine line names who is brewing and who waits, the guest as Guest", () => {
  const queue = {
    busy: true,
    running: { position: 0, who: { profile: "guest", name: "Guest", guest: true } },
    waiting: [{ position: 1, who: { profile: "hakim", name: "Hakim", guest: false } }],
  };
  const machine = { connected: true, busy: true };
  assert.equal(machineLine(machine, "en", queue), "The machine is brewing for Guest. Waiting: 1. Hakim.");
  assert.equal(machineLine(machine, "ar", queue), "الآلة تحضّر الآن لـ ضيف. في الانتظار: الدور 1: Hakim.");
  // Busy with a brew started at the machine: no name to give.
  assert.equal(machineLine(machine, "en", { busy: false, running: null, waiting: [] }),
    "The machine is busy brewing.");
  assert.equal(machineLine(machine, "en"), "The machine is busy brewing.");
  // The queue's busy state counts while the machine hasn't caught up yet.
  assert.match(machineLine({ connected: true, busy: false }, "en", queue), /brewing for Guest/);
});

test("a waiting request says whose brew is running now", () => {
  const request = {
    status: "waiting",
    position: 2,
    brewing_now: { profile: "brother", name: "Omar", guest: false },
  };
  assert.deepEqual(requestView(request).lines, ["The machine is brewing for Omar."]);
  assert.deepEqual(requestView({ ...request, brewing_now: null }).lines, []);
  const guest = { ...request, brewing_now: { profile: "guest", name: "Guest", guest: true } };
  assert.deepEqual(requestView(guest, "ar").lines, ["الآلة تحضّر الآن لـ ضيف."]);
});
