// The last column of the recipe list, which follows the order chosen (#253).
import assert from "node:assert/strict";
import { test } from "node:test";

import { columnTitle, columnValue, dayUsed } from "../../src/finjan/api/i18n/recipe_column.js";

const TODAY = "2027-01-01"; // a Friday
const used = { brews: 19, last_brewed_on: "2026-12-31", rating: 4.6 };
const fresh = { brews: 0, last_brewed_on: null, rating: null };

test("the column follows the order", () => {
  const shown = (sort) => [columnTitle(sort), columnValue(used, sort, TODAY), columnValue(fresh, sort, TODAY)];
  assert.deepEqual(shown("most_used"), ["Times used", "19×", "0×"]);
  assert.deepEqual(shown("recent"), ["Last used", "Yesterday", "Not yet"]);
  for (const sort of ["name", "favourite", "rating"]) assert.deepEqual(shown(sort), ["Rating", "4.6", "–"]);
  assert.equal(columnValue({ ...used, rating: 4 }, "rating", TODAY), "4.0");
});

test("the days read as today, yesterday, a weekday for the last week, then a date", () => {
  const days = ["2027-01-01", "2026-12-31", "2026-12-30", "2026-12-26", "2026-12-25", "2026-12-20"];
  assert.deepEqual(days.map((day) => dayUsed(day, TODAY)),
    ["Today", "Yesterday", "Wednesday", "Saturday", "25 Dec", "20 Dec"]);
  assert.deepEqual(days.map((day) => dayUsed(day, TODAY, "ar")),
    ["اليوم", "أمس", "الأربعاء", "السبت", "25 ديسمبر", "20 ديسمبر"]);
});

test("a day ahead of the hub's, from a clock put right, is today", () => {
  assert.equal(dayUsed("2027-01-02", TODAY), "Today");
});

test("in Arabic, the other words are Arabic too", () => {
  assert.equal(columnTitle("recent", "ar"), "آخر استخدام");
  assert.equal(columnValue(fresh, "recent", TODAY, "ar"), "ليس بعد");
});
