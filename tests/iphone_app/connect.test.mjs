// Tests for Connect Claude on the iPhone (#247), with a fake page and hub. All values are fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showConnect } from "../../src/finjan/api/iphone_app/connect.js";

function element() {
  return {
    children: [],
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    addEventListener(_kind, run) { this.tap = run; },
  };
}

const COMPUTER = { id: 7, ai: "claude", signed_in_at: "2027-01-01T08:00:00Z", last_seen_at: "2027-01-01T09:00:00Z" };

function screen(answers) {
  globalThis.document = { createElement: element };
  const elements = {};
  const $ = (id) => (elements[id] ??= element());
  const calls = [];
  const call = async (path, { method = "GET" } = {}) => {
    calls.push(`${method} ${path}`);
    const answer = answers[`${method} ${path}`];
    if (!answer) throw new Error("no hub");
    return answer();
  };
  return { $, calls, page: showConnect({ call, $, lang: () => "en", origin: "http://finjan:8000" }) };
}

test("it gives one line with the code, lists the computers and removes one", async () => {
  let computers = [];
  const { $, page } = screen({
    "GET /phone/computers": () => ({ ok: true, data: { phones: computers } }),
    "POST /phone/computers/code": () => ({ ok: true, data: { code: "048291", expires_at: "2027-01-01T08:10:00Z" } }),
    "DELETE /phone/computers/7": () => ((computers = []), { ok: true, data: COMPUTER }),
  });
  await page.open();
  assert.equal($("connect-none").hidden, false);
  assert.equal($("connect-made").hidden, true);
  await $("connect-make").tap();
  assert.equal($("connect-line").textContent, "curl -s http://finjan:8000/connect | bash -s 048291");
  computers = [COMPUTER];
  await $("connect-check").tap();
  const [row] = $("connect-computers").children;
  assert.match(row.children[0].textContent, /^Claude, connected 1 Jan 2027/);
  await row.children[1].tap();
  assert.equal($("connect-computers").children.length, 0);
  assert.equal($("connect-none").hidden, false);
  // A code isn't kept for the next visit.
  await page.open();
  assert.equal($("connect-line").textContent, "");
});

test("it says so when the hub is away or refuses", async () => {
  const { $, page } = screen({
    "POST /phone/computers/code": () => ({ ok: false, data: { error: { code: "new_code", message: "The hub said no." } } }),
  });
  await page.open();
  assert.equal($("connect-message").hidden, false);
  assert.equal($("connect-none").hidden, true);
  await $("connect-make").tap();
  assert.equal($("connect-made").hidden, true);
  assert.match($("connect-message").textContent, /The hub said no/);
});
