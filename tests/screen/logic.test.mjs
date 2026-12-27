// Tests for the Pi touchscreen's logic (#20). Run with `node --test tests/screen/`.
// Every answer here has the shape of the hub API's models; every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  READY_ITEMS,
  RECIPE_SORTS,
  allInPlace,
  beansLine,
  brewAnywayAnswer,
  brewCount,
  brewWhen,
  brewView,
  busyView,
  dripperLabel,
  errorView,
  firmwareWarning,
  formatClock,
  formatGrams,
  formatToday,
  formatSeconds,
  isOver,
  knownSort,
  newIdempotencyKey,
  nextBrewLine,
  readyAnswer,
  recipeDetail,
  sortLabel,
  sortNote,
  requestView,
  sortRecipes,
  unreachableView,
} from "../../src/finjan/api/pi_screen/logic.js";

const brew = (fields) => ({
  status: "finished",
  failure: null,
  message: null,
  machine_reasons: [],
  grams: null,
  seconds: null,
  firmware_warning: null,
  ...fields,
});

const request = (fields) => ({
  request_id: 7,
  status: "running",
  position: 0,
  message: null,
  brew: null,
  ...fields,
});

test("a finished brew says so with its weight and time", () => {
  const shown = brewView(brew({ grams: 241.46, seconds: 185 }));
  assert.equal(shown.kind, "finished");
  assert.equal(shown.title, "Finished");
  assert.deepEqual(shown.lines, ["Weight: 241.5 g", "Time: 3:05"]);
  assert.equal(shown.over, true);
});

test("a started brew shows brewing and isn't over", () => {
  const shown = brewView(brew({ status: "started" }));
  assert.equal(shown.kind, "brewing");
  assert.equal(shown.over, false);
});

test("a failed brew shows the hub's message and the machine's reason", () => {
  const shown = brewView(
    brew({
      status: "failed",
      failure: "machine_error",
      message: "The machine stopped the brew: no beans.",
      machine_reasons: ["no_beans"],
    }),
  );
  assert.equal(shown.kind, "failed");
  assert.equal(shown.title, "The machine stopped the brew");
  assert.equal(shown.message, "The machine stopped the brew: no beans.");
  assert.deepEqual(shown.lines, ["The machine's reason: no_beans"]);
});

test("a failure the screen has no title for still shows its message", () => {
  const shown = brewView(brew({ status: "failed", failure: "new_kind", message: "Plain words." }));
  assert.equal(shown.title, "The brew failed");
  assert.equal(shown.message, "Plain words.");
});

test("a brew a restart interrupted shows the hub's message and is over (#40)", () => {
  const message = "Finjan restarted while this brew was running, perhaps after a power cut.";
  const shown = brewView(brew({ status: "interrupted", message }));
  assert.equal(shown.kind, "failed");
  assert.equal(shown.title, "Interrupted");
  assert.equal(shown.message, message);
  assert.equal(shown.over, true);
});

test("a stopped brew shows its message", () => {
  const shown = brewView(brew({ status: "stopped", message: "Stopped at the first pour." }));
  assert.equal(shown.kind, "stopped");
  assert.equal(shown.message, "Stopped at the first pour.");
});

test("the firmware warning travels with the result", () => {
  const shown = brewView(brew({ firmware_warning: "Tested on V12.0D.500." }));
  assert.equal(shown.warning, "Tested on V12.0D.500.");
});

for (const [code, title] of [
  ["not_on_standby", "Go back to the home screen"],
  ["machine_held", "Another device is connected"],
  ["low_water", "Water needed"],
  ["machine_busy", "The machine is busy"],
  ["machine_unavailable", "Can't reach the machine"],
]) {
  test(`a ${code} answer gets its plain title and the hub's message`, () => {
    const message = `The hub's own words for ${code}.`;
    const shown = errorView(409, { error: { code, message, details: ["one line"] } });
    assert.equal(shown.title, title);
    assert.equal(shown.message, message);
    assert.deepEqual(shown.lines, ["one line"]);
    assert.equal(shown.over, true);
    assert.equal(shown.retry, undefined, "a refusal is never retried by itself (NFR-04)");
  });
}

test("the low-water warning offers Brew anyway, with the water the recipe needs (#39)", () => {
  const message = "The water tank reads low, so it has about 270 ml left, and this brew needs 520 ml.";
  const body = { error: { code: "low_water_warning", message, details: [] } };
  const shown = errorView(409, body, "en", { id: "r-1", water_ml: 520 });
  assert.equal(shown.title, "Not enough water?");
  assert.equal(shown.message, message);
  assert.equal(shown.kind, "warning");
  assert.equal(shown.brewAnyway, true);
  assert.equal(shown.retry, undefined, "Brew anyway is a new request, never a retry (NFR-04)");
  const arabic = errorView(409, body, "ar", { id: "r-1", water_ml: 520 });
  assert.match(arabic.message, /520 مل/);
  // Any other refusal offers no Brew anyway.
  const low = errorView(409, { error: { code: "low_water", message: "Fill it.", details: [] } });
  assert.equal(low.brewAnyway, undefined);
});

test("a brew the warning held back reads as a warning from history too (#39)", () => {
  const shown = brewView(
    brew({ status: "failed", failure: "low_water_warning", message: "Tank low.", water_needed_ml: 300 }),
  );
  assert.deepEqual([shown.kind, shown.title, shown.message, shown.brewAnyway], [
    "warning",
    "Not enough water?",
    "Tank low.",
    true,
  ]);
});

test("Brew anyway keeps the ready check answer and adds the go-ahead (#39)", () => {
  const ready = readyAnswer(READY_ITEMS);
  assert.deepEqual(brewAnywayAnswer(ready), { ...ready, brew_on_low_water: true });
  assert.equal(ready.brew_on_low_water, undefined, "the first answer is left as it was");
});

test("an error without the API's shape still says something plain", () => {
  const shown = errorView(500, null);
  assert.equal(shown.title, "Something went wrong");
  assert.match(shown.message, /500/);
});

test("only an unreachable hub offers Try again", () => {
  assert.equal(unreachableView().retry, true);
  assert.equal(unreachableView().over, true);
});

test("a waiting request shows its place and can be cancelled", () => {
  const next = requestView(request({ status: "waiting", position: 1 }));
  assert.equal(next.kind, "waiting");
  assert.match(next.message, /It's next/);
  assert.equal(next.cancellable, true);
  assert.equal(next.over, false);
  const third = requestView(request({ status: "waiting", position: 3 }));
  assert.match(third.message, /number 3 in the queue/);
});

test("a running request follows its brew until it leaves the queue", () => {
  assert.equal(requestView(request({})).kind, "starting");
  const running = requestView(request({ brew: brew({ status: "finished" }) }));
  assert.equal(running.kind, "finished");
  assert.equal(running.over, false, "keep reading until the queue says done");
  const done = requestView(request({ status: "done", brew: brew({}) }));
  assert.equal(done.over, true);
});

test("a request that never ran shows the queue's message", () => {
  const shown = requestView(request({ status: "not_started", message: "Finjan restarted." }));
  assert.equal(shown.kind, "failed");
  assert.equal(shown.message, "Finjan restarted.");
  assert.equal(requestView(request({ status: "cancelled" })).title, "Cancelled");
});

test("isOver is true only once the request has left the queue", () => {
  assert.equal(isOver({ status: "waiting" }), false);
  assert.equal(isOver({ status: "running" }), false);
  for (const status of ["done", "cancelled", "not_started"]) {
    assert.equal(isOver({ status }), true);
  }
});

test("the busy line follows the machine and the queue", () => {
  assert.deepEqual(busyView({ busy: false }, { busy: false, waiting: [] }), {
    busy: false,
    text: "The machine is free.",
  });
  assert.equal(busyView({ busy: true }, { busy: false, waiting: [] }).busy, true);
  assert.equal(busyView({ busy: false }, { busy: true, waiting: [{}] }).text,
    "The machine is busy. 1 more brew is waiting.");
  assert.equal(busyView(null, { busy: true, waiting: [{}, {}] }).text,
    "The machine is busy. 2 more brews are waiting.");
});

test("the firmware warning comes from the machine, or else the newest brew", () => {
  assert.equal(firmwareWarning({ firmware_warning: "machine" }, { firmware_warning: "brew" }), "machine");
  assert.equal(firmwareWarning({ firmware_warning: null }, { firmware_warning: "brew" }), "brew");
  assert.equal(firmwareWarning({ firmware_warning: null }, undefined), null);
});

test("each tap of Brew gets a new key", () => {
  assert.notEqual(newIdempotencyKey(), newIdempotencyKey());
  const fallback = newIdempotencyKey({});
  assert.match(fallback, /^[!-~]{1,128}$/, "a key the API accepts");
  assert.notEqual(fallback, newIdempotencyKey({}));
});

test("recipes list brewable first, then by name", () => {
  const sorted = sortRecipes([
    { name: "Zed", brewable: true },
    { name: "Odd", brewable: false },
    { name: "Alpha", brewable: true },
  ]);
  assert.deepEqual(sorted.map((r) => r.name), ["Alpha", "Zed", "Odd"]);
});

test("any other sort keeps the hub's order, brewable first (#46)", () => {
  const hubOrder = [
    { name: "Zed", brewable: true },
    { name: "Odd", brewable: false },
    { name: "Alpha", brewable: true },
  ];
  assert.deepEqual(sortRecipes(hubOrder, "most_used").map((r) => r.name), ["Zed", "Alpha", "Odd"]);
  assert.deepEqual(sortRecipes(hubOrder, "name").map((r) => r.name), ["Alpha", "Zed", "Odd"]);
});

test("the sorts are the hub's, and an unknown kept one falls back to name", () => {
  assert.deepEqual(RECIPE_SORTS, ["name", "favourite", "rating", "recent", "most_used"]);
  assert.equal(sortLabel("most_used"), "Most used");
  assert.equal(sortLabel("most_used", "ar"), "الأكثر استخدامًا");
  assert.equal(sortNote({ sort: "favourite", sort_note: "No favourites yet." }), "No favourites yet.");
  assert.equal(sortNote({ sort: "favourite", sort_note: "No favourites yet." }, "ar"),
    "لا توجد وصفات مفضّلة بعد، لذلك القائمة مرتّبة حسب الاسم.");
  assert.equal(sortNote({ sort: "favourite", sort_note: null }), null);
  assert.equal(knownSort("recent"), "recent");
  assert.equal(knownSort("colour"), "name");
  assert.equal(knownSort(null), "name");
});

test("a recipe's line shows what its place in the list comes from", () => {
  const recipe = { dripper: "omni", brewable: true, favourite: true, brews: 1, rating: null };
  assert.equal(recipeDetail(recipe), "Omni dripper · Favourite");
  assert.equal(recipeDetail(recipe, "most_used"), "Omni dripper · Favourite · Brewed once");
  assert.equal(recipeDetail({ ...recipe, favourite: false, brews: 0 }, "recent"),
    "Omni dripper · Not brewed yet");
  assert.equal(recipeDetail({ ...recipe, rating: 4.5 }, "rating"),
    "Omni dripper · Favourite · Rated 4.5");
  assert.equal(recipeDetail({ ...recipe, brewable: false }), "Can't brew: tap to see why");
  assert.equal(brewCount(7), "Brewed 7 times");
});

test("small formatting helpers", () => {
  assert.equal(formatSeconds(59.6), "1:00");
  assert.equal(formatSeconds(-3), "0:00");
  assert.equal(formatGrams(15), "15 g");
  assert.equal(dripperLabel("omni"), "Omni dripper");
  assert.equal(dripperLabel("cup type 9"), "Unknown cup type");
});

test("the ready check asks about beans, filter, water and cup, in that order", () => {
  assert.deepEqual(READY_ITEMS, ["beans", "filter", "water", "cup"]);
  assert.equal(allInPlace(["cup", "water", "filter", "beans"]), true);
  assert.equal(allInPlace(["beans", "filter", "water"]), false);
});

test("the ready answer is always said by a person, and an override is for one brew", () => {
  assert.deepEqual(readyAnswer(["cup", "beans"]), { said_by: "person", in_place: ["beans", "cup"] });
  assert.deepEqual(readyAnswer([], true), { said_by: "person", in_place: [], override: true });
});

test("a running request that asks its ready check shows the check, not Starting", () => {
  const shown = requestView({
    status: "running",
    position: 0,
    brew: null,
    message: null,
    ready_check_answer_by: "2026-12-27T08:05:00Z",
  });
  assert.equal(shown.asking, true);
  assert.equal(shown.over, false);
  assert.equal(shown.title, "Your turn: ready check");
  assert.equal(requestView({ status: "running", position: 0, brew: null }).asking, undefined);
});

// --- Who is brewing and each place in the queue (#33) -----------------------

const who = (profile, name, guest = false) => ({ profile, name, guest });

test("the busy line names whose brew is running and each waiting request's place", () => {
  const queue = {
    busy: true,
    running: { position: 0, who: who("hakim", "Hakim") },
    waiting: [
      { position: 1, who: who("brother", "Omar") },
      { position: 2, who: who("guest", "Guest", true) },
    ],
  };
  assert.deepEqual(busyView({ busy: true }, queue), {
    busy: true,
    text: "The machine is brewing for Hakim. Waiting: 1. Omar, 2. Guest.",
  });
  assert.equal(busyView({ busy: true }, queue, "ar").text,
    "الآلة تحضّر الآن لـ Hakim. في الانتظار: الدور 1: Omar، الدور 2: ضيف.");
  assert.equal(busyView(null, { ...queue, waiting: [] }).text, "The machine is brewing for Hakim.");
  const guest = { busy: true, running: { position: 0, who: who("guest", "Guest", true) }, waiting: [] };
  assert.equal(busyView(null, guest).text, "The machine is brewing for Guest.");
  assert.equal(busyView(null, guest, "ar").text, "الآلة تحضّر الآن لـ ضيف.");
});

test("a waiting request on the Pi says whose brew is running now", () => {
  const waiting = request({ status: "waiting", position: 1, brewing_now: who("brother", "Omar") });
  assert.deepEqual(requestView(waiting).lines, ["The machine is brewing for Omar."]);
  assert.deepEqual(requestView(request({ status: "waiting", position: 1 })).lines, []);
});

// --- The idle screen (#37, FR-05) ----------------------------------------------

/** A local time on this machine's clock, `days` from 27 Dec 2026 (a Sunday). */
const local = (days, hours, minutes = 0) => new Date(2026, 11, 27 + days, hours, minutes);

test("the clock is 24 hours with two digits, the same in both languages", () => {
  assert.equal(formatClock(local(0, 7, 5)), "07:05");
  assert.equal(formatClock(local(0, 23, 59)), "23:59");
  assert.equal(formatClock(local(0, 0, 0)), "00:00");
});

test("the day under the clock has its weekday, in Western digits in Arabic too", () => {
  assert.equal(formatToday(local(0, 9), "en"), "Sunday 27 December");
  const arabic = formatToday(local(0, 9), "ar");
  assert.match(arabic, /الأحد/);
  assert.match(arabic, /27/);
  assert.doesNotMatch(arabic, /[\u0660-\u0669]/);
});

test("the next brew says today, tomorrow, a weekday or a date", () => {
  const now = local(0, 21, 30);
  assert.equal(brewWhen(local(0, 22), now, "en"), "Today at 22:00");
  assert.equal(brewWhen(local(1, 7), now, "en"), "Tomorrow at 07:00");
  assert.equal(brewWhen(local(3, 7), now, "en"), "Wednesday at 07:00");
  assert.equal(brewWhen(local(10, 7), now, "en"), "6 Jan at 07:00");
  assert.equal(brewWhen(local(1, 7), now, "ar"), "غدًا الساعة 07:00");
  // Just after midnight, a 7:00 brew is today's.
  assert.equal(brewWhen(local(1, 7), local(1, 0, 10), "en"), "Today at 07:00");
});

test("the next brew line says nothing is scheduled until the schedule has one", () => {
  const now = local(0, 21, 30);
  assert.equal(nextBrewLine(null, now, "en"), "Nothing scheduled");
  assert.equal(nextBrewLine({ next_brew: null, beans: null }, now, "en"), "Nothing scheduled");
  assert.equal(nextBrewLine({ next_brew: null, beans: null }, now, "ar"), "لا يوجد تحضير مجدول");
  const next = {
    at: local(1, 7).toISOString(),
    profile_id: "brother",
    profile_name: "Brother",
    recipe_id: "b-1",
    recipe_name: "Brother's V60",
  };
  assert.equal(nextBrewLine({ next_brew: next, beans: null }, now, "en"), "Tomorrow at 07:00 · Brother's V60 for Brother");
});

test("the beans are left out until the hub counts them, and never show below zero", () => {
  assert.equal(beansLine(null, "en"), null);
  assert.equal(beansLine({ next_brew: null, beans: null }, "en"), null);
  assert.deepEqual(beansLine({ beans: { grams: 182.46, low: false } }, "en"), { text: "182.5 g", low: false });
  assert.deepEqual(beansLine({ beans: { grams: -2, low: true } }, "en"), { text: "0 g, running low", low: true });
  assert.deepEqual(beansLine({ beans: { grams: 40, low: true } }, "ar"), { text: "40 غ، أوشكت على النفاد", low: true });
});
