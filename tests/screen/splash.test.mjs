// Tests for the startup animation's pick and its end by itself (#225, decision 0071).

import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { test } from "node:test";

import { STRINGS } from "../../src/finjan/api/i18n/strings.js";
import { COFFEES, SPLASH_MS, nextSplash, startSplash } from "../../src/finjan/api/pi_screen/splash.js";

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
  for (const key of COFFEES.flat()) assert.ok(STRINGS.en[key] && STRINGS.ar[key], key);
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
