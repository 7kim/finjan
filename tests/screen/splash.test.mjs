// Tests for the startup animation's pick and its end by itself (#225, decision 0071).

import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { test } from "node:test";

import { STRINGS } from "../../src/finjan/api/i18n/strings.js";
import {
  COFFEES,
  COFFEE_MS,
  SPLASH_MS,
  coffeeWords,
  featured,
  fit,
  nextSplash,
  startSplash,
} from "../../src/finjan/api/pi_screen/splash.js";

test("the clips take turns and no coffee comes twice in a row", () => {
  for (let coffee = 0; coffee < COFFEES.length; coffee += 1) {
    for (const roll of [0, 0.5, 0.999]) {
      const next = nextSplash({ clip: 0, coffee }, () => roll);
      assert.equal(next.clip, 1);
      assert.notEqual(next.coffee, coffee);
      assert.ok(COFFEES[next.coffee]);
    }
  }
  assert.equal(nextSplash({ clip: 1, coffee: 0 }).clip, 0);
});

test("each coffee has its words in both languages", () => {
  for (const [name, process, accent] of COFFEES) {
    for (const key of [name, process]) assert.ok(STRINGS.en[key] && STRINGS.ar[key], key);
    assert.match(accent, /^#[0-9a-f]{6}$/);
  }
});

const BAG = { name: "Ethiopia Guji", origin: "Ethiopia", variety: "Geisha", process: "Washed" };
const hour = (saver) => Array.from({ length: 12 }, (_, turn) => featured(saver, turn * COFFEE_MS));

test("each mode shows its own coffees, five minutes each", () => {
  assert.equal(new Set(hour({ mode: "examples", bag: BAG })).size, 12, "all the examples in an hour");
  assert.deepEqual(new Set(hour({ mode: "bag", bag: BAG })), new Set([BAG]));
  assert.deepEqual(new Set(hour({ mode: "bag", bag: null })), new Set([null]));
  const both = hour({ mode: "both", bag: BAG });
  both.forEach((coffee, turn) => assert.equal(coffee === BAG, turn % 2 === 0));
  assert.equal(new Set(both).size, 7, "the bag, and another example each time");
  assert.equal(new Set(hour({ mode: "both", bag: null })).size, 12);
  assert.equal(new Set(hour(undefined)).size, 12, "before the hub has answered");
  const saver = { mode: "examples", bag: null };
  assert.equal(featured(saver, COFFEE_MS), featured(saver, 2 * COFFEE_MS - 1));
});

test("only the bag in use is said to be in the machine", () => {
  for (const coffee of COFFEES) assert.equal(coffeeWords(coffee, "en").label, "");
  const words = coffeeWords(BAG, "en");
  assert.equal(words.label, "In the machine");
  assert.equal(words.process, "Geisha · Washed", "its name already has the origin");
  const plain = { name: "House", origin: null, variety: null, process: null };
  assert.equal(coffeeWords(plain, "en").process, "");
  assert.deepEqual([coffeeWords(null, "en").name, coffeeWords(null, "en").label], ["", ""]);
});

test("a very long name ends in dots", () => {
  const line = { style: {}, textContent: "A very long name for a bag of beans" };
  line.getComputedTextLength = () => line.textContent.length * 10;
  fit(line, { max: 100, size: 27, tracking: 2 }, "en");
  assert.equal(line.textContent, "A very lo…");
});

test("anything odd kept from before still gives a clip and a coffee", () => {
  for (const last of [null, {}, 7, "x", { clip: 9, coffee: -1 }, { clip: "0", coffee: 99 }]) {
    const next = nextSplash(last, () => 0.999);
    assert.deepEqual(next, { clip: 1, coffee: COFFEES.length - 1 });
  }
});

test("the animation is over five seconds after the page started, however late it began", (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const element = () => ({
    hidden: false,
    style: {},
    classList: { add() {}, toggle() {} },
    addEventListener() {},
    getComputedTextLength: () => 0,
    play: async () => {},
  });
  globalThis.document = {};
  const run = (elapsed) => {
    const page = { splash: element(), "splash-film": element(), "splash-coffee": element(), "splash-process": element() };
    for (const id of ["splash-label", "splash-art", "splash-glow"]) page[id] = element();
    startSplash({ $: (id) => page[id], lang: "en", elapsed: () => elapsed });
    return page.splash;
  };
  const box = run(800);
  context.mock.timers.tick(SPLASH_MS - 801);
  assert.equal(box.hidden, false);
  context.mock.timers.tick(1);
  assert.equal(box.hidden, true);
  assert.equal(run(SPLASH_MS).hidden, true, "too late to start");
});

test("the files it plays are there", () => {
  for (const name of ["celestial-orbit.mp4", "first-roast.mp4", "jost.woff2", "naskh.woff2", "OFL.txt"]) {
    assert.ok(existsSync(new URL(`../../src/finjan/api/pi_screen/splash/${name}`, import.meta.url)), name);
  }
});
