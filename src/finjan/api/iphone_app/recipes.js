// The phone's own recipe list, sorted by favourite, rating, most recent or most used (#46).
//
// The list is always this phone's own profile's, the one the hub named when the
// phone opened (decision 0026), so there is still no profile picker. The hub
// works out the order from that profile's own favourites and brews (decision
// 0031); this module only asks for it and shows it. The chosen sort is kept on
// the phone, one per profile.

/** The ways the list can be sorted, as the hub names them. */
export const RECIPE_SORTS = [
  { sort: "name", label: "Name" },
  { sort: "favourite", label: "Favourites" },
  { sort: "rating", label: "Rating" },
  { sort: "recent", label: "Recent" },
  { sort: "most_used", label: "Most used" },
];

/** A sort kept from last time, or the name sort if it isn't one the hub knows. */
export function knownSort(kept) {
  return RECIPE_SORTS.some((choice) => choice.sort === kept) ? kept : "name";
}

/** Where the chosen sort is kept for one profile on this phone. */
export function sortKey(profileId) {
  return `finjan.recipeSort.${profileId}`;
}

/** The hub path for one profile's list in one order. */
export function recipesPath(profileId, sort) {
  return `/profiles/${encodeURIComponent(profileId)}/recipes?sort=${knownSort(sort)}`;
}

const DRIPPERS = { omni: "Omni dripper", other: "Other dripper", xpod: "xPod", tea: "Tea" };

/** How many times this profile brewed a recipe, in words. */
export function brewCount(brews) {
  if (!brews) return "Not brewed yet";
  return brews === 1 ? "Brewed once" : `Brewed ${brews} times`;
}

/** The line under a recipe's name, with what its place in the list comes from. */
export function recipeLine(recipe, sort) {
  if (!recipe.brewable) return "Can't brew";
  const parts = [DRIPPERS[recipe.dripper] ?? "Unknown cup type"];
  if (recipe.favourite) parts.push("Favourite");
  if (sort === "recent" || sort === "most_used") parts.push(brewCount(recipe.brews));
  if (sort === "rating" && typeof recipe.rating === "number") parts.push(`Rated ${recipe.rating}`);
  return parts.join(" · ");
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
 * ``call`` is the app's own call to the hub API, and ``$`` finds an element by id.
 */
export function showRecipes({ call, $, profileId }) {
  let sort = keptSort(profileId);

  function renderSorts() {
    const buttons = RECIPE_SORTS.map((choice) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary sort";
      button.textContent = choice.label;
      button.setAttribute("aria-pressed", String(choice.sort === sort));
      button.addEventListener("click", () => pick(choice.sort));
      return button;
    });
    $("sort").replaceChildren(...buttons);
  }

  function renderList(answer) {
    const items = brewableFirst(answer.recipes).map((recipe) => {
      const item = document.createElement("li");
      item.className = recipe.brewable ? "recipe" : "recipe not-brewable";
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = recipe.name;
      const line = document.createElement("span");
      line.className = "detail";
      line.textContent = recipeLine(recipe, sort);
      item.append(name, line);
      return item;
    });
    $("recipes").replaceChildren(...items);
    $("no-recipes").hidden = items.length > 0;
    $("sort-note").textContent = answer.sort_note ?? "";
    $("sort-note").hidden = !answer.sort_note;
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
      $("recipes-message").hidden = true;
      renderList(answer.data);
    } else if (answer?.data?.error?.code === "profile_keeps_nothing") {
      $("recipes-panel").hidden = true; // the guest keeps no recipes of its own
    } else {
      $("recipes-message").textContent = "Finjan couldn't read your recipes just now.";
      $("recipes-message").hidden = false;
    }
  }

  function pick(chosen) {
    sort = knownSort(chosen);
    keepSort(profileId, sort);
    renderSorts();
    return load();
  }

  renderSorts();
  return load();
}
