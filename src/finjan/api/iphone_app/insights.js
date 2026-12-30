// This person's own coffee by recipe and by bean (#56, decision 0048).
//
// The hub counts the cups, for this phone's own profile only. This module asks
// for a week, a month or 3 months, with any water or one, and shows the answer.

import { estimateLines, plainDay, t } from "../i18n/strings.js";

export const PERIODS = ["week", "month", "three_months"];

/** A recipe's or a bean's cups in words, with the rating when any was rated. */
export function cupsLine(group, lang = "en") {
  const cups = t(lang, "insights.cups", { count: group.cups });
  return group.rating === null ? cups : `${cups} · ${t(lang, "recipe.rated", { rating: group.rating })}`;
}

function element(tag, props) {
  return Object.assign(document.createElement(tag), props);
}

/** Show the panel. ``call``, ``$``, ``profileId`` and ``lang`` are as in recipes.js. */
export function showInsights({ call, $, profileId, lang }) {
  let period = "week";
  let water = ""; // the chosen water's id, or empty for any
  let found = null; // the hub's last answer
  let unread = false;
  let asked = 0;

  function rows(groups) {
    return groups.map((group) => {
      const item = element("li", { className: "recipe" });
      const name = group.name ?? t(lang(), "insights.no_bean");
      item.append(
        element("span", { className: "name", dir: "auto", textContent: name }),
        element("span", { className: "detail", textContent: cupsLine(group, lang()) }),
      );
      return item;
    });
  }

  function render() {
    $("insights-periods").replaceChildren(
      ...PERIODS.map((choice) => {
        const button = element("button", {
          type: "button",
          className: "button secondary",
          textContent: t(lang(), `insights.${choice}`),
        });
        button.setAttribute("aria-pressed", String(choice === period));
        button.addEventListener("click", () => {
          period = choice;
          return load();
        });
        return button;
      }),
    );
    $("insights-message").textContent = unread ? t(lang(), "insights.unread") : "";
    $("insights-message").hidden = !unread;
    // Never last period's numbers under this period's button.
    $("insights-found").hidden = found === null;
    if (!found) return;
    $("insights-water-field").hidden = found.waters.length === 0;
    $("insights-water").replaceChildren(
      element("option", { value: "", textContent: t(lang(), "insights.any_water") }),
      ...found.waters.map((one) => element("option", { value: String(one.id), textContent: one.name })),
    );
    $("insights-water").value = water;
    $("insights-total").textContent = t(lang(), "insights.total", {
      cups: t(lang(), "insights.cups", { count: found.cups }),
      from: plainDay(found.first_day, lang()),
      to: plainDay(found.last_day, lang()),
    });
    const estimates = estimateLines(found, lang());
    if (found.cups > 0 && found.estimated_cost === null) estimates.push(t(lang(), "estimate.no_cost"));
    $("insights-estimates").replaceChildren(
      ...estimates.map((textContent) => element("li", { textContent })),
    );
    $("insights-groups").hidden = found.cups === 0;
    $("insights-recipes").replaceChildren(...rows(found.by_recipe));
    $("insights-beans").replaceChildren(...rows(found.by_bean));
  }

  async function load() {
    const mine = ++asked;
    found = null;
    unread = false;
    render();
    const filter = water ? `&water_id=${encodeURIComponent(water)}` : "";
    let answer;
    try {
      answer = await call(`/profiles/${encodeURIComponent(profileId)}/insights?period=${period}${filter}`);
    } catch {
      answer = null;
    }
    if (mine !== asked) return; // a newer choice is already on its way
    if (answer?.data?.error?.code === "profile_keeps_nothing") {
      $("insights-panel").hidden = true; // the guest keeps no history
      return;
    }
    $("insights-panel").hidden = false;
    if (answer?.ok && answer.data) found = answer.data;
    else unread = true;
    render();
  }

  $("insights-water").onchange = () => {
    water = $("insights-water").value;
    return load();
  };

  return { loaded: load(), redraw: render };
}
