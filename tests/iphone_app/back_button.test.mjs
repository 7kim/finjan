// Tests for the phone's Back button inside the app, on a fake browser history.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { BACK_BUTTONS, backButton } from "../../src/finjan/api/iphone_app/back_button.js";

const APP = new URL("../../src/finjan/api/iphone_app/", import.meta.url);

/** A history like a browser's: a step happens later, and tells the page. */
function fakeApp(buttons = {}) {
  let entries = [null];
  let at = 0;
  let heard = () => {};
  let left = false;
  const step = (by) => {
    setTimeout(() => {
      if (at + by < 0) left = true;
      else if (at + by < entries.length) {
        at += by;
        heard();
      }
    }, 1);
  };
  const history = {
    get state() {
      return entries[at];
    },
    pushState(state) {
      entries = [...entries.slice(0, at + 1), state];
      at += 1;
    },
    back: () => step(-1),
    forward: () => step(1),
  };
  const app = { view: "loading", entries: () => entries.length, at: () => at, left: () => left };
  const $ = (id) => ({ hidden: !buttons[id], click: () => app.show(buttons[id]) });
  const shown = backButton({ $, page: { history, addEventListener: (_kind, on) => (heard = on) } });
  app.show = (view) => {
    app.view = view;
    shown(view);
  };
  app.back = async () => {
    history.back();
    await settled();
  };
  return app;
}

const settled = () => new Promise((resolve) => setTimeout(resolve, 15));

test("Back goes to the previous screen, and leaves only from home", async () => {
  const app = fakeApp({ "history-back": "editor", "editor-cancel": "home" });
  app.show("home");
  app.show("editor");
  app.show("history");
  await app.back();
  assert.equal(app.view, "editor");
  await app.back();
  assert.equal(app.view, "home");
  assert.equal(app.left(), false);
  await app.back();
  assert.equal(app.left(), true);
});

test("the app's own Back button leaves no extra step on home", async () => {
  const app = fakeApp();
  app.show("home");
  app.show("chat");
  app.show("loading");
  app.show("home");
  await settled();
  assert.equal(app.at(), 0);
  assert.equal(app.view, "home");
});

test("a screen opened at once after going home stays open", async () => {
  const app = fakeApp({ "picks-back": "home" });
  app.show("home");
  app.show("chat");
  app.show("home");
  app.show("picks");
  await settled();
  assert.equal(app.view, "picks");
  await app.back();
  assert.equal(app.view, "home");
  assert.equal(app.left(), false);
});

test("a running brew has no way back, so Back stays on it", async () => {
  const app = fakeApp();
  app.show("home");
  app.show("progress");
  await app.back();
  await app.back();
  assert.equal(app.view, "progress");
  assert.equal(app.left(), false);
});

test("every screen of the app is known, and its button is on the page", () => {
  const list = /const VIEWS = \[([^\]]*)\]/.exec(readFileSync(new URL("app.js", APP), "utf-8"))[1];
  const views = [...list.matchAll(/"([^"]+)"/g)].map(([, name]) => name);
  const inner = views.filter((name) => !["loading", "signin", "home", "problem"].includes(name));
  assert.deepEqual(Object.keys(BACK_BUTTONS).sort(), inner.sort());
  const page = readFileSync(new URL("index.html", APP), "utf-8");
  for (const id of Object.values(BACK_BUTTONS)) assert.ok(page.includes(`id="${id}"`), id);
});
