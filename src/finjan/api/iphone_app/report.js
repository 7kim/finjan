// The weekly report (#96, decision 0075): this person's last full week, Monday to Sunday.
//
// The hub counts it when it is opened, with no AI, so there is always one from last week.

import { estimateLines, formatNumber, plainDay, t } from "../i18n/strings.js";
import { cupsLine } from "./insights.js";

/** The report's lines. A tie for the favourite goes to the better rated recipe. */
export function reportLines(found, lang = "en") {
  const cups = (count) => t(lang, "insights.cups", { count });
  if (found.cups === 0) return [t(lang, "report.none")];
  const most = found.by_recipe.filter((group) => group.cups === found.by_recipe[0].cups);
  const favourite = most.reduce((best, one) => ((one.rating ?? 0) > (best.rating ?? 0) ? one : best));
  const rating = { rating: formatNumber(found.rating), cups: cups(found.rated_cups) };
  return [
    t(lang, "report.cups", { cups: cups(found.cups) }),
    t(lang, "report.favourite", { name: favourite.name, cups: cupsLine(favourite, lang) }),
    ...found.by_bean
      .filter((bean) => bean.name !== null)
      .map((bean) => t(lang, "report.bean", { name: bean.name, cups: cupsLine(bean, lang) })),
    found.rated_cups ? t(lang, "report.rating", rating) : t(lang, "report.unrated"),
    ...estimateLines(found, lang),
  ];
}

/** ``call``, ``$`` and ``lang`` as in picks.js. */
export function showReport({ call, $, lang }) {
  let profileId = null;
  let found = null; // the hub's last answer
  let unread = false;

  function redraw() {
    $("report-message").textContent = unread ? t(lang(), "insights.unread") : "";
    $("report-message").hidden = !unread;
    const days = found && { from: plainDay(found.first_day, lang()), to: plainDay(found.last_day, lang()) };
    $("report-days").textContent = days ? t(lang(), "report.days", days) : "";
    $("report-lines").replaceChildren(
      ...(found ? reportLines(found, lang()) : []).map((textContent) =>
        Object.assign(document.createElement("li"), { dir: "auto", textContent }),
      ),
    );
  }

  async function open(id) {
    profileId = id;
    found = null;
    unread = false;
    redraw();
    let answer = null;
    try {
      answer = await call(`/profiles/${encodeURIComponent(id)}/insights?period=last_week`);
    } catch {
      answer = null;
    }
    if (id !== profileId) return;
    found = answer?.ok ? answer.data : null;
    unread = !found;
    redraw();
  }

  return { open, redraw };
}
