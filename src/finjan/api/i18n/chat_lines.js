// What Gahwaji's chat and its cards say (#69, #71), the same in both phone apps.

import { recipeLines } from "./recipe_lines.js";
import { formatGrams, formatNumber, plainDay, queueLine, t } from "./strings.js";

const MOST_TURNS = 21; // the hub takes no more, and the first is always the person's
const MOST_TEXT = 19000; // the hub takes 20,000, and a card's note goes with it

/** What to say for each error the chat can get. Any other is "the hub did not reply". */
export const PROBLEMS = {
  ai_not_connected: "hub.ai_not_connected",
  ai_key_refused: "chat.key_refused",
  ai_limit_reached: "chat.limit_reached",
  ai_unavailable: "hub.ai_unavailable",
  no_usual: "hub.no_usual",
  recipe_not_brewable: "hub.recipe_not_brewable",
  brew_not_stopped: "hub.brew_not_stopped",
  card_closed: "hub.card_closed",
  undo_too_late: "hub.undo_too_late",
};

/** No AI answered: the Pi's own commands still work, and Gahwaji says which (#90). */
export const OFFLINE = ["ai_not_connected", "ai_key_refused", "ai_limit_reached", "ai_unavailable"].map(
  (code) => PROBLEMS[code],
);

/** What the hub answered by itself, with no AI (#90). */
export function commandText({ did, queue }, lang) {
  if (did !== "next") return t(lang, `chat.${did}`);
  return queueLine(queue, lang) ?? t(lang, "chat.next_none");
}

/** A skill's sentence cut at its blanks: text, then a blank's name, then text, and so on. */
export function sentenceParts(id, lang = "en") {
  return t(lang, `skill.${id}.sentence`).split(/\{(\w+)\}/);
}

/** The coach's one change in words (#92), such as "Only the grind changes: 50 to 47, finer". */
export function adjustLine({ adjusts, recipe }, lang) {
  if (!adjusts) return null;
  const { setting, by } = adjusts;
  const now = recipe[setting]; // a temperature has none: every pour moves
  return t(lang, `card.adjust_${setting}_${by < 0 ? "down" : "up"}`, {
    by: formatNumber(Math.abs(by)),
    was: formatNumber(now - by),
    now: formatNumber(now),
  });
}

/** A new bag's settings on its card. */
function bagLines(bag, lang) {
  const { weight_g: weight, origin, roast_date: roasted, price, rest_from_days: from } = bag;
  return [
    formatGrams(weight, lang),
    origin && t(lang, "card.origin", { origin }),
    roasted && t(lang, "beans.roasted", { date: plainDay(roasted, lang) }),
    price !== null && t(lang, "card.price", { price }),
    from !== null && t(lang, "card.rest", { from, to: bag.rest_to_days }),
  ].filter(Boolean);
}

/** What a "Save it and brew it" card does, in order (#76). */
export const stepLines = (card, lang) =>
  card.then_brew ? ["save", "sync", "ready", "brew"].map((step) => t(lang, `card.step_${step}`)) : [];

/** Everything a card would brew or save, in words: what the person says yes to. */
export function cardLines(card, lang = "en") {
  if (card.bag) return bagLines(card.bag, lang);
  if (!card.recipe) return []; // a taste note is all in the card's name
  const { recipe } = card;
  return [
    adjustLine(card, lang),
    ...stepLines(card, lang),
    ...recipeLines(recipe, card.water_ml, lang, card.one_time),
  ].filter(Boolean);
}

/** What Gahwaji is told became of its card. It is never shown, so it stays in English. */
function cardNote({ card, fate }) {
  const became = fate === "unsynced" ? "saved, but not in xBloom, so not brewed" : fate;
  return `[Finjan card: ${card.action} "${card.name}", ${became}]`;
}

/** The conversation as the hub takes it: the newest turns, each card with what became of it. */
export const chatMessages = (turns) =>
  turns.slice(-MOST_TURNS).map(({ role, text, card, fate }) => ({
    role,
    text: [text.slice(0, MOST_TEXT), card && cardNote({ card, fate })].filter(Boolean).join("\n"),
  }));
