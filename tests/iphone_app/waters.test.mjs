// Tests for the waters on the iPhone (#54), on a fake page with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showWaters } from "../../src/finjan/api/iphone_app/waters.js";

function panel(answer) {
  const elements = {};
  const element = () => ({
    textContent: "",
    value: "",
    hidden: false,
    children: [],
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
    addEventListener(_kind, listener) {
      this.onclick = listener;
    },
  });
  globalThis.document = { createElement: element };
  const $ = (id) => (elements[id] ??= element());
  const calls = [];
  const call = async (path, { method = "GET", body } = {}) => {
    calls.push({ path, method, body });
    return answer(method, path);
  };
  const waters = showWaters({ call, $, profileId: "brother", lang: () => "en" });
  const tap = (row, text) =>
    $("waters").children[row].children.find((node) => node.textContent === text).onclick();
  return { $, calls, waters, tap };
}

const LIST = { waters: [{ id: 1, name: "Filter jug" }, { id: 2, name: "Bottled" }], in_use_water_id: 1 };
const taken = (data) => ({ ok: true, data });

test("the panel names the water in use, and one tap uses another or none", async () => {
  const { $, calls, waters, tap } = panel((method) =>
    taken(method === "PUT" ? { ...LIST, in_use_water_id: 2 } : LIST),
  );
  await waters.loaded;
  assert.equal($("water-line").textContent, "In use: Filter jug. Each brew is noted with it.");
  await tap(1, "Use this water");
  assert.deepEqual(calls.at(-1).body, { water_id: 2, profile_id: "brother" });
  assert.equal($("water-line").textContent, "In use: Bottled. Each brew is noted with it.");
  await $("water-stop").onclick();
  assert.deepEqual(calls.at(-1).body, { water_id: null, profile_id: "brother" });
});

test("the one field adds a water, and renames one after Rename", async () => {
  const { $, calls, waters, tap } = panel(() => taken(LIST));
  await waters.loaded;
  $("field-water_name").value = "Spring";
  await $("water-save").onclick();
  assert.deepEqual(calls.at(-1), {
    path: "/waters",
    method: "POST",
    body: { name: "Spring", profile_id: "brother" },
  });
  assert.equal($("field-water_name").value, "");
  tap(1, "Rename");
  assert.equal($("field-water_name").value, "Bottled");
  assert.equal($("water-save").textContent, "Save the name");
  $("field-water_name").value = "Bottled still";
  await $("water-save").onclick();
  assert.deepEqual([calls.at(-1).method, calls.at(-1).path], ["PUT", "/waters/2"]);
  assert.equal($("water-save").textContent, "Add a water");
});

test("removing the water being renamed goes back to adding", async () => {
  const { $, calls, waters, tap } = panel((method) =>
    taken(method === "DELETE" ? { ...LIST, waters: [LIST.waters[0]] } : LIST),
  );
  await waters.loaded;
  tap(1, "Rename");
  await tap(1, "Remove");
  assert.deepEqual([calls.at(-1).method, calls.at(-1).path], ["DELETE", "/waters/2?profile_id=brother"]);
  assert.equal($("water-save").textContent, "Add a water");
});

test("a refused name keeps what was typed, and an unread list says so", async () => {
  const refused = { ok: false, data: { error: { code: "water_invalid" } } };
  const { $, waters } = panel((method) => (method === "POST" ? refused : taken(LIST)));
  await waters.loaded;
  $("field-water_name").value = "Bottled";
  await $("water-save").onclick();
  assert.match($("error-water_name").textContent, /isn't on the list yet/);
  assert.equal($("field-water_name").value, "Bottled");
  const away = panel(() => {
    throw new Error("no hub");
  });
  await away.waters.loaded;
  assert.equal(away.$("water-message").textContent, "Finjan couldn't read the waters just now.");
});
