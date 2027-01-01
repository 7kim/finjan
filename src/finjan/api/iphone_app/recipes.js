// The phone's own recipe list, sorted by favourite, rating, most recent or most used (#46).
//
// The list is always this phone's own profile's, the one the hub named when the
// phone opened (decision 0026), so there is still no profile picker. The hub
// works out the order from that profile's own favourites and brews (decision
// 0031); this module only asks for it and shows it. The chosen sort is kept on
// the phone, one per profile.

import { hubText, t } from "../i18n/strings.js";

/** The ways the list can be sorted, as the hub names them. */
export const RECIPE_SORTS = ["name", "favourite", "rating", "recent", "most_used"];

/** A sort kept from last time, or the name sort if it isn't one the hub knows. */
export function knownSort(kept) {
  return RECIPE_SORTS.includes(kept) ? kept : "name";
}

/** Where the chosen sort is kept for one profile on this phone. */
export function sortKey(profileId) {
  return `finjan.recipeSort.${profileId}`;
}

/** The hub path for one profile's list in one order. */
export function recipesPath(profileId, sort) {
  return `/profiles/${encodeURIComponent(profileId)}/recipes?sort=${knownSort(sort)}`;
}

const DRIPPERS = new Set(["omni", "other", "xpod", "tea"]);

/** How many times this profile brewed a recipe, in words. */
export function brewCount(brews, lang = "en") {
  if (!brews) return t(lang, "recipe.not_brewed");
  return t(lang, "recipe.brewed", { count: brews });
}

/** The line under a recipe's name, with what its place in the list comes from. */
export function recipeLine(recipe, sort, lang = "en") {
  if (!recipe.brewable) return t(lang, "recipe.cant_brew");
  const parts = [t(lang, DRIPPERS.has(recipe.dripper) ? `dripper.${recipe.dripper}` : "dripper.unknown")];
  if (recipe.favourite) parts.push(t(lang, "recipe.favourite"));
  if (sort === "recent" || sort === "most_used") parts.push(brewCount(recipe.brews, lang));
  if (sort === "rating" && typeof recipe.rating === "number") {
    parts.push(t(lang, "recipe.rated", { rating: recipe.rating }));
  }
  return parts.join(" · ");
}

/**
 * The line over the list when the hub fell back to name order: the hub's own
 * words in English, Finjan's Arabic for the sort in Arabic. ``null`` if none.
 */
export function sortNote(list, lang = "en") {
  if (!list || !list.sort_note) return null;
  return hubText(lang, `sort.note.${knownSort(list.sort)}`, list.sort_note);
}

/** Brewable recipes first, each group in the hub's order. */
export function brewableFirst(recipes) {
  return [...recipes].sort((a, b) => (a.brewable === b.brewable ? 0 : a.brewable ? -1 : 1));
}

function keptSort(profileId) {
  try {
    return knownSort(globalThis.localStorage?.getItem(sortKey(profileId)));
  } catch {
    return "name";
  }
}

function keepSort(profileId, sort) {
  try {
    globalThis.localStorage?.setItem(sortKey(profileId), sort);
  } catch {
    // A phone that can't keep it opens on the name sort next time.
  }
}

/**
 * Show ``profileId``'s recipes in the panel, with the sort buttons.
 *
 * ``call`` is the app's own call to the hub API, ``$`` finds an element by id,
 * ``lang`` gives the app's language now, ``onBrew`` opens a recipe's Confirm screen
 * (#251), ``onAdjust`` opens it to change it for one cup (#171), and ``onSend`` sends one to the Pi (#179). The answer's ``redraw`` shows the
 * panel again in a new language, without asking the hub.
 */
export function showRecipes({ call, $, profileId, lang, onBrew, onAdjust, onSend }) {
  let sort = keptSort(profileId);
  let list = null; // the hub's last answer
  let unread = false;

  function renderSorts() {
    const buttons = RECIPE_SORTS.map((choice) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary sort";
      button.textContent = t(lang(), `sort.${choice}`);
      button.setAttribute("aria-pressed", String(choice === sort));
      button.addEventListener("click", () => pick(choice));
      return button;
    });
    $("sort").replaceChildren(...buttons);
  }

  function renderList() {
    $("recipes-message").textContent = unread ? t(lang(), "app.recipes_unread") : "";
    $("recipes-message").hidden = !unread;
    if (!list) return;
    const items = brewableFirst(list.recipes).map((recipe) => {
      const item = document.createElement("li");
      item.className = recipe.brewable ? "recipe" : "recipe not-brewable";
      const name = document.createElement("span");
      name.className = "name";
      name.dir = "auto"; // a recipe's own name, in whatever language it was written
      name.textContent = recipe.name;
      const line = document.createElement("span");
      line.className = "detail";
      line.textContent = recipeLine(recipe, sort, lang());
      item.append(name, line);
      if (recipe.brewable) {
        for (const [key, action] of [["pi.brew", onBrew], ["adjust.open", onAdjust], ["sent.send", onSend]]) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "button secondary";
          button.textContent = t(lang(), key);
          button.addEventListener("click", () => action(recipe));
          item.append(button);
        }
      }
      return item;
    });
    $("recipes").replaceChildren(...items);
    $("no-recipes").hidden = items.length > 0;
    const note = sortNote(list, lang());
    $("sort-note").textContent = note ?? "";
    $("sort-note").hidden = note === null;
  }

  async function load() {
    const asked = sort;
    let answer;
    try {
      answer = await call(recipesPath(profileId, asked));
    } catch {
      answer = null;
    }
    if (asked !== sort) return; // a newer choice is already on its way
    if (answer?.ok && answer.data) {
      $("recipes-panel").hidden = false;
      list = answer.data;
      unread = false;
    } else if (answer?.data?.error?.code === "profile_keeps_nothing") {
      $("recipes-panel").hidden = true; // the guest keeps no recipes of its own
      return;
    } else {
      unread = true;
    }
    renderList();
  }

  function pick(chosen) {
    sort = knownSort(chosen);
    keepSort(profileId, sort);
    renderSorts();
    return load();
  }

  function redraw() {
    renderSorts();
    renderList();
  }

  renderSorts();
  return { loaded: load(), load, redraw };
}
