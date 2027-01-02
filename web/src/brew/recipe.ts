// A recipe's settings as the hub would brew them, and the figures shown for them.

import { targetText } from "@i18n/live.js";
import { formatGrams, formatMl, formatNumber, t } from "@i18n/strings.js";

import { ask } from "@/api/ask";
import { api, type Schemas } from "@/api/client";
import type { Language } from "@/words";

export type Settings = Schemas["OneTimeRecipe"];

/** Another dose, ratio or ice, for one cup. */
export type Change = Required<Schemas["OneTimeChange"]>;

/** A recipe with a change for one cup, or as saved. */
export const readSettings = (profileId: string, recipeId: string, change?: Change | null) =>
  ask(
    api.GET("/api/v1/profiles/{profile_id}/recipes/{recipe_id}/one-time", {
      params: { path: { profile_id: profileId, recipe_id: recipeId }, query: change ?? {} },
    }),
  );

/** The pours' target temperatures in a few words: one, or from the lowest to the highest. */
function target(settings: Settings["settings"], lang: Language): string | null {
  const all = settings.pours.map((pour) => pour.temperature).filter((one) => one !== null);
  if (all.length === 0) return null;
  const numbers = all.filter((one) => typeof one === "number");
  const [low, high] = [Math.min(...numbers), Math.max(...numbers)];
  if (numbers.length === all.length && low !== high) {
    return t(lang, "unit.celsius", { value: `${formatNumber(low)}–${formatNumber(high)}` });
  }
  return [...new Set(all.map((one) => targetText(one, lang)))].join(" · ");
}

/** A cup's coffee, water and temperature, each with the word for it. */
export function cupFacts({ settings, water_ml }: Settings, lang: Language): [string, string][] {
  const dose = settings.dose_g;
  const heat = target(settings, lang);
  const facts: [string, string][] = [];
  if (dose) {
    facts.push([
      formatGrams(dose, lang),
      t(lang, settings.dripper === "tea" ? "brew.tea" : "brew.coffee"),
    ]);
  }
  facts.push([formatMl(water_ml, lang), t(lang, "brew.water")]);
  if (heat) facts.push([heat, t(lang, "brew.target")]);
  return facts;
}
