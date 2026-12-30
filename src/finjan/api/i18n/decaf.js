// Suggest decaf before a brew after the person's caffeine cut-off (#78), on both pages.
//
// The hub decides (decision 0053). This only shows a line, and a button that puts the
// decaf bag in use. It never touches the Brew button.

import { t } from "./strings.js";

/** The hub's path for one person's advice on one recipe. */
export function decafPath(profileId, recipeId) {
  return `/profiles/${encodeURIComponent(profileId)}/decaf?recipe_id=${encodeURIComponent(recipeId)}`;
}

/** The suggestion in words, or ``null`` when there is none. */
export function decafLine(advice, lang) {
  if (!advice?.suggest) return null;
  const time = `${advice.cut_off_hour}:00`;
  if (!advice.bag_id) return t(lang, "decaf.suggest", { time });
  return t(lang, "decaf.suggest_bag", { time, name: advice.bag_name });
}

/** Run the line on a page. ``onUsed(stock)`` gets the bean stock once the decaf bag is in use. */
export function decafNote({ call, $, lang, onUsed }) {
  let advice = null;
  let asked = null; // { profileId, recipeId }: an answer for an earlier recipe is dropped
  let failed = false;

  function redraw() {
    const line = decafLine(advice, lang());
    $("decaf-note").textContent = failed ? t(lang(), "beans.not_saved") : (line ?? "");
    $("decaf-note").hidden = line === null;
    $("decaf-use").hidden = line === null || !advice.bag_id;
  }

  function hide() {
    asked = null;
    advice = null;
    failed = false;
    redraw();
  }

  async function load(profileId, recipeId) {
    hide();
    const mine = { profileId, recipeId };
    asked = mine;
    let answer = null;
    try {
      answer = await call(decafPath(profileId, recipeId));
    } catch {
      return; // only a suggestion: the brew doesn't wait for it
    }
    if (asked !== mine) return;
    advice = answer.ok ? answer.data : null;
    redraw();
  }

  async function use() {
    const mine = asked;
    let answer = null;
    try {
      answer = await call("/beans/in-use", {
        method: "PUT",
        body: { bag_id: advice.bag_id, profile_id: mine.profileId },
      });
    } catch {
      answer = null;
    }
    if (asked !== mine) return;
    failed = !answer?.ok;
    if (failed) return redraw();
    hide();
    onUsed(answer.data);
  }

  $("decaf-use").onclick = use;
  return { load, hide, redraw };
}
