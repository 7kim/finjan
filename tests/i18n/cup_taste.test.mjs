// Tests for scoring how a cup tasted (#178), shared by the Pi and the iPhone.

import assert from "node:assert/strict";
import { test } from "node:test";

import { cupsList, offerTaste, tasteLine } from "../../src/finjan/api/i18n/cup_taste.js";

class El {
  children = [];
  attributes = {};
  hidden = false;
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  addEventListener(_kind, listener) {
    this.onclick = listener;
  }
  all() {
    return [this, ...this.children.flatMap((child) => child.all())];
  }
  /** The button that is read out as ``label``. */
  button(label) {
    return this.all().find((el) => el.attributes["aria-label"] === label && el.onclick);
  }
}

function page() {
  const elements = {};
  globalThis.document = { createElement: () => new El() };
  return (id) => (elements[id] ??= new El());
}
const settle = () => new Promise((resolve) => setImmediate(resolve));
const NONE = { sweetness: null, acidity: null, bitterness: null, body: null };

function offer(call) {
  const $ = page();
  const taste = offerTaste({ call, $, brew: { id: 9 }, lang: () => "en", path: "/brews/9/taste" });
  return { $, taste, rows: $("cup-taste-rows") };
}

test("only the tapped scores are sent, and Skip takes one back", async () => {
  const sent = [];
  const { $, rows } = offer(async (path, { method, body }) => {
    sent.push([method, path, body]);
    return { ok: true };
  });
  assert.equal($("cup-taste").hidden, false);
  assert.deepEqual(rows.all().filter((el) => el.attributes["aria-pressed"] === "true"), [], "no score is chosen for them");
  rows.button("Sweetness: 4 out of 5").onclick();
  await settle();
  rows.button("Body: 2 out of 5").onclick();
  await settle();
  rows.button("Sweetness: Skip").onclick();
  await settle();
  assert.deepEqual(sent, [
    ["PUT", "/brews/9/taste", { ...NONE, sweetness: 4 }],
    ["PUT", "/brews/9/taste", { ...NONE, sweetness: 4, body: 2 }],
    ["PUT", "/brews/9/taste", { ...NONE, body: 2 }],
  ]);
  assert.equal($("cup-taste-note").textContent, "Saved.");
});

test("Skip taste hides the rows and sends nothing", () => {
  const { $ } = offer(() => assert.fail("must not send"));
  $("cup-taste-skip").onclick();
  assert.equal($("cup-taste").hidden, true);
});

test("quick taps are saved one at a time, the newest last", async () => {
  const waiting = [];
  const { rows } = offer((_path, { body }) => new Promise((done) => waiting.push({ body, done })));
  rows.button("Body: 1 out of 5").onclick();
  rows.button("Body: 3 out of 5").onclick();
  rows.button("Acidity: 5 out of 5").onclick();
  assert.equal(waiting.length, 1);
  waiting[0].done({ ok: true });
  await settle();
  assert.equal(waiting.length, 2);
  assert.deepEqual(waiting[1].body, { ...NONE, body: 3, acidity: 5 });
});

test("a score that wasn't saved says so", async () => {
  const { $, rows } = offer(async () => ({ ok: false }));
  rows.button("Body: 1 out of 5").onclick();
  await settle();
  assert.match($("cup-taste-note").textContent, /couldn't save/);
});

const cup = (id, taste) => ({
  brew_id: id,
  recipe: `Cup ${id}`,
  bean: "Yirgacheffe",
  brewed_at: "2026-12-30T08:00:00Z",
  score: 4,
  taste: { ...NONE, ...taste },
});
const words = (el) => el.all().map((one) => one.textContent ?? "").join("|");

test("a past cup's scores show, and can be changed and removed", async () => {
  const $ = page();
  const sent = [];
  const list = cupsList({
    call: async (_path, options) => {
      if (!options) return { ok: true, data: { cups: [cup(2, { sweetness: 4 }), cup(1, {})] } };
      sent.push(options.body);
      return { ok: true };
    },
    $,
    lang: () => "en",
    cupsPath: () => "/phone/cups",
    tastePath: (id) => `/phone/brews/${id}/taste`,
  });
  await list.load();
  const box = $("cups-list");
  assert.match(words(box), /Cup 2\|30 Dec 2026 · Yirgacheffe · Rated 4\|Sweetness 4\|Score the taste/);
  assert.match(words(box.children[1]), /Taste not scored/);
  box.children[0].children.at(-1).onclick();
  assert.equal(box.button("Sweetness: 4 out of 5").attributes["aria-pressed"], "true");
  box.button("Sweetness: Remove").onclick();
  await settle();
  assert.deepEqual(sent, [NONE]);
  assert.match(words(box.children[0]), /Taste not scored/);
  const before = box.children[0];
  list.redraw();
  assert.equal(box.children[0], before, "the phone's regular redraw leaves the open cup alone");
});

test("one person's late answer never shows under the next person", async () => {
  const $ = page();
  const waiting = [];
  const list = cupsList({
    call: () => new Promise((done) => waiting.push(done)),
    $,
    lang: () => "en",
    cupsPath: () => "/x",
    tastePath: String,
  });
  list.load();
  const second = list.load();
  waiting[1]({ ok: true, data: { cups: [] } });
  await second;
  waiting[0]({ ok: true, data: { cups: [cup(1, { body: 5 })] } });
  await settle();
  assert.equal($("cups-list").children.length, 0);
  assert.equal($("cups-message").textContent, "No cups yet. They show here after you brew.");
});

test("the scores read in Arabic", () => {
  assert.equal(tasteLine({ ...NONE, body: 2 }, "ar"), "القوام 2");
  assert.equal(tasteLine(NONE, "ar"), "");
});
