// Tests for the weekly report on the iPhone (#96), with a fake page and hub. All values are fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { reportLines } from "../../src/finjan/api/i18n/report_lines.js";
import { showReport } from "../../src/finjan/api/iphone_app/report.js";

const WEEK = {
  first_day: "2026-12-21",
  last_day: "2026-12-27",
  cups: 5,
  rating: 4.3,
  rated_cups: 3,
  by_recipe: [
    { name: "Big cup", cups: 2, rating: null },
    { name: "House omni", cups: 2, rating: 4.5 },
    { name: "Tea", cups: 1, rating: 5 },
  ],
  by_bean: [{ name: "Guji", cups: 4, rating: 4 }, { name: null, cups: 1, rating: null }],
  estimated_caffeine_mg: 405,
  caffeine_cups: 5,
  estimated_cost: null,
  cost_cups: 0,
};

test("the report gives cups, favourite, beans, rating and caffeine", () => {
  assert.deepEqual(reportLines(WEEK, "en"), [
    "You had 5 cups.",
    "Favourite recipe: House omni, 2 cups · Rated 4.5",
    "Beans: Guji, 4 cups · Rated 4",
    "Average rating: 4.3 of 5, from 3 cups",
    "Estimated caffeine: 405 mg",
  ]);
  assert.equal(reportLines(WEEK, "ar").length, 5);
  assert.ok(reportLines({ ...WEEK, rating: null, rated_cups: 0 }, "en").includes("You rated no cups."));
  assert.deepEqual(reportLines({ ...WEEK, cups: 0, by_recipe: [], by_bean: [] }, "en"), ["No coffee last week."]);
});

function screen(call) {
  globalThis.document = { createElement: () => ({}) };
  const elements = {};
  const $ = (id) => (elements[id] ??= { children: [], replaceChildren(...nodes) { this.children = nodes; } });
  return { $, report: showReport({ call, $, lang: () => "en" }) };
}

test("it opens on this person's last week, and says so when the hub is away", async () => {
  const paths = [];
  const { $, report } = screen(async (path) => (paths.push(path), { ok: true, data: WEEK }));
  await report.open("brother");
  assert.deepEqual(paths, ["/profiles/brother/insights?period=last_week"]);
  assert.equal($("report-days").textContent, "Last week, 21 Dec 2026 to 27 Dec 2026");
  assert.equal($("report-lines").children.length, 5);
  const away = screen(async () => {
    throw new Error("no hub");
  });
  await away.report.open("brother");
  assert.equal(away.$("report-message").hidden, false);
  assert.equal(away.$("report-lines").children.length, 0);
});

test("a slow answer for another person is dropped", async () => {
  const waiting = [];
  const { $, report } = screen(() => new Promise((resolve) => waiting.push(resolve)));
  const first = report.open("hakim");
  const second = report.open("brother");
  waiting[1]({ ok: true, data: { ...WEEK, cups: 0 } });
  waiting[0]({ ok: true, data: WEEK });
  await Promise.all([first, second]);
  assert.deepEqual($("report-lines").children.map((line) => line.textContent), ["No coffee last week."]);
});
