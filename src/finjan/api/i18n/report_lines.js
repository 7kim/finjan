// The weekly report in words (#96), the same in both phone apps.

import { estimateLines, formatNumber, t } from "./strings.js";

/** A recipe's or a bean's cups in words, with the rating when any was rated. */
export function cupsLine(group, lang = "en") {
  const cups = t(lang, "insights.cups", { count: group.cups });
  return group.rating === null ? cups : `${cups} · ${t(lang, "recipe.rated", { rating: group.rating })}`;
}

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
