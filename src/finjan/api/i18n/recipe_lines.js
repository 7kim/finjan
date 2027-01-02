// A recipe's settings in words, the same on the Pi and the iPhone: Gahwaji's cards (#71), a
// dial-in's test cups (#93).

import { changeLine, formatGrams, formatMl, formatNumber, iceLine, t } from "./strings.js";

function temperature(value, lang) {
  if (typeof value === "number") return t(lang, "unit.celsius", { value: formatNumber(value) });
  return t(lang, value === "boiling point" ? "editor.temp_boiling" : "editor.temp_room");
}

function pourLine(pour, number, lang) {
  const line = t(lang, "card.pour", {
    number,
    ml: formatMl(pour.water_ml, lang),
    temperature: temperature(pour.temperature, lang),
    pattern: t(lang, `pattern.${pour.pattern}`),
    flow: formatNumber(pour.flow_ml_s),
  });
  return [
    line,
    pour.agitate_before && t(lang, "card.shake_before"),
    pour.agitate_after && t(lang, "card.shake_after"),
    pour.pause_s > 0 && t(lang, "card.pause", { seconds: pour.pause_s }),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** One cup on the Confirm screen: its coffee, water and target temperatures. ``settings`` is
 * missing until the hub's answer is here, and for a blind test's cup, which says nothing. */
export function cupLine({ settings, water_ml: water }, lang = "en") {
  const dose = settings?.dose_g;
  return [
    dose && t(lang, settings.dripper === "tea" ? "ready.tea" : "ready.coffee", { grams: formatGrams(dose, lang) }),
    water && t(lang, "ready.water", { ml: formatMl(water, lang) }),
    ...new Set(settings?.pours.map((pour) => temperature(pour.temperature, lang))),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Its grind, each pour, and the water straight in the cup. */
export function howLines(recipe, lang = "en") {
  return [
    recipe.grind === 0
      ? t(lang, "card.no_grind")
      : t(lang, "card.grind", { grind: recipe.grind, rpm: recipe.grinder_speed_rpm }),
    ...recipe.pours.map((pour, at) => pourLine(pour, at + 1, lang)),
    recipe.bypass &&
      t(lang, "card.bypass", {
        ml: formatMl(recipe.bypass.water_ml, lang),
        temperature: temperature(recipe.bypass.temperature, lang),
      }),
  ].filter(Boolean);
}

/** Everything that would be brewed or saved. ``change`` is another dose and ratio for one cup. */
export function recipeLines(recipe, waterMl, lang = "en", change = null) {
  return [
    t(lang, `dripper.${recipe.dripper}`),
    change
      ? changeLine({ ...change, ice_g: recipe.ice_g }, lang)
      : t(lang, "card.ratio", {
          grams: formatGrams(recipe.dose_g, lang),
          ratio: formatNumber(recipe.ratio),
        }),
    ...howLines(recipe, lang),
    !change && recipe.ice_g > 0 && iceLine(recipe.ice_g, lang),
    t(lang, "card.water", { ml: formatMl(waterMl, lang) }),
  ].filter(Boolean);
}
