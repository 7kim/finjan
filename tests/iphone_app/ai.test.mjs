// The owner's AI key panel (#67), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showAi } from "../../src/finjan/api/iphone_app/ai.js";

globalThis.document = { createElement: () => ({}) };

const KEYS = (gemini, claude = false) => ({
  connections: [
    { ai: "gemini", connected: gemini, in_use: gemini },
    { ai: "claude", connected: claude, in_use: claude && !gemini },
  ],
});

function page(answers) {
  const els = {};
  const $ = (id) => (els[id] ??= { value: "", replaceChildren() {} });
  const calls = [];
  const call = async (path, { method, body }) => {
    calls.push({ path, method, body });
    const answer = answers.shift();
    if (answer instanceof Error) throw answer;
    return answer;
  };
  let lang = "en";
  const lost = [];
  const panel = showAi({ call, $, lang: () => lang, problem: (status) => lost.push(status) });
  return { $, calls, lost, panel, speak: (to) => (lang = to) };
}

const settle = () => new Promise((done) => setImmediate(done));
const good = (data) => ({ ok: true, status: 200, data });
const bad = (status, code) => ({ ok: false, status, data: { error: { code } } });
const type = async ($, key) => {
  $("ai-key").value = key;
  $("ai-form").onsubmit({ preventDefault() {} });
};

test("Gemini comes first, and says what the free tier lets Google do", async () => {
  const { $, panel, speak } = page([good(KEYS(false))]);
  await settle();
  assert.equal($("ai-provider").value, "gemini");
  assert.equal($("ai-status").textContent, "No key saved");
  assert.match($("ai-about").textContent, /Google can use what is sent.*billing on avoids that/);
  assert.equal($("ai-remove").hidden, true);
  $("ai-provider").value = "claude";
  $("ai-provider").onchange();
  assert.match($("ai-about").textContent, /subscription can't be used/);
  speak("ar");
  panel.redraw();
  assert.match($("ai-about").textContent, /اشتراك Claude/);
});

test("a key is tested, saved, never kept on the page, and removed", async () => {
  const { $, calls } = page([good(KEYS(false)), good(KEYS(true)), good(KEYS(false))]);
  await settle();
  type($, " fake-key ");
  assert.equal($("ai-key").value, "");
  assert.equal($("ai-message").textContent, "Testing the key…");
  assert.equal($("ai-save").disabled, true);
  await settle();
  assert.equal($("ai-message").textContent, "The key works and is saved.");
  assert.equal($("ai-status").textContent, "Key saved and in use");
  assert.equal($("ai-save").disabled, false);
  $("ai-remove").onclick();
  await settle();
  assert.equal($("ai-message").textContent, "The key is removed.");
  assert.deepEqual(calls.slice(1), [
    { path: "/phone/ai/gemini", method: "PUT", body: { key: "fake-key" } },
    { path: "/phone/ai/gemini", method: "DELETE", body: undefined },
  ]);
});

test("each failure says what went wrong, and a lost sign-in leaves the page", async () => {
  const { $, lost } = page([
    good(KEYS(true)),
    bad(422, "ai_key_refused"),
    bad(502, "ai_limit_reached"),
    bad(502, "ai_unavailable"),
    new Error("offline"),
    bad(401, "phone_not_signed_in"),
  ]);
  await settle();
  for (const message of [/didn't accept/, /limit or credit/, /didn't answer/, /did not reply/]) {
    type($, "fake-key");
    await settle();
    assert.match($("ai-message").textContent, message);
    assert.equal($("ai-status").textContent, "Key saved and in use");
  }
  type($, "fake-key");
  await settle();
  assert.deepEqual(lost, [401]);
});
