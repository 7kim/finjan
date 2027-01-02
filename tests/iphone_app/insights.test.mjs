// Tests for a person's own coffee on the iPhone (#56), with a fake page and hub. All values are fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import { cupsLine } from "../../src/finjan/api/i18n/report_lines.js";
import { showInsights } from "../../src/finjan/api/iphone_app/insights.js";

const WEEK = {
  period: "week",
  first_day: "2026-12-24",
  last_day: "2026-12-30",
  cups: 3,
  by_recipe: [{ name: "House omni", cups: 3, rating: 4.5 }],
  by_bean: [{ name: "Guji", cups: 2, rating: null }, { name: null, cups: 1, rating: null }],
  waters: [{ id: 2, name: "Bottled" }],
  estimated_caffeine_mg: 405,
  caffeine_cups: 3,
  estimated_cost: 7.8,
  cost_cups: 2,
};

function panel(answer) {
  const element = () => ({
    children: [],
    attributes: {},
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
    setAttribute(name, value) {
      this.attributes[name] = value;
    },
    addEventListener(_kind, listener) {
      this.onclick = listener;
    },
  });
  globalThis.document = { createElement: element };
  const elements = {};
  const $ = (id) => (elements[id] ??= element());
  const paths = [];
  const call = (path) => {
    paths.push(path);
    return answer(path);
  };
  return { $, paths, shown: showInsights({ call, $, profileId: "brother", lang: () => "en" }) };
}

const words = (list) => list.children.map((item) => item.children.map((node) => node.textContent));
const taken = (data) => ({ ok: true, data });

test("cups read in words, with the rating only when there is one", () => {
  assert.equal(cupsLine({ cups: 1, rating: null }, "en"), "1 cup");
  assert.equal(cupsLine({ cups: 3, rating: 4.5 }, "en"), "3 cups · Rated 4.5");
  assert.equal(cupsLine({ cups: 2, rating: null }, "ar"), "كوبان");
  assert.equal(cupsLine({ cups: 5, rating: null }, "ar"), "5 أكواب");
});

test("the panel opens on this person's week, by recipe and by bean", async () => {
  const { $, paths, shown } = panel(async () => taken(WEEK));
  await shown.loaded;
  assert.deepEqual(paths, ["/profiles/brother/insights?period=week"]);
  assert.equal($("insights-total").textContent, "3 cups, 24 Dec 2026 to 30 Dec 2026");
  assert.deepEqual(words($("insights-recipes")), [["House omni", "3 cups · Rated 4.5"]]);
  assert.deepEqual(words($("insights-beans")), [["Guji", "2 cups"], ["No bag noted", "1 cup"]]);
});

test("a period and a water are asked for together", async () => {
  const { $, paths, shown } = panel(async () => taken(WEEK));
  await shown.loaded;
  $("insights-water").value = "2";
  await $("insights-water").onchange();
  await $("insights-periods").children[2].onclick();
  assert.equal(paths.at(-1), "/profiles/brother/insights?period=three_months&water_id=2");
  assert.equal($("insights-periods").children[2].attributes["aria-pressed"], "true");
  assert.equal($("insights-water").value, "2");
});

test("a slow answer for another period is dropped", async () => {
  const waiting = [];
  const { $, shown } = panel(() => new Promise((resolve) => waiting.push(resolve)));
  const month = $("insights-periods").children[1].onclick();
  assert.equal($("insights-found").hidden, true);
  waiting[1](taken({ ...WEEK, cups: 9 }));
  await month;
  waiting[0](taken(WEEK));
  await shown.loaded;
  assert.match($("insights-total").textContent, /^9 cups/);
});

test("no cups, a hub away and the guest each show plainly", async () => {
  const none = panel(async () => taken({ ...WEEK, cups: 0, by_recipe: [], by_bean: [] }));
  await none.shown.loaded;
  assert.match(none.$("insights-total").textContent, /^0 cups/);
  assert.equal(none.$("insights-groups").hidden, true);
  const away = panel(async () => {
    throw new Error("no hub");
  });
  await away.shown.loaded;
  assert.equal(away.$("insights-message").hidden, false);
  assert.equal(away.$("insights-found").hidden, true);
  const guest = panel(async () => ({ ok: false, data: { error: { code: "profile_keeps_nothing" } } }));
  await guest.shown.loaded;
  assert.equal(guest.$("insights-panel").hidden, true);
});

test("the period's totals are estimates, and say when they leave cups out", async () => {
  const lines = async (data) => {
    const { $, shown } = panel(async () => taken({ ...WEEK, ...data }));
    await shown.loaded;
    return $("insights-estimates").children.map((item) => item.textContent);
  };
  assert.deepEqual(await lines({}), [
    "Estimated caffeine: 405 mg",
    "Estimated cost: 7.80 (for 2 of 3 cups)",
  ]);
  assert.deepEqual(await lines({ estimated_cost: null, cost_cups: 0 }), [
    "Estimated caffeine: 405 mg",
    "Estimated cost: unknown, as no bag here has a price",
  ]);
  const none = { cups: 0, estimated_caffeine_mg: null, caffeine_cups: 0, estimated_cost: null, cost_cups: 0 };
  assert.deepEqual(await lines(none), []);
});
