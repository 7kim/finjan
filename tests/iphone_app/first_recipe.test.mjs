// A starting recipe for a bag of beans (#94), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showFirstRecipe, whyLines } from "../../src/finjan/api/iphone_app/first_recipe.js";

globalThis.document = {
  createElement: (tag) => ({ tag, setAttribute(name, value) { this[name] = value; } }),
};

const pour = { water_ml: 45, temperature: 92, pattern: "spiral", flow_ml_s: 3, pause_s: 30 };
const answer = (more = {}) => ({
  name: "Guji",
  settings: { dripper: "omni", dose_g: 15, ratio: 17, grind: 60, grinder_speed_rpm: 100, pours: [pour], bypass: null },
  water_ml: 255,
  roast: null,
  for_origin: true,
  from_cup: null,
  changed_for_roast: false,
  ...more,
});

async function page(hub = {}) {
  const els = {};
  const $ = (id) => (els[id] ??= { children: [], replaceChildren(...given) { this.children = given; } });
  const calls = [];
  const went = [];
  let roast = null;
  let lang = "en";
  const call = async (path, { method = "GET", body } = {}) => {
    calls.push({ path, method, body });
    if (hub.away) throw new Error("away");
    if (hub.wait) await hub.wait;
    if (path.endsWith("/roast")) roast = body.roast;
    return { ok: true, data: method === "GET" ? answer({ roast }) : {} };
  };
  const first = showFirstRecipe({
    call,
    $,
    profileId: "hakim",
    lang: () => lang,
    show: (id) => went.push(id),
    home: () => went.push("home"),
    openEditor: (recipe) => went.push(recipe),
  });
  const opened = first.open({ id: 7, name: "Guji" });
  if (!hub.wait) await opened;
  return { $, calls, went, hub, first, opened, speak: (to) => (lang = to) };
}

test("it says where the recipe comes from", () => {
  assert.equal(
    whyLines(answer({ roast: "dark", for_origin: false, changed_for_roast: true, from_cup: { bean: "Yirga", score: 5 } })).join(" "),
    "From your cup of Yirga, which you rated 5 of 5. The grind and temperature are changed for this roast.",
  );
  assert.equal(whyLines(answer()).length, 3);
  for (const line of whyLines(answer(), "ar")) assert.match(line, /[\u0600-\u06ff]/);
});

test("saying the roast keeps it on the bag and reads the recipe again", async () => {
  const { $, calls } = await page();
  assert.equal($("first-lines").children.length, 5);
  await $("first-roasts").children[2].onclick();
  assert.deepEqual(calls.slice(1), [
    { path: "/beans/bags/7/roast", method: "PUT", body: { roast: "dark", profile_id: "hakim" } },
    { path: "/profiles/hakim/first-recipe/7", method: "GET", body: undefined },
  ]);
  assert.deepEqual($("first-roasts").children.map((one) => one["aria-pressed"]), ["false", "false", "true"]);
});

test("nothing is saved until Add, which saves what was shown, once", async () => {
  const { $, calls, went } = await page();
  assert.ok(calls.every(({ method }) => method === "GET"));
  const saving = $("first-save").onclick();
  $("first-save").onclick();
  await saving;
  const saves = calls.filter(({ method }) => method === "POST");
  assert.deepEqual(saves, [
    { path: "/profiles/hakim/made-recipes", method: "POST", body: { name: "Guji", ...answer().settings } },
  ]);
  assert.deepEqual(went, ["first-recipe", "home"]);
});

test("Change it first opens it in the editor as a new recipe", async () => {
  const { $, went } = await page();
  $("first-change").onclick();
  assert.deepEqual(went.at(-1), { id: null, name: "Guji", settings: answer().settings });
});

test("with no hub it says so and offers nothing to save", async () => {
  const { $, first, speak } = await page({ away: true });
  assert.equal($("first-message").hidden, false);
  assert.equal($("first-recipe-card").hidden, true);
  speak("ar");
  first.redraw();
  assert.match($("first-message").textContent, /[\u0600-\u06ff]/);
});

test("an answer that comes after Back changes nothing", async () => {
  let arrive;
  const { $, opened, went } = await page({ wait: new Promise((resolve) => (arrive = resolve)) });
  $("first-back").onclick();
  arrive();
  await opened;
  assert.equal($("first-recipe-card").hidden, true);
  assert.deepEqual(went, ["first-recipe", "home"]);
});
