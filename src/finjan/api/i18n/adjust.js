// Change a recipe's dose and ratio for one cup (#171), or make it iced (#174), the same on the Pi and the iPhone.
//
// The hub does the maths and checks the limits (decision 0052); this shows its answer
// after each tap. Brewing and saving belong to the page: ``onBrew`` and ``onSave``.

import { formatGrams, formatMl, formatNumber, t } from "./strings.js";

const STEP = { dose_g: 1, ratio: 0.5, ice_percent: 5 };
const USUAL_ICE = 40; // percent of the water
const ICE_RANGE = [10, 60];

/** The hub's path for one recipe with another dose or ratio. */
export function adjustPath(profileId, recipeId, change = {}) {
  const query = Object.entries(change).map(([key, value]) => `${key}=${encodeURIComponent(value)}`);
  const path = `/profiles/${encodeURIComponent(profileId)}/recipes/${encodeURIComponent(recipeId)}/one-time`;
  return query.length > 0 ? `${path}?${query.join("&")}` : path;
}

/** Each pour, what rounding did to it, the bypass and all the water, in words. */
export function adjustLines(found, lang) {
  const lines = found.pours.map((pour, at) => {
    const rounded = pour.exact_ml !== pour.water_ml;
    return t(lang, rounded ? "adjust.rounded" : "adjust.pour", {
      number: at + 1,
      ml: formatMl(pour.water_ml, lang),
      exact: formatMl(pour.exact_ml, lang),
    });
  });
  const bypass = found.settings.bypass;
  if (bypass) lines.push(t(lang, "adjust.bypass", { ml: formatMl(bypass.water_ml, lang) }));
  const ice = found.settings.ice_g;
  if (ice > 0) lines.push(t(lang, "adjust.ice_line", { grams: formatGrams(ice, lang) }));
  return [...lines, t(lang, "adjust.total", { ml: formatMl(found.water_ml, lang) })];
}

/**
 * Run the change view. ``profileId()`` is whose recipe it is. ``onBrew(recipe, change)`` gets
 * the recipe with the changed water and ice, and ``onSave(found)`` gives the words key and values to
 * show, or nothing when it left the view.
 */
export function adjustPanel({ call, $, lang, profileId, onBrew, onSave }) {
  let recipe = null;
  let change = null; // { dose_g, ratio, ice_percent } as tapped, once the recipe's own are known
  let found = null; // the hub's answer for that change
  let note = null; // [key, values] under the buttons
  let asked = 0; // a slower answer to an earlier tap is dropped
  let busy = false;

  function redraw() {
    if (!recipe) return;
    $("adjust-title").textContent = t(lang(), "adjust.title", { name: recipe.name });
    $("adjust-dose").textContent = change ? formatGrams(change.dose_g, lang()) : "";
    $("adjust-ratio").textContent = change ? `1:${formatNumber(change.ratio)}` : "";
    const ice = change?.ice_percent ?? 0;
    $("adjust-ice-toggle").textContent = t(lang(), ice > 0 ? "adjust.hot" : "adjust.iced");
    $("adjust-ice-toggle").hidden = recipe.ice_g > 0; // saved iced: its ice follows the dose
    $("adjust-ice-row").hidden = ice === 0;
    $("adjust-ice-note").hidden = ice === 0;
    $("adjust-ice").textContent = `${ice}%`;
    const bag = found?.bag_dose_g ?? null;
    $("adjust-bag").hidden = bag === null || bag === change.dose_g;
    $("adjust-bag").textContent = bag === null ? "" : t(lang(), "adjust.bag", { grams: formatGrams(bag, lang()) });
    const item = (textContent) => Object.assign(document.createElement("li"), { textContent });
    $("adjust-lines").replaceChildren(...(found ? adjustLines(found, lang()).map(item) : []));
    // The hub's reasons stay as it wrote them, after Finjan's own line (decision 0029).
    const problems = found?.problems ?? [];
    $("adjust-problem").textContent =
      problems.length > 0 ? [t(lang(), "adjust.refused"), ...problems].join(" ") : "";
    $("adjust-problem").hidden = problems.length === 0;
    $("adjust-note").textContent = note ? t(lang(), ...note) : "";
    $("adjust-note").hidden = note === null;
    const ready = found !== null && problems.length === 0 && !busy;
    $("adjust-brew").disabled = !ready;
    $("adjust-save").disabled = !ready;
    for (const id of ["less-dose", "more-dose", "less-ratio", "more-ratio", "ice-toggle"]) {
      $(`adjust-${id}`).disabled = change === null || busy;
    }
    $("adjust-less-ice").disabled = busy || ice <= ICE_RANGE[0];
    $("adjust-more-ice").disabled = busy || ice >= ICE_RANGE[1];
  }

  async function ask(next) {
    asked += 1;
    const turn = asked;
    if (change) change = { ...change, ...next };
    found = null; // nothing can be brewed from an answer to other numbers
    note = null;
    redraw();
    let answer = null;
    try {
      answer = await call(adjustPath(profileId(), recipe.id, change ?? next));
    } catch {
      answer = null;
    }
    if (turn !== asked) return;
    if (answer?.ok && answer.data) {
      found = answer.data;
      // Iced, the settings hold the machine's smaller ratio, so what was tapped stays.
      change ??= { dose_g: found.settings.dose_g, ratio: found.settings.ratio, ice_percent: 0 };
    } else note = ["adjust.unread"];
    redraw();
  }

  /** Open on ``chosen``, as saved, or with another dose. */
  function open(chosen, dose = null) {
    recipe = chosen;
    change = null;
    return ask(dose === null ? {} : { dose_g: dose });
  }

  const step = (key, by) => () => {
    const value = change[key] + by * STEP[key];
    return value > 0 ? ask({ [key]: value }) : undefined;
  };

  async function save() {
    busy = true;
    redraw();
    const name = change.ice_percent > 0 ? t(lang(), "adjust.iced_name", { name: found.name.slice(0, 170) }) : found.name;
    note = (await onSave({ ...found, name })) ?? null;
    busy = false;
    redraw();
  }

  for (const key of ["dose", "ratio", "ice"]) {
    $(`adjust-less-${key}`).textContent = "−";
    $(`adjust-more-${key}`).textContent = "+";
  }
  $("adjust-less-dose").onclick = step("dose_g", -1);
  $("adjust-more-dose").onclick = step("dose_g", 1);
  $("adjust-less-ratio").onclick = step("ratio", -1);
  $("adjust-more-ratio").onclick = step("ratio", 1);
  $("adjust-less-ice").onclick = step("ice_percent", -1);
  $("adjust-more-ice").onclick = step("ice_percent", 1);
  $("adjust-ice-toggle").onclick = () => ask({ ice_percent: change.ice_percent > 0 ? 0 : USUAL_ICE });
  $("adjust-bag").onclick = () => ask({ dose_g: found.bag_dose_g });
  $("adjust-brew").onclick = () => onBrew({ ...recipe, water_ml: found.water_ml, ice_g: found.settings.ice_g, settings: found.settings }, change);
  $("adjust-save").onclick = save;

  return { open, redraw };
}
