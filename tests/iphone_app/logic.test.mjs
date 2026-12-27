// Tests for what the iPhone web app shows for each answer from the hub (#30).

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CODE_DIGITS,
  cleanCode,
  codeIsComplete,
  machineLine,
  phoneNote,
  problemView,
  unreachableView,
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
