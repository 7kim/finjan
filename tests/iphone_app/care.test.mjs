// Tests for machine care on the iPhone (#58), on a fake page with a fake hub. Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showCare } from "../../src/finjan/api/iphone_app/care.js";
import { careLines } from "../../src/finjan/api/i18n/strings.js";

const DESCALE = {
  task: "descale",
  state: "due",
  reminds: true,
  done_on: "2026-09-30",
  next_due: "2026-12-30",
  snoozed_until: null,
  counted: 120,
  count: 300,
  count_unit: "brews",
  interval: 3,
  interval_unit: "months",
};
const BRUSH = {
  task: "brush_grinder",
  state: "unknown",
  reminds: false,
  done_on: null,
  next_due: null,
  snoozed_until: null,
  counted: null,
  count: null,
  count_unit: null,
  interval: 7,
  interval_unit: "days",
};
const taken = { ok: true, data: { tasks: [DESCALE, BRUSH] } };

async function panel(answer = () => taken) {
  const elements = {};
  const element = () => ({
    textContent: "",
    value: "",
    hidden: false,
    children: [],
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
    addEventListener(_kind, listener) {
      this.onclick = listener;
    },
  });
  globalThis.document = { createElement: element };
  const $ = (id) => (elements[id] ??= element());
  const calls = [];
  const views = [];
  const care = showCare({
    call: async (path, options) => {
      if (options) calls.push([path, options.body]);
      return answer(path, options);
    },
    $,
    profileId: "brother",
    lang: () => "en",
    show: (view) => views.push(view),
    home: () => views.push("home"),
    onSaved: () => {},
  });
  await care.loaded;
  const buttons = (row) => $("care-list").children[row].children.filter((node) => node.onclick);
  const tap = (row, text) => buttons(row).find((node) => node.textContent === text).onclick();
  return { $, calls, views, buttons, tap };
}

test("each task says its state, dates and count in words", () => {
  assert.deepEqual(careLines(DESCALE, "en"), [
    "Due now",
    "Last done: 30 Sept 2026",
    "Due since: 30 Dec 2026",
    "Brews counted: 120 of 300",
  ]);
  assert.deepEqual(careLines(BRUSH, "en"), [
    "Not known yet",
    "Last done: unknown",
  ]);
  const brushed = { ...BRUSH, state: "up_to_date", done_on: "2026-12-29" };
  assert.equal(careLines(brushed, "en").at(-1), "Next due: once the grinder has run");
  const snoozed = { ...DESCALE, snoozed_until: "2027-01-02" };
  assert.equal(careLines(snoozed, "en").at(-1), "Reminder is back on 2 Jan 2027");
});

test("only a due task can be snoozed, and one tap marks a task done", async () => {
  const { calls, buttons, tap } = await panel();
  const said = (row) => buttons(row).map((node) => node.textContent);
  assert.deepEqual(said(0), ["Done today", "Remind me in 3 days", "Change the date or how often"]);
  assert.deepEqual(said(1), ["Done today", "Change the date or how often"]);
  await tap(0, "Remind me in 3 days");
  await tap(1, "Done today");
  assert.deepEqual(calls, [
    ["/care/descale/snooze", { days: 3, profile_id: "brother" }],
    ["/care/brush_grinder/done", { profile_id: "brother" }],
  ]);
});

test("the form sends only what changed", async () => {
  const { $, calls, views, tap } = await panel();
  tap(0, "Change the date or how often");
  assert.deepEqual(views, ["care-edit"]);
  assert.equal($("care-field-count").value, "300");
  assert.equal($("care-label-interval").textContent, "Due every (months)");
  $("care-field-interval").value = "1";
  await $("care-save").onclick();
  $("care-field-done_on").value = "";
  assert.deepEqual(calls, [["/care/descale/rule", { interval: 1, profile_id: "brother" }]]);
  assert.deepEqual(views, ["care-edit", "home"]);
});

test("a number that isn't whole is refused before it is sent", async () => {
  const { $, calls, tap } = await panel();
  tap(0, "Change the date or how often");
  $("care-field-count").value = "2.5";
  await $("care-save").onclick();
  assert.equal($("care-error-count").hidden, false);
  assert.deepEqual(calls, []);
});

test("a date the hub refuses says so next to the date, and the form stays", async () => {
  const refused = { ok: false, data: { error: { code: "care_invalid", fields: [{ field: "done_on" }] } } };
  const { $, views, tap } = await panel((_path, options) => (options ? refused : taken));
  tap(0, "Change the date or how often");
  $("care-field-done_on").value = "2999-01-01";
  await $("care-save").onclick();
  assert.equal($("care-error-done_on").textContent, "Pick today or an earlier date.");
  assert.deepEqual(views, ["care-edit"]);
});

test("a task with a supply in stock can take one, or not", async () => {
  const { calls, tap, buttons } = await panel(() => ({
    ok: true,
    data: { tasks: [{ ...DESCALE, uses: "descaler" }, BRUSH] },
  }));
  await tap(0, "Done today, used one: Descaler");
  await tap(0, "Done today");
  assert.deepEqual(calls.map(([, body]) => body), [
    { use_supply: true, profile_id: "brother" },
    { profile_id: "brother" },
  ]);
  assert.ok(!buttons(1).some((node) => node.textContent.includes("used one")));
});
