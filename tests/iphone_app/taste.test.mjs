// What Gahwaji remembers (#74), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showTaste } from "../../src/finjan/api/iphone_app/taste.js";

globalThis.document = {
  createElement: () => ({
    children: [],
    append(...given) {
      this.children.push(...given);
    },
  }),
};

const has = (...notes) => ({ ok: true, status: 200, data: { notes } });
const bad = (status) => ({ ok: false, status, data: { error: { code: "x" } } });
const LIGHT = { id: 1, note: "Likes light coffee" };
const HOT = { id: 2, note: "يحبها ساخنة" };

function page(answers) {
  const els = {};
  const $ = (id) =>
    (els[id] ??= {
      children: [],
      replaceChildren(...given) {
        this.children = given;
      },
    });
  const sent = [];
  const lost = [];
  const call = async (path, options) => {
    sent.push([options?.method ?? "GET", path]);
    const answer = await answers.shift();
    if (answer instanceof Error) throw answer;
    return answer;
  };
  const taste = showTaste({ call, $, lang: () => "en", problem: (status) => lost.push(status) });
  const notes = () => $("taste-notes").children.map(({ children }) => children[0].textContent);
  const remove = (at) => $("taste-notes").children[at].children[1];
  return { $, taste, sent, lost, notes, remove };
}

test("the notes show, and Delete takes one away", async () => {
  const { $, taste, sent, notes, remove } = page([has(LIGHT, HOT), has(HOT), has()]);
  await taste.open("hakim");
  assert.deepEqual(notes(), [LIGHT.note, HOT.note]);
  assert.equal(remove(0).ariaLabel, "Delete: Likes light coffee");
  await remove(0).onclick();
  assert.deepEqual(sent[1], ["DELETE", "/phone/taste-notes/1"]);
  assert.deepEqual(notes(), [HOT.note]);
  assert.equal($("taste-empty").hidden, true);
  await remove(0).onclick();
  assert.equal($("taste-empty").hidden, false);
});

test("a note that wasn't deleted stays and says so; one gone already leaves the list", async () => {
  const { $, taste, notes, remove } = page([has(LIGHT), new Error("lost"), bad(404), has()]);
  await taste.open("hakim");
  await remove(0).onclick();
  assert.deepEqual(notes(), [LIGHT.note]);
  assert.equal($("taste-message").hidden, false);
  await remove(0).onclick();
  assert.deepEqual(notes(), []);
  assert.equal($("taste-message").hidden, true);
});

test("another person on the same phone never sees the first one's notes", async () => {
  let late;
  const slow = new Promise((done) => {
    late = done;
  });
  const { taste, notes } = page([has(LIGHT), slow, has(HOT)]);
  await taste.open("hakim");
  const reading = taste.load();
  const other = taste.open("brother");
  assert.deepEqual(notes(), []);
  late(has(LIGHT));
  await reading;
  await other;
  assert.deepEqual(notes(), [HOT.note]);
  taste.forget();
  assert.deepEqual(notes(), []);
});

test("a lost sign-in is passed on", async () => {
  const { taste, lost } = page([bad(401)]);
  await taste.open("hakim");
  assert.deepEqual(lost, [401]);
});
