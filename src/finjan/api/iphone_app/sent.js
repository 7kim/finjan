// The recipe this phone sent to the Pi (#179): what waits there, until when, and Cancel.
//
// Sending starts nothing. The person taps their name and Brew on the Pi (decision 0067).

import { formatClock, t } from "../i18n/strings.js";

const PATH = "/phone/sent-recipe";

/**
 * ``call``, ``$`` and ``lang`` as in recipes.js. ``onStale`` reads the recipes again, when the
 * one on screen changed since. ``refresh`` asks the hub only while something waits.
 */
export function showSent({ call, $, lang, onStale }) {
  let sent = null; // the hub's last answer
  let note = null; // [key, values] under it
  let busy = false;

  function redraw() {
    $("sent-panel").hidden = sent === null && note === null;
    $("sent-name").textContent = sent?.name ?? "";
    $("sent-name").hidden = sent === null;
    $("sent-until").textContent = sent
      ? t(lang(), "sent.until", { time: formatClock(sent.expires_at) })
      : "";
    $("sent-until").hidden = sent === null;
    $("sent-note").textContent = note ? t(lang(), ...note) : "";
    $("sent-note").hidden = note === null;
    $("sent-cancel").hidden = sent === null;
    $("sent-cancel").disabled = busy;
  }

  /** Ask the hub, and show what waits now. Gives its answer, or null when it can't be reached. */
  async function ask(options) {
    let answer = null;
    try {
      answer = await call(PATH, options);
    } catch {
      answer = null;
    }
    if (answer?.ok && answer.data) sent = answer.data.sent;
    return answer;
  }

  async function change(options, done, failed) {
    if (busy) return;
    busy = true;
    note = ["pi.sending"];
    redraw();
    const answer = await ask(options);
    const code = answer?.data?.error?.code;
    busy = false;
    note = answer?.ok ? done : [failed[code] ?? "sent.failed"];
    if (code === "sent_recipe_gone") sent = null;
    redraw();
    if (code === "recipe_changed") onStale();
  }

  async function send(recipe) {
    const body = { recipe_id: recipe.id, version: recipe.changed_at };
    const sending = change({ method: "PUT", body }, null, { recipe_changed: "sent.changed" });
    // The panel is above the list, so bring it into view.
    $("sent-panel").scrollIntoView?.({ block: "center" });
    return sending;
  }

  async function refresh() {
    if (sent === null || busy) return;
    const { id } = sent;
    await ask();
    if (sent === null) note = ["sent.gone"];
    else if (sent.id !== id) note = null;
    redraw();
  }

  $("sent-cancel").onclick = () =>
    change({ method: "DELETE" }, ["sent.cancelled"], { sent_recipe_gone: "sent.gone" });
  redraw();
  return { loaded: ask().then(redraw), send, refresh, redraw };
}
