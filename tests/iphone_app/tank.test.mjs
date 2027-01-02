// Tests for the water left on the iPhone (#252), on a fake page with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { showTank } from "../../src/finjan/api/iphone_app/tank.js";
import { tankLeft } from "../../src/finjan/api/i18n/strings.js";

const TANK = { low: false, left_ml: 750, cups: 3, cup_ml: 250 };
const NOT_SEEN = { ...TANK, left_ml: null, cups: null };
const LOW = { ...NOT_SEEN, low: true };

async function panel(answers) {
  const elements = {};
  const $ = (id) => (elements[id] ??= { textContent: "", hidden: true });
  const asked = [];
  const call = async (...sent) => {
    asked.push(sent);
    const answer = answers.shift();
    if (answer === "offline") throw new Error("offline");
    return { ok: true, data: answer };
  };
  const tank = showTank({ call, $, profileId: "brother", lang: () => "en" });
  await tank.load();
  return { $, asked, tank };
}

test("the water left reads in whole cups, or OK or low, in both languages", () => {
  const cups = (count, language) => tankLeft({ ...TANK, cups: count }, language);
  assert.equal(cups(3, "en"), "About 3 cups");
  assert.equal(cups(1, "en"), "About 1 cup");
  assert.deepEqual([1, 2, 3, 11].map((count) => cups(count, "ar")), [
    "نحو كوب واحد",
    "نحو كوبين",
    "نحو 3 أكواب",
    "نحو 11 كوبًا",
  ]);
  assert.deepEqual([tankLeft(NOT_SEEN, "en"), tankLeft(LOW, "en")], ["OK", "Low, fill the tank"]);
  assert.deepEqual([tankLeft(NOT_SEEN, "ar"), tankLeft(LOW, "ar")], ["كافٍ", "منخفض، املأ الخزان"]);
  assert.equal(tankLeft(null, "en"), "");
});

test("it reads this person's cups, and keeps the last answer when the hub is away", async () => {
  const { $, asked, tank } = await panel([TANK, "offline", LOW]);
  assert.deepEqual(asked, [["/tank?profile_id=brother"]]);
  assert.equal($("tank-left").textContent, "About 3 cups");
  assert.equal($("tank-message").hidden, true);
  await tank.load();
  assert.equal($("tank-left").textContent, "About 3 cups");
  assert.equal($("tank-message").hidden, false);
  await tank.load();
  assert.equal($("tank-left").textContent, "Low, fill the tank");
  assert.equal($("tank-message").hidden, true);
});

test("there is nothing to fill in, and one line says how it works", () => {
  const html = readFileSync(new URL("../../src/finjan/api/iphone_app/index.html", import.meta.url), "utf8");
  const shown = html.slice(html.indexOf('id="tank-panel"'), html.indexOf('id="water-panel"'));
  assert.doesNotMatch(shown, /<input/);
  assert.deepEqual(shown.match(/<button id="[^"]+"/g), ['<button id="open-water-test"']);
  assert.match(shown, /Finjan counts this down by itself\. When it says low, fill it to the top\./);
});
