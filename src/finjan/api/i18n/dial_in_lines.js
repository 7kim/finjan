// A dial-in's cups in words (#93), the same in both phone apps.

import { formatNumber, t } from "./strings.js";

/** One cup in words: its grind, and its rating once it has one. */
export function cupLine(cup, at, lang = "en") {
  const words = { number: at + 1, grind: formatNumber(cup.grind), score: cup.score };
  if (cup.score !== null) return t(lang, "dial_in.cup_rated", words);
  return t(lang, cup.brew_id === null ? "dial_in.cup_next" : "dial_in.cup_unrated", words);
}

/** The recipes a dial-in can start from. The hub says no to one that doesn't grind. */
export function startingRecipes(recipes) {
  return recipes.filter(({ brewable, dripper }) => brewable && ["omni", "other"].includes(dripper));
}
