// Tests for the iPhone recipe editor (#42): its values, what it sends, and how it
// shows the hub's answer next to each field, on a small fake page. Every value is fake.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  draftFromForm,
  editorTitle,
  errorId,
  fieldId,
  formFromRecipe,
  madeLine,
  madePath,
  madeXBloomLine,
  newForm,
  parseNumber,
  formatWhen,
  restorePath,
  restoreProblem,
  saveProblem,
  versionView,
  versionsPath,
} from "../../src/finjan/api/iphone_app/editor_logic.js";
import { showMadeRecipes } from "../../src/finjan/api/iphone_app/made.js";

const APP = new URL("../../src/finjan/api/iphone_app/", import.meta.url);

// --- The values and what is sent ------------------------------------------

test("a new recipe starts inside every limit, ready to save once it has a name", () => {
  const { draft, problems } = draftFromForm({ ...newForm(), name: "Morning" });
  assert.deepEqual(problems, []);
  assert.deepEqual(draft, {
    name: "Morning",
    dripper: "omni",
    dose_g: 15,
    ratio: 16,
    ice_g: 0,
    grind: 60,
    grinder_speed_rpm: 100,
    pours: [
      { water_ml: 40, temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 30, agitate_before: false, agitate_after: false },
      { water_ml: 100, temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 0, agitate_before: false, agitate_after: false },
      { water_ml: 100, temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 0, agitate_before: false, agitate_after: false },
    ],
    bypass: null,
  });
  // 15 g at 1:16 is 240 ml, and the pours add up to it.
  assert.equal(draft.pours.reduce((sum, pour) => sum + pour.water_ml, 0), draft.dose_g * draft.ratio);
});

test("numbers typed on an Arabic keyboard read as numbers", () => {
  assert.equal(parseNumber("١٥"), 15);
  assert.equal(parseNumber("٣٫٥"), 3.5);
  assert.equal(parseNumber("۹۳"), 93);
  assert.equal(parseNumber(" 3,2 "), 3.2);
  assert.equal(parseNumber("-4"), -4);
  assert.equal(parseNumber(""), null);
  assert.equal(parseNumber("lots"), null);
  assert.equal(parseNumber("1e3"), null);
});

test("a number outside a limit is still sent: the limits are the hub's to check", () => {
  const form = { ...newForm(), name: "Too much", dose_g: "40", grind: "12.5" };
  const { draft, problems } = draftFromForm(form);
  assert.deepEqual(problems, []);
  assert.equal(draft.dose_g, 40);
  assert.equal(draft.grind, 12.5);
});

test("an empty field or one that isn't a number is caught on the phone", () => {
  const form = newForm();
  form.dose_g = "";
  form.pours[1].flow_ml_s = "fast";
  form.pours[2].temperature = "";
  form.bypass_on = true;
  form.bypass.water_ml = "x";
  const { problems } = draftFromForm(form);
  assert.deepEqual(problems, [
    { field: "name", key: "editor.required" },
    { field: "dose_g", key: "editor.required" },
    { field: "pours.1.flow_ml_s", key: "editor.not_number" },
    { field: "pours.2.temperature", key: "editor.required" },
    { field: "bypass.water_ml", key: "editor.not_number" },
  ]);
});

test("the machine's temperature settings are sent by name", () => {
  const form = { ...newForm(), name: "Settings", bypass_on: true };
  form.pours[0].temperature_kind = "boiling point";
  form.pours[0].temperature = "";
  form.bypass = { water_ml: "20", temperature_kind: "room temperature", temperature: "" };
  const { draft, problems } = draftFromForm(form);
  assert.deepEqual(problems, []);
  assert.equal(draft.pours[0].temperature, "boiling point");
  assert.deepEqual(draft.bypass, { water_ml: 20, temperature: "room temperature" });
});

const MADE = {
  id: 4,
  profile: "hakim",
  name: "Morning omni",
  settings: {
    dripper: "omni",
    dose_g: 15,
    ratio: 16,
    ice_g: 0,
    grind: 60,
    grinder_speed_rpm: 100,
    pours: [
      { water_ml: 40, temperature: "boiling point", pattern: "spiral", flow_ml_s: 3, pause_s: 30, agitate_before: false, agitate_after: true },
      { water_ml: 200, temperature: 93, pattern: "ring", flow_ml_s: 3.5, pause_s: 0, agitate_before: false, agitate_after: false },
    ],
    bypass: { water_ml: 20, temperature: "room temperature" },
  },
  made_at: "2026-12-27T07:00:00Z",
  changed_at: "2026-12-27T07:00:00Z",
};

test("a saved recipe opens in the editor as it was saved, and sends back the same", () => {
  const form = formFromRecipe(MADE);
  assert.equal(form.pours[0].temperature_kind, "boiling point");
  assert.equal(form.pours[1].temperature, "93");
  assert.equal(form.bypass_on, true);
  const { draft } = draftFromForm(form);
  assert.deepEqual(draft, { name: MADE.name, ...MADE.settings });
});

test("each field has its own place on the page, and the paths are the profile's own", () => {
  assert.equal(fieldId("pours.0.water_ml"), "field-pours-0-water_ml");
  assert.equal(errorId("bypass.temperature"), "error-bypass-temperature");
  assert.equal(madePath("hakim"), "/profiles/hakim/made-recipes");
  assert.equal(madePath("hakim", 4), "/profiles/hakim/made-recipes/4");
  assert.equal(editorTitle(null), "New recipe");
  assert.equal(editorTitle(4), "Change recipe");
  assert.equal(madeLine(MADE), "Omni dripper");
});

const REFUSED = {
  ok: false,
  status: 422,
  data: {
    error: {
      code: "recipe_outside_limits",
      message: "Recipe 'X' from button was refused at save: …",
      details: ["dose for the omni dripper is 19 g; allowed 5 to 18 g, whole numbers"],
      fields: [
        { field: "dose_g", message: "dose for the omni dripper is 19 g; allowed 5 to 18 g, whole numbers" },
        { field: "pours.1.water_ml", message: "pour 2 water is 241 ml; allowed 1 to 240 ml" },
      ],
    },
  },
};

test("a failing value is shown next to its field, in the hub's words", () => {
  const shown = saveProblem(REFUSED, "en");
  assert.equal(shown.fields.get("dose_g"), "dose for the omni dripper is 19 g; allowed 5 to 18 g, whole numbers");
  assert.equal(shown.fields.get("pours.1.water_ml"), "pour 2 water is 241 ml; allowed 1 to 240 ml");
  assert.equal(shown.message, "Some settings need a change. Each one says what, next to it.");
});

test("in Arabic, a failing value says so in Arabic, with the hub's line under it", () => {
  const shown = saveProblem(REFUSED, "ar");
  assert.equal(shown.fields.get("dose_g").split("\n")[0], "خارج حدود الآلة.");
  assert.match(shown.fields.get("dose_g").split("\n")[1], /19 g/);
  assert.doesNotMatch(shown.message, /[A-Za-z]/);
});

test("a value the hub can't read, a recipe that isn't yours and no answer each say so", () => {
  const invalid = { ok: false, status: 422, data: { error: { code: "invalid_request", message: "x", details: [], fields: [{ field: "pours.0.pattern", message: "Input should be 'spiral'" }] } } };
  assert.equal(saveProblem(invalid).fields.get("pours.0.pattern"), "Finjan can't use this value.");
  const gone = { ok: false, status: 404, data: { error: { code: "recipe_not_found", message: "x", details: [] } } };
  assert.equal(saveProblem(gone).message, "This recipe isn't one of yours any more, so Finjan couldn't save it.");
  assert.equal(saveProblem(null).message, "Finjan couldn't save the recipe. Your changes are still here.");
  assert.equal(saveProblem(null).fields.size, 0);
});

// --- The editor on a fake page ------------------------------------------------

class FakeElement {
  constructor(tag, page, id = null) {
    this.tagName = tag.toUpperCase();
    this.page = page;
    this._id = null;
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.value = "";
    this.checked = false;
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    if (id) this.id = id;
  }
  get id() {
    return this._id;
  }
  set id(value) {
    this._id = value;
    this.page.set(value, this); // a field made by script is found by its id too
  }
  addEventListener(kind, listener) {
    (this.listeners[kind] ??= []).push(listener);
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  fire(kind) {
    for (const listener of this.listeners[kind] ?? []) listener({ preventDefault() {} });
  }
}

function fakePage() {
  const html = readFileSync(new URL("index.html", APP), "utf-8");
  const page = new Map();
  for (const match of html.matchAll(/<(\w+)[^>]*\sid="([^"]+)"[^>]*>/g)) {
    const element = new FakeElement(match[1], page, match[2]);
    element.hidden = /\shidden[\s>]/.test(match[0]);
  }
  globalThis.document = { createElement: (tag) => new FakeElement(tag, page) };
  return page;
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

async function editor({ answers = [], lang = "en", profileName = undefined } = {}) {
  const page = fakePage();
  const calls = [];
  const views = [];
  let homes = 0;
  const call = async (path, options = {}) => {
    calls.push({ path, ...options });
    const next = answers.shift();
    if (next === undefined) throw new Error(`unexpected call ${path}`);
    if (next instanceof Error) throw next;
    return next;
  };
  const made = showMadeRecipes({
    call,
    $: (id) => page.get(id) ?? null,
    profileId: "hakim",
    profileName,
    lang: () => lang,
    show: (view) => views.push(view),
    home: () => {
      homes += 1;
    },
  });
  await made.loaded;
  return { page, calls, views, made, homes: () => homes, setLang: (now) => (lang = now) };
}

const LIST = { ok: true, status: 200, data: { recipes: [MADE] } };

test("the home screen lists the recipes this person made, and opens one to change", async () => {
  const { page, calls, views } = await editor({ answers: [LIST] });
  assert.equal(calls[0].path, "/profiles/hakim/made-recipes");
  const [item] = page.get("made-recipes").children;
  const button = item.children[0];
  assert.equal(button.children[0].textContent, "Morning omni");
  assert.equal(button.children[0].dir, "auto");
  assert.equal(page.get("no-made").hidden, true);
  button.fire("click");
  assert.deepEqual(views, ["editor"]);
  assert.equal(page.get("editor-title").textContent, "Change recipe");
  assert.equal(page.get("field-name").value, "Morning omni");
  assert.equal(page.get("field-pours-1-water_ml").value, "200");
  assert.equal(page.get("field-pours-0-temperature_kind").value, "boiling point");
  assert.equal(page.get("field-pours-0-temperature").hidden, true);
  assert.equal(page.get("field-bypass").checked, true);
  assert.equal(page.get("bypass-fields").hidden, false);
});

test("each recipe says where it stands in the person's xBloom app, in English and Arabic", async () => {
  const states = {
    written: ["In your xBloom app", "في تطبيق xBloom لديك"],
    waiting: ["Going to your xBloom app at the next sync", "ستُرسَل إلى تطبيق xBloom لديك في المزامنة التالية"],
    failed: [
      "Not in your xBloom app yet. Finjan tries again at the next sync.",
      "ليست في تطبيق xBloom لديك بعد. سيحاول فنجان مرة أخرى في المزامنة التالية.",
    ],
    no_account: [
      "Not in an xBloom app: this profile has no xBloom account linked.",
      "ليست في تطبيق xBloom: لا يوجد حساب xBloom مرتبط بهذا الملف الشخصي.",
    ],
  };
  for (const [state, [english, arabic]] of Object.entries(states)) {
    const made = { ...MADE, xbloom: { state } };
    assert.equal(madeXBloomLine(made), english);
    assert.equal(madeXBloomLine(made, "ar"), arabic);
  }
  assert.equal(madeXBloomLine(MADE), "");
  assert.equal(madeXBloomLine({ ...MADE, xbloom: { state: "something new" } }), "");

  const failed = { ...MADE, xbloom: { state: "failed", error: "xBloom couldn't be reached." } };
  const { page, setLang, made } = await editor({
    answers: [{ ok: true, status: 200, data: { recipes: [failed] } }],
  });
  const line = () => page.get("made-recipes").children[0].children[0].children[2];
  assert.equal(line().textContent, states.failed[0]);
  assert.equal(line().className, "detail xbloom failed");
  assert.equal(line().hidden, false);
  setLang("ar");
  made.redraw();
  assert.equal(line().textContent, states.failed[1]);
});

test("a recipe the hub says nothing about shows no xBloom line", async () => {
  const { page } = await editor({ answers: [LIST] });
  const line = page.get("made-recipes").children[0].children[0].children[2];
  assert.equal(line.hidden, true);
});

test("the guest keeps no recipes, so the panel stays hidden", async () => {
  const guest = { ok: false, status: 409, data: { error: { code: "profile_keeps_nothing", message: "x", details: [] } } };
  const { page } = await editor({ answers: [guest] });
  assert.equal(page.get("made-panel").hidden, true);
});

test("a list the hub couldn't give says so", async () => {
  const { page } = await editor({ answers: [new Error("no hub")] });
  assert.equal(page.get("made-message").hidden, false);
  assert.equal(page.get("made-message").textContent, "Finjan couldn't read the recipes you made just now.");
});

test("a new recipe is saved for this phone's profile, from the iPhone, then home shows again", async () => {
  const saved = { ok: true, status: 201, data: { ...MADE, id: 5 } };
  const { page, calls, homes } = await editor({ answers: [{ ok: true, status: 200, data: { recipes: [] } }, saved] });
  assert.equal(page.get("no-made").hidden, false);
  page.get("new-recipe").onclick();
  assert.equal(page.get("editor-title").textContent, "New recipe");
  assert.equal(page.get("pours").children.length, 3);
  page.get("field-name").value = "Evening omni";
  page.get("field-grind").value = "55";
  await page.get("editor-save").onclick();
  const sent = calls[1];
  assert.equal(sent.path, "/profiles/hakim/made-recipes");
  assert.equal(sent.method, "POST");
  assert.equal(sent.body.name, "Evening omni");
  assert.equal(sent.body.grind, 55);
  assert.equal(homes(), 1);
});

test("a change goes back to the same recipe, and pours can be added and removed", async () => {
  const saved = { ok: true, status: 200, data: MADE };
  const { page, calls } = await editor({ answers: [LIST, saved] });
  page.get("made-recipes").children[0].children[0].fire("click");
  page.get("add-pour").onclick();
  assert.equal(page.get("pours").children.length, 3);
  page.get("field-pours-2-water_ml").value = "15";
  // Remove the first pour: the others move up, keeping what was typed.
  const firstRow = page.get("pours").children[0];
  firstRow.children.at(-1).fire("click");
  assert.equal(page.get("pours").children.length, 2);
  assert.equal(page.get("field-pours-1-water_ml").value, "15");
  await page.get("editor-save").onclick();
  assert.equal(calls[1].method, "PUT");
  assert.equal(calls[1].path, "/profiles/hakim/made-recipes/4");
  assert.deepEqual(calls[1].body.pours.map((pour) => pour.water_ml), [200, 15]);
});

test("the phone's own problems show next to each field, and nothing is sent", async () => {
  const { page, calls } = await editor({ answers: [LIST] });
  page.get("new-recipe").onclick();
  page.get("field-dose_g").value = "a lot";
  await page.get("editor-save").onclick();
  assert.equal(calls.length, 1);
  assert.equal(page.get("error-name").textContent, "Fill this in.");
  assert.equal(page.get("error-name").hidden, false);
  assert.equal(page.get("error-dose_g").textContent, "Type a number.");
  assert.equal(page.get("error-ratio").hidden, true);
  assert.equal(page.get("editor-message").textContent, "Some settings need a change. Each one says what, next to it.");
});

test("a value outside the limits is shown next to its field, and the recipe stays open", async () => {
  const { page, calls, homes, views } = await editor({ answers: [LIST, REFUSED] });
  page.get("made-recipes").children[0].children[0].fire("click");
  page.get("field-dose_g").value = "19";
  page.get("field-pours-1-water_ml").value = "241";
  await page.get("editor-save").onclick();
  assert.equal(calls.length, 2);
  assert.equal(homes(), 0);
  assert.deepEqual(views, ["editor"]);
  assert.equal(page.get("error-dose_g").hidden, false);
  assert.match(page.get("error-dose_g").textContent, /19 g; allowed 5 to 18 g/);
  assert.match(page.get("error-pours-1-water_ml").textContent, /241 ml/);
  assert.equal(page.get("error-ratio").hidden, true);
  // What was typed is still there, to fix.
  assert.equal(page.get("field-dose_g").value, "19");
  assert.equal(page.get("editor-save").disabled, false);
});

test("the hub's answer reads again in Arabic after a switch, with what was typed kept", async () => {
  const run = await editor({ answers: [LIST, REFUSED] });
  const { page } = run;
  page.get("made-recipes").children[0].children[0].fire("click");
  page.get("field-dose_g").value = "19";
  await page.get("editor-save").onclick();
  run.setLang("ar");
  run.made.redraw();
  assert.equal(page.get("editor-title").textContent, "تعديل الوصفة");
  assert.equal(page.get("error-dose_g").textContent.split("\n")[0], "خارج حدود الآلة.");
  assert.equal(page.get("field-dose_g").value, "19");
  assert.doesNotMatch(page.get("editor-message").textContent, /[A-Za-z]/);
});

test("a save that can't reach the hub keeps the recipe open, to try again", async () => {
  const { page, homes } = await editor({ answers: [LIST, new Error("no hub")] });
  page.get("new-recipe").onclick();
  page.get("field-name").value = "Offline";
  await page.get("editor-save").onclick();
  assert.equal(homes(), 0);
  assert.equal(page.get("editor-message").textContent, "Finjan couldn't save the recipe. Your changes are still here.");
  assert.equal(page.get("field-name").value, "Offline");
});

test("Cancel goes home and saves nothing", async () => {
  const { page, calls, homes } = await editor({ answers: [LIST] });
  page.get("new-recipe").onclick();
  page.get("editor-cancel").onclick();
  assert.equal(homes(), 1);
  assert.equal(calls.length, 1);
});

// --- A recipe's history (#43) ---------------------------------------------------

process.env.TZ = "UTC"; // the phone shows its own time; these tests read it in UTC

const SETTINGS = MADE.settings;
const V1 = {
  recipe_id: 4,
  number: 1,
  name: "Morning omni",
  settings: SETTINGS,
  saved_at: "2026-12-27T07:00:00Z",
  saved_by: "hakim",
  surface: "iphone",
  ai: null,
  restored_from: null,
};
const V2 = { ...V1, number: 2, name: "Morning omni, finer", settings: { ...SETTINGS, grind: 55 }, saved_at: "2026-12-27T08:30:00Z", surface: "pi" };
const VERSIONS = { ok: true, status: 200, data: { versions: [V2, V1] } };

test("each version says who saved it, from where and when, in both languages", () => {
  assert.equal(formatWhen("2026-12-27T08:30:00Z", "en"), "27 Dec 2026, 08:30");
  const arabic = formatWhen("2026-12-27T08:30:00Z", "ar");
  assert.match(arabic, /08:30/);
  assert.doesNotMatch(arabic, /[\u0660-\u0669]/, "no Eastern Arabic digits");

  const newest = versionView(V2, { newest: true, names: { hakim: "Hakim" } });
  assert.equal(newest.title, "Version 2");
  assert.equal(newest.saved, "27 Dec 2026, 08:30, by Hakim from the Pi");
  assert.equal(newest.summary, "15 g at 1:16, grind 55, 2 pours");
  assert.equal(newest.restoredFrom, null);
  assert.deepEqual([newest.current, newest.canRestore], [true, false]);

  const first = versionView({ ...V1, restored_from: 3 }, { newest: false });
  assert.equal(first.saved, "27 Dec 2026, 07:00, by hakim from the iPhone");
  assert.equal(first.restoredFrom, "Restored from version 3");
  assert.equal(first.canRestore, true);

  // A recipe made before Finjan kept versions doesn't know where it was saved.
  const older = versionView({ ...V1, surface: null }, { newest: false, names: { hakim: "Hakim" } });
  assert.equal(older.saved, "27 Dec 2026, 07:00, by Hakim");

  const inArabic = versionView(V2, { newest: true, lang: "ar", names: { hakim: "حكيم" } });
  assert.equal(inArabic.title, "النسخة 2");
  assert.match(inArabic.saved, /حفظها حكيم من جهاز Pi$/);
  assert.equal(inArabic.summary, "15 غ بنسبة 1:16، الطحن 55، صبّتان");
});

test("the history's paths are the profile's own recipe", () => {
  assert.equal(versionsPath("hakim", 4), "/profiles/hakim/made-recipes/4/versions");
  assert.equal(restorePath("hakim", 4, 1), "/profiles/hakim/made-recipes/4/versions/1/restore");
});

test("a restore that didn't work says why", () => {
  const outside = {
    ok: false,
    status: 422,
    data: { error: { code: "recipe_outside_limits", message: "x", details: [], fields: [{ field: "grind", message: "Grind 81 is outside 0 to 80." }] } },
  };
  assert.equal(
    restoreProblem(outside, "en"),
    "This version is outside the machine's limits now, so Finjan can't restore it.\nGrind 81 is outside 0 to 80.",
  );
  assert.match(restoreProblem(outside, "ar").split("\n")[0], /خارج حدود الآلة/);
  const gone = { ok: false, status: 404, data: { error: { code: "recipe_version_not_found", message: "x", details: [] } } };
  assert.equal(restoreProblem(gone, "en"), "This version isn't there any more, so Finjan couldn't restore it.");
  assert.equal(restoreProblem(null, "en"), "Finjan couldn't restore this version. Try again.");
});

test("History shows only for a saved recipe", async () => {
  const { page } = await editor({ answers: [LIST] });
  page.get("new-recipe").onclick();
  assert.equal(page.get("editor-history").hidden, true);
  page.get("editor-cancel").onclick();
  page.get("made-recipes").children[0].children[0].fire("click");
  assert.equal(page.get("editor-history").hidden, false);
});

test("History lists every version, newest first, and only earlier ones can be restored", async () => {
  const { page, calls, views } = await editor({ answers: [LIST, VERSIONS], profileName: "Hakim" });
  page.get("made-recipes").children[0].children[0].fire("click");
  await page.get("editor-history").onclick();
  assert.deepEqual(views, ["editor", "history"]);
  assert.equal(calls[1].path, "/profiles/hakim/made-recipes/4/versions");
  assert.equal(page.get("history-title").textContent, "History of Morning omni");
  const [newest, first] = page.get("history-versions").children;
  assert.deepEqual(
    newest.children.map((part) => part.textContent),
    ["Version 2", "Morning omni, finer", "27 Dec 2026, 08:30, by Hakim from the Pi", "15 g at 1:16, grind 55, 2 pours", "In use now"],
  );
  assert.equal(newest.children.at(-1).tagName, "SPAN");
  assert.equal(first.children.at(-1).tagName, "BUTTON");
  assert.equal(first.children.at(-1).textContent, "Restore this version");
});

test("restoring the first version makes it the newest, and the editor shows it", async () => {
  const restored = { ok: true, status: 200, data: { ...MADE, version: 3 } };
  const after = { ok: true, status: 200, data: { versions: [{ ...V1, number: 3, restored_from: 1 }, V2, V1] } };
  const { page, calls, views } = await editor({ answers: [LIST, VERSIONS, restored, after] });
  page.get("made-recipes").children[0].children[0].fire("click");
  page.get("field-grind").value = "50"; // typed, not saved: the restore replaces it
  await page.get("editor-history").onclick();
  page.get("history-versions").children[1].children.at(-1).fire("click");
  await settle();
  await settle();
  assert.equal(calls[2].path, "/profiles/hakim/made-recipes/4/versions/1/restore");
  assert.equal(calls[2].method, "POST");
  assert.equal(calls[3].path, "/profiles/hakim/made-recipes/4/versions");
  assert.equal(page.get("history-message").hidden, false);
  assert.equal(page.get("history-message").textContent, "Version 1 is back, saved as version 3.");
  const items = page.get("history-versions").children;
  assert.equal(items.length, 3);
  assert.equal(items[0].children[3].textContent, "Restored from version 1");
  page.get("history-back").onclick();
  assert.deepEqual(views, ["editor", "history", "editor"]);
  assert.equal(page.get("field-grind").value, "60");
});

test("a version outside the limits now isn't restored, and the history says why in Arabic too", async () => {
  const outside = {
    ok: false,
    status: 422,
    data: { error: { code: "recipe_outside_limits", message: "x", details: [], fields: [{ field: "grind", message: "Grind 81 is outside 0 to 80." }] } },
  };
  const run = await editor({ answers: [LIST, VERSIONS, outside] });
  const { page, calls } = run;
  page.get("made-recipes").children[0].children[0].fire("click");
  await page.get("editor-history").onclick();
  page.get("history-versions").children[1].children.at(-1).fire("click");
  await settle();
  assert.equal(calls.length, 3);
  assert.match(page.get("history-message").textContent, /^This version is outside the machine's limits now/);
  assert.equal(page.get("history-versions").children[1].children.at(-1).disabled, false);
  run.setLang("ar");
  run.made.redraw();
  assert.equal(page.get("history-title").textContent, "سجلّ Morning omni");
  assert.match(page.get("history-message").textContent.split("\n")[0], /خارج حدود الآلة/);
  assert.equal(page.get("history-versions").children[0].children[0].textContent, "النسخة 2");
});

test("a history the hub couldn't give says so, and Back keeps what was typed", async () => {
  const { page, views } = await editor({ answers: [LIST, new Error("no hub")] });
  page.get("made-recipes").children[0].children[0].fire("click");
  page.get("field-grind").value = "50";
  await page.get("editor-history").onclick();
  assert.equal(page.get("history-message").textContent, "Finjan couldn't read this recipe's history just now.");
  page.get("history-back").onclick();
  assert.deepEqual(views, ["editor", "history", "editor"]);
  assert.equal(page.get("field-grind").value, "50");
});
