// Tests for the English and Arabic words of the Pi touchscreen and the iPhone app (#31).
//
// The check the ticket asks for: a word missing in one language fails here, in
// CI. It also walks every view the screens can show in Arabic and checks no
// English is left in it, apart from names and the hub's own detail lines.

import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";

import {
  bagStatus,
  LANGUAGES,
  STRINGS,
  applyLanguage,
  direction,
  formatDay,
  formatGrams,
  formatMl,
  formatSeconds,
  hubText,
  otherLanguage,
  pickLanguage,
  queueLine,
  queueName,
  t,
} from "../../src/finjan/api/i18n/strings.js";
import * as pi from "../../src/finjan/api/pi_screen/logic.js";
import * as phone from "../../src/finjan/api/iphone_app/logic.js";

const API = new URL("../../src/finjan/api/", import.meta.url);
const read = (path) => readFileSync(new URL(path, API), "utf-8");
const PAGES = ["pi_screen/index.html", "iphone_app/index.html"];
const SCRIPTS = [
  "pi_screen/screen.js",
  "pi_screen/logic.js",
  "pi_screen/rating.js",
  "pi_screen/splash.js",
  "iphone_app/app.js",
  "iphone_app/logic.js",
  "iphone_app/recipes.js",
  "i18n/live.js",
  "i18n/care.js",
  "i18n/adjust.js",
  "i18n/decaf.js",
  "i18n/brew_graph.js",
  "i18n/rinse.js",
  "i18n/water_test.js",
  "iphone_app/rinse_setting.js",
  "iphone_app/back_button.js",
  "iphone_app/cut_off.js",
  "iphone_app/ai.js",
  "iphone_app/chat.js",
  "iphone_app/care.js",
  "iphone_app/supplies.js",
  "iphone_app/tank.js",
  "iphone_app/blind_test.js",
  "iphone_app/report.js",
  "iphone_app/connect.js",
  "iphone_app/first_recipe.js",
  "iphone_app/made.js",
  "i18n/recipe_editor.js",
  "iphone_app/beans.js",
  "iphone_app/beans_logic.js",
  "iphone_app/taste.js",
  "iphone_app/waters.js",
  "iphone_app/insights.js",
  "iphone_app/rating.js",
  "iphone_app/shared.js",
  "i18n/shared_recipe.js",
  "i18n/chat_lines.js",
  "i18n/dial_in_lines.js",
  "i18n/report_lines.js",
];

// The new phone app's source (#255). Its type check also refuses a key that isn't in the catalog.
const WEB = new URL("../../web/src/", import.meta.url);
const NEW_APP = readdirSync(WEB, { recursive: true })
  .filter((name) => /\.tsx?$/.test(name) && !name.endsWith(".d.ts"))
  .map((name) => [name, readFileSync(new URL(name, WEB), "utf-8")]);

const placeholders = (text) =>
  new Set([...(typeof text === "string" ? text : Object.values(text).join(" ")).matchAll(/\{(\w+)\}/g)].map((m) => m[1]));

test("every word is in both languages, and none is empty", () => {
  assert.deepEqual(LANGUAGES, ["en", "ar"]);
  const english = Object.keys(STRINGS.en).sort();
  const arabic = Object.keys(STRINGS.ar).sort();
  assert.deepEqual(arabic, english, "a key is in one language only");
  for (const language of LANGUAGES) {
    for (const [key, text] of Object.entries(STRINGS[language])) {
      const forms = typeof text === "string" ? [text] : Object.values(text);
      assert.ok(forms.length > 0, `${language} ${key} has no text`);
      for (const form of forms) assert.ok(form.trim(), `${language} ${key} is empty`);
      if (typeof text === "object") assert.ok("other" in text, `${language} ${key} has no other form`);
    }
  }
});

test("each word fills the same blanks in both languages", () => {
  for (const key of Object.keys(STRINGS.en)) {
    assert.deepEqual(placeholders(STRINGS.ar[key]), placeholders(STRINGS.en[key]), key);
  }
});

test("the Arabic words are Arabic", () => {
  for (const [key, text] of Object.entries(STRINGS.ar)) {
    if (key === "language.switch") continue; // the switch names English, in English
    const forms = typeof text === "string" ? [text] : Object.values(text);
    for (const form of forms) assert.match(form, /[\u0600-\u06ff]/, key);
  }
});

test("every word a page or a script asks for is in the catalog", () => {
  for (const page of PAGES) {
    const html = read(page);
    const keys = [...html.matchAll(/data-i18n(?:-label)?="([^"]+)"/g)].map((m) => m[1]);
    assert.ok(keys.length > 10, `${page} marks its words`);
    for (const key of keys) assert.ok(key in STRINGS.en && key in STRINGS.ar, `${page}: ${key}`);
  }
  for (const script of SCRIPTS) {
    const code = read(script);
    for (const match of code.matchAll(/\b(?:t|hubText)\(\s*[\w.]+,\s*"([^"]+)"/g)) {
      assert.ok(match[1] in STRINGS.en, `${script}: ${match[1]}`);
    }
  }
});

test("every word the new phone app asks for is in the catalog, and it has none of its own", () => {
  let asked = 0;
  for (const [name, code] of NEW_APP) {
    for (const [, key] of code.matchAll(/\bt\(\s*"([^"]+)"/g)) {
      asked += 1;
      assert.ok(key in STRINGS.en && key in STRINGS.ar, `${name}: ${key}`);
    }
    if (!name.endsWith(".tsx")) continue;
    // Words written straight into the markup: between two tags, or in a label.
    assert.doesNotMatch(code, /<\/?\w[^<>{}=]*>\s*[A-Za-z\u0600-\u06ff][^<>{}();=]*<\//, name);
    assert.doesNotMatch(code, /\b(aria-label|title|placeholder|alt|note)="[^"]/, name);
  }
  assert.ok(asked > 15, "the app takes its words with t()");
  for (const tab of ["brew", "recipes", "gahwaji", "cups", "machine"]) assert.ok(`tab.${tab}` in STRINGS.ar);
});

test("no script writes words of its own onto the page", () => {
  for (const script of SCRIPTS) {
    const code = read(script);
    assert.doesNotMatch(code, /textContent\s*=\s*["'`][A-Za-z]/, script);
    assert.doesNotMatch(code, /(title|message|text):\s*["'`][A-Z]/, script);
  }
});

test("Arabic runs right to left, English left to right", () => {
  assert.equal(direction("ar"), "rtl");
  assert.equal(direction("en"), "ltr");
  assert.equal(direction("fr"), "ltr");
  assert.equal(pickLanguage("ar"), "ar");
  assert.equal(pickLanguage(undefined), "en");
  assert.equal(otherLanguage("en"), "ar");
  assert.equal(otherLanguage("ar"), "en");
});

test("putting a page in Arabic sets its direction and every marked word", () => {
  const marked = [{ dataset: { i18n: "pi.brew" }, textContent: "Brew" }];
  const labelled = [{ dataset: { i18nLabel: "pi.recipes_label" }, setAttribute(name, value) { this[name] = value; } }];
  const doc = {
    documentElement: { lang: "en", dir: "ltr" },
    title: "Finjan",
    querySelectorAll: (selector) => (selector === "[data-i18n]" ? marked : labelled),
  };
  assert.equal(applyLanguage(doc, "ar"), "ar");
  assert.deepEqual(doc.documentElement, { lang: "ar", dir: "rtl" });
  assert.equal(doc.title, "فنجان");
  assert.equal(marked[0].textContent, "حضّر");
  assert.equal(labelled[0]["aria-label"], "الوصفات المتزامنة");
  applyLanguage(doc, "en");
  assert.deepEqual(doc.documentElement, { lang: "en", dir: "ltr" });
  assert.equal(marked[0].textContent, "Brew");
});

test("numbers, weights and times keep Western digits in both languages", () => {
  assert.equal(formatGrams(241.46, "en"), "241.5 g");
  assert.equal(formatGrams(241.46, "ar"), "241.5 غ");
  assert.equal(formatMl(250, "ar"), "250 مل");
  assert.equal(formatSeconds(185), "3:05");
  assert.equal(formatDay("2026-12-27T07:00:00Z", "en"), "27 Dec 2026");
  const day = formatDay("2026-12-27T07:00:00Z", "ar");
  assert.match(day, /27/);
  assert.match(day, /2026/);
  assert.doesNotMatch(day, /[\u0660-\u0669]/, "no Eastern Arabic digits");
  assert.equal(t("ar", "busy.waiting", { count: 3 }), "الآلة مشغولة. في الانتظار: 3.");
  assert.equal(t("en", "busy.waiting", { count: 1 }), "The machine is busy. 1 more brew is waiting.");
  assert.equal(t("en", "busy.waiting", { count: 2 }), "The machine is busy. 2 more brews are waiting.");
});

test("a word Finjan doesn't have fails loudly", () => {
  assert.throws(() => t("ar", "no.such.word"), /No ar text for no\.such\.word/);
});

test("the hub's own words show in English, Finjan's Arabic in Arabic", () => {
  assert.equal(hubText("en", "hub.low_water", "Fill the tank."), "Fill the tank.");
  assert.equal(hubText("ar", "hub.low_water", "Fill the tank."), STRINGS.ar["hub.low_water"]);
  assert.equal(hubText("en", "hub.low_water", null), STRINGS.en["hub.low_water"]);
  // A code Finjan has no words for still says something plain.
  assert.equal(hubText("ar", "hub.brand_new_code", "New."), STRINGS.ar["view.error"]);
});

// --- Every view in Arabic --------------------------------------------------

// Names and versions that stay as they are written, in both languages.
const NAMES = /xBloom|Tailscale|Omni|xPod|Pi|V\d[\w.]*|UTC/g;
const noEnglish = (text, what) => {
  const left = String(text).replace(NAMES, "");
  assert.doesNotMatch(left, /[A-Za-z]/, `${what}: ${text}`);
};
const checkView = (view, what) => {
  noEnglish(view.title, `${what} title`);
  noEnglish(view.message, `${what} message`);
  if (view.warning) noEnglish(view.warning, `${what} warning`);
};

const brew = (fields) => ({
  status: "finished",
  failure: null,
  message: "The hub's English words.",
  machine_reasons: [],
  water_needed_ml: null,
  grams: 240,
  seconds: 200,
  firmware: "V11.0",
  firmware_warning: "The machine runs firmware V11.0, but Finjan was tested on V12.0D.500.",
  ...fields,
});

const FAILURES = [
  "no_local_copy", "not_brewable", "limits", "not_ready", "machine_unavailable", "machine_held",
  "not_on_standby", "low_water", "low_water_warning", "machine_busy", "machine_refused", "no_reply",
  "recipe_not_supported", "machine_error", "link_lost", "driver_error", "stop_failed",
];

test("every brew the Pi can show reads in Arabic", () => {
  for (const status of ["requested", "started", "finished", "stopped", "interrupted"]) {
    const shown = pi.brewView(brew({ status }), "ar");
    checkView(shown, status);
    for (const line of shown.lines) noEnglish(line, `${status} line`);
  }
  checkView(pi.brewView(brew({ status: "stopped", stop_reason: "whole_beans" }), "ar"), "whole beans");
  for (const failure of FAILURES) {
    const shown = pi.brewView(brew({ status: "failed", failure, water_needed_ml: 300 }), "ar");
    checkView(shown, failure);
  }
  const low = pi.brewView(brew({ status: "failed", failure: "low_water", water_needed_ml: 300 }), "ar");
  assert.match(low.message, /300 مل/);
  const warned = pi.brewView(brew({ status: "failed", failure: "low_water_warning", water_needed_ml: 520 }), "ar");
  assert.match(warned.message, /520 مل/);
  assert.equal(warned.brewAnyway, true);
  const finished = pi.brewView(brew({ grams: 241.46, seconds: 185 }), "ar");
  assert.deepEqual(finished.lines, ["في الكوب: 241 مل", "الوقت: 3:05"]);
});

test("every request, error and status line on the Pi reads in Arabic", () => {
  const request = (fields) => ({ request_id: 1, status: "running", position: 0, message: "English.", brew: null, ...fields });
  for (const shown of [
    pi.requestView(request({ status: "waiting", position: 1 }), "ar"),
    pi.requestView(request({ status: "waiting", position: 3 }), "ar"),
    pi.requestView(request({ ready_check_answer_by: "2026-12-27T08:00:00Z" }), "ar"),
    pi.requestView(request({}), "ar"),
    pi.requestView(request({ status: "cancelled" }), "ar"),
    pi.requestView(request({ status: "not_started" }), "ar"),
    pi.requestView(request({ status: "done" }), "ar"),
    pi.unreachableView("ar"),
    pi.errorView(500, null, "ar"),
  ]) {
    checkView(shown, shown.kind);
  }
  for (const code of [
    "not_on_standby", "machine_held", "low_water", "low_water_warning", "machine_busy", "machine_unavailable",
    "machine_no_reply", "machine_refused", "recipe_not_found", "recipe_not_brewable",
    "recipe_outside_limits", "recipe_not_supported", "not_ready", "ready_check_not_asked",
    "sync_failed", "internal_error", "brand_new_code",
  ]) {
    const shown = pi.errorView(409, { error: { code, message: "English.", details: ["Grind: too fine"] } }, "ar");
    checkView(shown, code);
    // The hub's detail lines stay as the hub wrote them.
    assert.deepEqual(shown.lines, ["Grind: too fine"]);
  }
  noEnglish(pi.busyView({ busy: false }, { busy: false, waiting: [] }, "ar").text, "free");
  noEnglish(pi.busyView({ busy: true }, { busy: true, waiting: [] }, "ar").text, "busy");
  noEnglish(pi.busyView({ busy: true }, { busy: true, waiting: [1, 2] }, "ar").text, "waiting");
  for (const dripper of ["omni", "other", "xpod", "tea", "new"]) noEnglish(pi.dripperLabel(dripper, "ar"), dripper);
  // The idle screen (#37): its day, the next brew and the beans left.
  const now = new Date(2026, 11, 27, 21, 30);
  noEnglish(pi.formatToday(now, "ar"), "today");
  noEnglish(pi.nextBrewLine({ next_brew: null }, now, "ar"), "nothing scheduled");
  for (const days of [0, 1, 3, 10]) {
    const at = new Date(2026, 11, 27 + days, 22).toISOString();
    const next = { at, profile_id: "hakim", profile_name: "حكيم", recipe_id: "r-1", recipe_name: "قهوة" };
    noEnglish(pi.nextBrewLine({ next_brew: next }, now, "ar"), `next brew in ${days} days`);
  }
  // A cup's estimates (#57): the same on both screens, but a guest isn't told the cost.
  const cup = { status: "finished", profile: "hakim", estimated_caffeine_mg: 135, estimated_cost: 3.9 };
  const said = ["Estimated caffeine: 135 mg", "Estimated cost: 3.90"];
  assert.deepEqual(pi.brewView(cup, "en").lines, said);
  assert.deepEqual(phone.brewView(cup, "en").lines, said);
  assert.deepEqual(pi.brewView({ ...cup, profile: "guest" }, "en").lines, said.slice(0, 1));
  assert.deepEqual(pi.brewView({ ...cup, estimated_caffeine_mg: null, estimated_cost: null }, "en").lines, []);
  for (const line of pi.brewView(cup, "ar").lines) noEnglish(line, "estimate");
  // Where a bag stands in its resting range (#52), on the Pi and the iPhone.
  for (const status of ["resting", "ready", "past", "unknown"]) {
    const bag = { status, roast_date: "2026-12-20", ready_from: "2026-12-27", ready_until: "2027-01-19" };
    noEnglish(bagStatus(bag, "ar"), status);
  }
  noEnglish(bagStatus({ status: "unknown", roast_date: null }, "ar"), "no roast date");
  for (const low of [false, true]) noEnglish(pi.beansLine({ beans: { grams: 40, low } }, "ar").text, "beans");
});

test("every iPhone view reads in Arabic", () => {
  const mine = {
    phone: { id: 3, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z" },
    profile: { id: "hakim", name: "حكيم", language: "ar" },
  };
  noEnglish(phone.hello(mine, "ar"), "hello");
  noEnglish(phone.phoneNote(mine, "ar"), "phone note");
  for (const machine of [null, { connected: false }, { connected: true, busy: true }, { connected: true, busy: false }]) {
    noEnglish(phone.machineLine(machine, "ar"), "machine line");
  }
  checkView(phone.unreachableView("ar"), "unreachable");
  checkView(phone.problemView(403, { error: { code: "not_over_tailscale", message: "English." } }, "ar"), "tailscale");
  checkView(phone.problemView(500, { error: { code: "internal_error", message: "English." } }, "ar"), "internal");
  checkView(phone.problemView(502, null, "ar"), "no body");
  noEnglish(phone.errorMessage({ code: "sign_in_code_wrong", message: "English." }, "ar"), "wrong code");
  // Brew my usual (#34): the home, the brew request, its errors and its result.
  const usual = { id: "r-1", name: "قهوة", brewable: true, not_brewable_reason: null };
  for (const shown of [phone.usualView({ usual }, "ar"), phone.usualView({ usual: null }, "ar")]) {
    noEnglish(shown.name, "usual name");
    noEnglish(shown.note, "usual note");
  }
  const request = (fields) => ({ request_id: 1, status: "running", position: 0, message: "English.", brew: null, ...fields });
  for (const shown of [
    phone.requestView(request({ status: "waiting", position: 1 }), "ar"),
    phone.requestView(request({ status: "waiting", position: 3 }), "ar"),
    phone.requestView(request({ ready_check_answer_by: "2026-12-27T08:00:00Z" }), "ar"),
    phone.requestView(request({}), "ar"),
    phone.requestView(request({ status: "cancelled" }), "ar"),
    phone.requestView(request({ status: "not_started" }), "ar"),
    phone.requestView(request({ status: "done", brew: brew({}) }), "ar"),
    phone.brewUnreachableView("ar"),
    phone.brewErrorView(500, null, "ar"),
  ]) {
    checkView(shown, `phone ${shown.kind}`);
    for (const line of shown.lines) noEnglish(line, `phone ${shown.kind} line`);
  }
  for (const failure of FAILURES) {
    checkView(phone.brewView(brew({ status: "failed", failure, water_needed_ml: 300 }), "ar"), `phone ${failure}`);
  }
  for (const code of ["no_usual", "not_ready", "low_water", "low_water_warning", "machine_unavailable", "ready_check_not_asked", "brand_new_code"]) {
    checkView(phone.brewErrorView(409, { error: { code, message: "English.", details: [] } }, "ar"), `phone ${code}`);
  }
});

test("a phone starts in its own language, then follows its profile", () => {
  assert.equal(phone.phoneLanguage(["ar-AE", "en-US"]), "ar");
  assert.equal(phone.phoneLanguage(["en-GB"]), "en");
  assert.equal(phone.phoneLanguage(["fr-FR"]), "en");
  assert.equal(phone.phoneLanguage(undefined), "en");
  assert.equal(phone.profileLanguage({ profile: { language: "ar" } }), "ar");
  assert.equal(phone.profileLanguage({ profile: {} }, "ar"), "ar");
});

test("the queue names the guest as Guest in each language, and anyone else by name (#33)", () => {
  assert.equal(queueName({ name: "Guest", guest: true }, "en"), "Guest");
  assert.equal(queueName({ name: "Guest", guest: true }, "ar"), "ضيف");
  assert.equal(queueName({ name: "Hakim", guest: false }, "ar"), "Hakim");
  assert.equal(queueName(null), null);
  assert.equal(queueLine({ busy: true, running: null, waiting: [] }), null);
  // Every word of the line is Arabic, apart from the guest's: none here.
  const line = queueLine(
    { busy: true, running: { who: { name: "Guest", guest: true } }, waiting: [] },
    "ar",
  );
  noEnglish(line, "queue line");
});
