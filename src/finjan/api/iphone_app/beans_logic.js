// What the beans panel on the iPhone shows and sends (#51). Plain functions with no page.
//
// Beans are shared: every phone sees the same bags (decision 0017). A person
// types a bag in by hand, which needs no internet; each brew the machine starts
// takes its dose from the bag in use, and the panel warns when that bag is
// below the low level. The hub checks every field; the phone only reads what
// was typed. Every word comes from ../i18n/strings.js, in English or Arabic.

import { formatDay, formatGrams, t } from "../i18n/strings.js";
import { parseNumber } from "./editor_logic.js";

/** The fields of the add-a-bag form, in the order they show. */
export const BAG_FIELDS = ["name", "origin", "roast_date", "weight_g", "price"];

/** A new bag's form: empty, with a 250 g bag, the usual size. */
export function newBagForm() {
  return { name: "", origin: "", roast_date: "", weight_g: "250", price: "" };
}

const text = (value) => (value === null || value === undefined ? "" : String(value));

/**
 * The bag to send to the hub (``BeanBagDraft``), and the fields the phone can
 * see are missing or not numbers. Name and weight are needed; the rest may be
 * left empty. ``profileId`` says who typed it in, for the activity log.
 */
export function bagDraftFromForm(form, profileId) {
  const problems = [];
  const name = text(form.name).trim();
  if (!name) problems.push({ field: "name", key: "editor.required" });
  const weight = parseNumber(form.weight_g);
  if (weight === null) {
    problems.push({
      field: "weight_g",
      key: text(form.weight_g).trim() ? "editor.not_number" : "editor.required",
    });
  }
  let price = null;
  if (text(form.price).trim()) {
    price = parseNumber(form.price);
    if (price === null) problems.push({ field: "price", key: "editor.not_number" });
  }
  const roast = text(form.roast_date).trim();
  const draft = {
    name,
    weight_g: weight,
    origin: text(form.origin).trim() || null,
    roast_date: roast || null,
    price,
    profile_id: profileId,
  };
  return { draft, problems };
}

/**
 * What the form shows for the hub's answer to a save that didn't work: words
 * by field, and the line over the Save button. The hub's field names pick
 * Finjan's own words, so they read the same in English and Arabic.
 */
export function bagSaveProblem(answer, lang = "en") {
  const error = answer?.data?.error;
  const fields = new Map();
  if (error?.code === "bean_bag_invalid" || error?.code === "invalid_request") {
    for (const found of error.fields ?? []) {
      const field = String(found.field).split(".").at(-1);
      const key = BAG_FIELDS.includes(field) || field === "grams" ? `beans.bad_${field}` : null;
      fields.set(field, key ? t(lang, key) : t(lang, "editor.invalid"));
    }
  }
  if (fields.size > 0) return { fields, message: t(lang, "editor.fix_fields") };
  return { fields, message: t(lang, "beans.not_saved") };
}

/** The panel's top line: the bag in use and what it has left, low or not. */
export function stockLine(stock, lang = "en") {
  const bag = stock?.bags?.find((found) => found.id === stock.in_use_bag_id);
  if (!bag) return { text: t(lang, "beans.none"), low: false };
  const grams = formatGrams(bag.grams_left, lang);
  return {
    text: t(lang, bag.low ? "beans.low" : "beans.in_use", { name: bag.name, grams }),
    low: Boolean(bag.low),
  };
}

/** The line under a bag's name: what it has left of its weight, and its roast date. */
export function bagLine(bag, lang = "en") {
  const left = t(lang, "beans.bag_line", {
    left: formatGrams(bag.grams_left, lang),
    weight: formatGrams(bag.weight_g, lang),
  });
  if (!bag.roast_date) return left;
  const roasted = t(lang, "beans.roasted", { date: formatDay(`${bag.roast_date}T12:00:00Z`, lang) });
  return `${left} · ${roasted}`;
}
