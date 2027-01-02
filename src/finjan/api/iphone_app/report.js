// The weekly report (#96, decision 0075): this person's last full week, Monday to Sunday.
//
// The hub counts it when it is opened, with no AI, so there is always one from last week.

import { reportLines } from "../i18n/report_lines.js";
import { plainDay, t } from "../i18n/strings.js";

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
