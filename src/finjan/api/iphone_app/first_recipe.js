// A starting recipe for a new bag of beans (#94), from its origin, its roast and past ratings.
//
// The hub works it out with no AI (decision 0073) and saves nothing. The person says the
// roast here, sees the recipe and why, and saves it as one of their own or changes it first.

import { madePath } from "../i18n/recipe_editor.js";
import { answerProblem, asNewRecipe } from "../i18n/shared_recipe.js";
import { recipeLines } from "../i18n/recipe_lines.js";
import { t } from "../i18n/strings.js";

const ROASTS = ["light", "medium", "dark"];

/** Why this recipe, a sentence for each thing it was made from. */
export function whyLines(found, lang = "en") {
  const { from_cup: cup } = found;
  return [
    cup ? t(lang, "first.from_cup", cup) : t(lang, "first.own_start"),
    found.for_origin && t(lang, "first.for_origin"),
    found.changed_for_roast && t(lang, "first.for_roast"),
    !found.roast && t(lang, "first.no_roast"),
  ].filter(Boolean);
}

/** The screen. The arguments are as in shared.js. ``open(bag)`` shows it for one bag. */
export function showFirstRecipe({ call, $, profileId, lang, show, home, openEditor }) {
  let bag = null;
  let found = null; // the hub's last answer
  let problem = null; // a function of the language
  let busy = false;

  function redraw() {
    if (!bag) return;
    $("first-title").textContent = t(lang(), "first.title", { name: bag.name });
    $("first-roasts").replaceChildren(
      ...ROASTS.map((roast) => {
        const button = document.createElement("button");
        Object.assign(button, {
          type: "button",
          className: "button secondary",
          textContent: t(lang(), `first.${roast}`),
          disabled: busy,
          onclick: () => sayRoast(roast),
        });
        button.setAttribute("aria-pressed", String(found?.roast === roast));
        return button;
      }),
    );
    const shown = problem?.(lang());
    $("first-message").textContent = shown ? [shown.message, ...shown.lines].join("\n") : "";
    $("first-message").hidden = !shown;
    $("first-recipe-card").hidden = !found;
    $("first-save").disabled = busy;
    $("first-change").disabled = busy;
    if (!found) return;
    $("first-why").textContent = whyLines(found, lang()).join(" ");
    const lines = recipeLines(found.settings, found.water_ml, lang());
    $("first-lines").replaceChildren(
      ...lines.map((textContent) => Object.assign(document.createElement("li"), { textContent })),
    );
  }

  /** One request at a time. The answer's data, or null once the person was told why not. */
  async function ask(path, options) {
    const here = bag;
    busy = true;
    problem = null;
    redraw();
    let answer = null;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    if (bag !== here) return null; // closed, or open on another bag by now
    busy = false;
    if (!answer?.ok) problem = (now) => answerProblem(answer, now);
    redraw();
    return answer?.ok ? answer.data : null;
  }

  async function load() {
    const read = await ask(`/profiles/${encodeURIComponent(profileId)}/first-recipe/${bag.id}`);
    if (!read) return;
    found = read;
    redraw();
  }

  async function sayRoast(roast) {
    if (busy) return;
    const body = { roast, profile_id: profileId };
    if (await ask(`/beans/bags/${bag.id}/roast`, { method: "PUT", body })) await load();
  }

  async function save() {
    if (busy || !found) return;
    const body = { name: found.name, ...found.settings };
    if (await ask(madePath(profileId), { method: "POST", body })) close();
  }

  function close() {
    bag = null;
    return home();
  }

  $("first-save").onclick = save;
  $("first-change").onclick = () => {
    const recipe = asNewRecipe(found);
    bag = null;
    openEditor(recipe);
  };
  $("first-back").onclick = close;

  return {
    redraw,
    open(chosen) {
      // A new object each time, so an answer for the last visit never lands on this one.
      bag = { ...chosen };
      found = null;
      show("first-recipe");
      return load();
    },
  };
}
