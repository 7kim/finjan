// The figures at the end of a recipe's line, the same on the Pi and the iPhone (#253): the
// water, then a last column that follows the order chosen.

import { formatMl, pickLanguage, t } from "./strings.js";

// Western digits in both languages, as everywhere on Finjan's screens (decision 0029).
const LOCALES = { en: "en-GB", ar: "ar-AE-u-nu-latn" };
const DASH = "–";
const DAY_MS = 86400000;

/** The last column's heading for an order: Times used, Last used, or Rating for the others. */
export function columnTitle(sort, lang = "en") {
  const key = sort === "most_used" || sort === "recent" ? sort : "rating";
  return t(lang, `recipe.column.${key}`);
}

/**
 * The day a recipe was last used, in words: Today, Yesterday, a weekday for the last week, or
 * else its date, such as 20 Dec. Both are the hub's dates (2026-12-20), so the day changes at
 * midnight where the Pi is, wherever this screen is.
 */
export function dayUsed(day, today, lang = "en") {
  const then = new Date(`${day}T00:00:00Z`);
  const days = Math.round((new Date(`${today}T00:00:00Z`) - then) / DAY_MS);
  if (days <= 0) return t(lang, "recipe.today");
  if (days === 1) return t(lang, "recipe.yesterday");
  // The same weekday a week ago would read as today's, so it gets its date.
  const form = days < 7 ? { weekday: "long" } : { day: "numeric", month: "short" };
  return then.toLocaleDateString(LOCALES[pickLanguage(lang)], { ...form, timeZone: "UTC" });
}

/** What the last column says about one recipe. ``today`` is the list's own. */
export function columnValue(recipe, sort, today, lang = "en") {
  if (sort === "most_used") return `${recipe.brews}×`;
  if (sort === "recent") {
    return recipe.last_brewed_on ? dayUsed(recipe.last_brewed_on, today, lang) : t(lang, "recipe.not_yet");
  }
  return typeof recipe.rating === "number" ? recipe.rating.toFixed(1) : DASH;
}

/** The two figures for a recipe's line: its water, then the last column. */
export function figures(recipe, sort, today, lang = "en") {
  const water = typeof recipe.water_ml === "number" ? formatMl(recipe.water_ml, lang) : DASH;
  return [
    ["water", water],
    ["last", columnValue(recipe, sort, today, lang)],
  ].map(([name, text]) => {
    const figure = document.createElement("span");
    figure.className = `figure ${name}`;
    figure.dir = "auto"; // 19× keeps its order beside Arabic
    figure.textContent = text;
    return figure;
  });
}
