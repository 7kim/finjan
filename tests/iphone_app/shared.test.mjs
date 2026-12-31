// Tests for adding a friend's recipe on the iPhone (#45): what is shown and sent.
//
// Every link, recipe and answer here is made up; nothing reaches the hub or xBloom.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  MAX_SIDE,
  answerProblem,
  asNewRecipe,
  greyLevels,
  previewLines,
  previewNote,
  readQrPath,
  scaledSize,
  sharedPath,
} from "../../src/finjan/api/iphone_app/shared_logic.js";
import { draftFromForm, formFromRecipe } from "../../src/finjan/api/iphone_app/editor_logic.js";
import { STRINGS } from "../../src/finjan/api/i18n/strings.js";

const NAMES = /xBloom|Tailscale|Omni|xPod|QR|RPM/g;
const noEnglish = (text, what) => {
  assert.doesNotMatch(String(text).replace(NAMES, ""), /[A-Za-z]/, `${what}: ${text}`);
};

const PREVIEW = {
  share_id: "7G6KCNhtht2+zWbf9U7Vnw==",
  name: "Friend's ring pour",
  settings: {
    dripper: "omni",
    dose_g: 16,
    ratio: 15,
    ice_g: 0,
    grind: 55,
    grinder_speed_rpm: 90,
    pours: [
      { water_ml: 40, temperature: 94, pattern: "spiral", flow_ml_s: 3, pause_s: 30, agitate_before: false, agitate_after: true },
      { water_ml: 200, temperature: 92, pattern: "ring", flow_ml_s: 3.5, pause_s: 0, agitate_before: false, agitate_after: false },
    ],
    bypass: { water_ml: 20, temperature: "room temperature" },
  },
  can_save: true,
  problems: [],
  unreadable: [],
};

const OUTSIDE = {
  ...PREVIEW,
  name: "Too strong",
  settings: { ...PREVIEW.settings, dose_g: 40 },
  can_save: false,
  problems: [{ field: "dose_g", message: "dose for the omni dripper is 40 g; allowed 5 to 18 g" }],
};

test("the paths are the phone's own profile's", () => {
  assert.equal(sharedPath("hakim"), "/profiles/hakim/shared-recipes");
  assert.equal(sharedPath("hakim", true), "/profiles/hakim/shared-recipes/preview");
  assert.equal(readQrPath(1600, 1200), "/shared-recipes/read-qr?width=1600&height=1200");
});

test("a photo is scaled down to fit, never up", () => {
  assert.equal(MAX_SIDE, 1600);
  assert.deepEqual(scaledSize(4032, 3024), { width: 1600, height: 1200 });
  assert.deepEqual(scaledSize(3024, 4032), { width: 1200, height: 1600 });
  assert.deepEqual(scaledSize(800, 600), { width: 800, height: 600 });
  assert.deepEqual(scaledSize(10000, 1), { width: 1600, height: 1 });
});

test("each pixel becomes one grey level, and see-through reads as white", () => {
  const rgba = new Uint8ClampedArray([
    0, 0, 0, 255, // black
    255, 255, 255, 255, // white
    255, 0, 0, 255, // red
    0, 0, 0, 0, // see-through
  ]);
  assert.deepEqual([...greyLevels(rgba)], [0, 255, 76, 255]);
  assert.equal(greyLevels(new Uint8ClampedArray(16)).length, 4);
});

test("the preview shows the recipe's settings in a few lines", () => {
  assert.deepEqual(previewLines(PREVIEW, "en"), [
    "Omni dripper",
    "16 g at 1:15",
    "Grind 55 at 90 RPM",
    "2 pours, 240 ml in all",
    "Bypass water: 20 ml",
  ]);
  const noGrind = { ...PREVIEW, settings: { ...PREVIEW.settings, grind: 0, pours: [PREVIEW.settings.pours[1]], bypass: null } };
  assert.deepEqual(previewLines(noGrind, "en").slice(2), ["No grinding", "1 pour, 200 ml in all"]);
  const odd = { ...PREVIEW, settings: { ...PREVIEW.settings, dripper: "cup type 9" } };
  assert.equal(previewLines(odd, "en")[0], "Unknown cup type");
});

test("the preview says whether it can be added, and why not", () => {
  assert.deepEqual(previewNote(PREVIEW, "en"), {
    canSave: true,
    message: STRINGS.en["shared.can_save"],
    lines: [],
  });
  const outside = previewNote(OUTSIDE, "en");
  assert.equal(outside.canSave, false);
  assert.equal(outside.message, STRINGS.en["shared.outside"]);
  assert.deepEqual(outside.lines, [OUTSIDE.problems[0].message]);
  const unreadable = previewNote({ ...PREVIEW, can_save: false, unreadable: ["pour 1 agitation has the setting 7"] }, "en");
  assert.equal(unreadable.message, STRINGS.en["shared.unreadable"]);
  assert.deepEqual(unreadable.lines, ["pour 1 agitation has the setting 7"]);
});

test("in Arabic, the preview reads in Arabic, with the hub's own lines under it", () => {
  for (const line of previewLines(PREVIEW, "ar")) noEnglish(line, "line");
  const outside = previewNote(OUTSIDE, "ar");
  noEnglish(outside.message, "note");
  assert.deepEqual(outside.lines, [OUTSIDE.problems[0].message]);
  noEnglish(previewNote(PREVIEW, "ar").message, "note");
});

const refused = (code, message, extra = {}) => ({
  ok: false,
  status: 422,
  data: { error: { code, message, details: [], ...extra } },
});

test("a bad link or code says so clearly, in the hub's words or Finjan's Arabic", () => {
  for (const code of [
    "share_link_invalid",
    "shared_recipe_not_found",
    "xbloom_unavailable",
    "qr_code_unreadable",
    "shared_recipe_unreadable",
  ]) {
    const answer = refused(code, "The hub's English words.");
    assert.equal(answerProblem(answer, "en").message, "The hub's English words.");
    const arabic = answerProblem(answer, "ar").message;
    assert.equal(arabic, STRINGS.ar[`hub.${code}`]);
    noEnglish(arabic, code);
  }
  const detailed = refused("xbloom_unavailable", "x", { details: ["xBloom didn't answer within 30 seconds."] });
  assert.deepEqual(answerProblem(detailed, "ar").lines, ["xBloom didn't answer within 30 seconds."]);
  const outside = refused("recipe_outside_limits", "x", {
    details: ["dose is 40 g"],
    fields: [{ field: "dose_g", message: "dose is 40 g; allowed 5 to 18 g" }],
  });
  assert.deepEqual(answerProblem(outside, "en").lines, ["dose is 40 g; allowed 5 to 18 g"]);
});

test("a hub that can't be reached says so, and that nothing was added", () => {
  assert.equal(answerProblem(null, "en").message, STRINGS.en["shared.unreachable"]);
  noEnglish(answerProblem(null, "ar").message, "unreachable");
  assert.equal(answerProblem({ ok: false, status: 500, data: null }, "en").message, STRINGS.en["shared.unreachable"]);
});

test("Change it first opens the editor on a new recipe with the shared settings", () => {
  const recipe = asNewRecipe(OUTSIDE);
  assert.equal(recipe.id, null);
  const { draft, problems } = draftFromForm(formFromRecipe(recipe));
  assert.deepEqual(problems, []);
  assert.deepEqual(draft, { name: "Too strong", ...OUTSIDE.settings });
});
