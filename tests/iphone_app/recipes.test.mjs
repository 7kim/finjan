// Tests for the iPhone web app's recipe list (#46): its sorts, its path and its lines.
// Every value is fake.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  RECIPE_SORTS,
  brewCount,
  brewableFirst,
  knownSort,
  recipeLine,
  recipesPath,
  sortKey,
  sortNote,
} from "../../src/finjan/api/iphone_app/recipes.js";

test("the sorts are the hub's, and an unknown kept one falls back to name", () => {
  assert.deepEqual(RECIPE_SORTS, ["name", "favourite", "rating", "recent", "most_used"]);
  assert.equal(knownSort("most_used"), "most_used");
  assert.equal(knownSort("colour"), "name");
  assert.equal(knownSort(undefined), "name");
});

test("the list is always the phone's own profile's, in a sort the hub knows", () => {
  assert.equal(recipesPath("brother", "recent"), "/profiles/brother/recipes?sort=recent");
  assert.equal(recipesPath("hakim", "<script>"), "/profiles/hakim/recipes?sort=name");
  assert.equal(sortKey("hakim"), "finjan.recipeSort.hakim");
});

test("a recipe's line shows what its place in the list comes from", () => {
  const recipe = { dripper: "tea", brewable: true, favourite: false, brews: 2, rating: null };
  assert.equal(recipeLine(recipe, "name"), "Tea");
  assert.equal(recipeLine(recipe, "most_used"), "Tea · Brewed 2 times");
  assert.equal(recipeLine({ ...recipe, favourite: true, brews: 0 }, "recent"),
    "Tea · Favourite · Not brewed yet");
  assert.equal(recipeLine({ ...recipe, rating: 4 }, "rating"), "Tea · Rated 4");
  assert.equal(recipeLine({ ...recipe, brewable: false }, "name"), "Can't brew");
  assert.equal(brewCount(1), "Brewed once");
});

test("brewable recipes come first, each group in the hub's order", () => {
  const hubOrder = [
    { name: "Zed", brewable: true },
    { name: "Odd", brewable: false },
    { name: "Alpha", brewable: true },
  ];
  assert.deepEqual(brewableFirst(hubOrder).map((r) => r.name), ["Zed", "Alpha", "Odd"]);
});

test("in Arabic, each line and the hub's note read in Arabic", () => {
  const recipe = { dripper: "omni", brewable: true, favourite: true, brews: 2, rating: null };
  assert.match(recipeLine(recipe, "most_used", "ar"), /مفضّلة · حُضّرت مرتين$/);
  assert.equal(brewCount(0, "ar"), "لم تُحضَّر بعد");
  const list = { sort: "recent", sort_note: "No brews yet, so this list is in name order." };
  assert.equal(sortNote(list, "en"), "No brews yet, so this list is in name order.");
  assert.equal(sortNote(list, "ar"), "لا توجد تحضيرات بعد، لذلك القائمة مرتّبة حسب الاسم.");
  assert.equal(sortNote({ sort: "name", sort_note: null }, "ar"), null);
});
