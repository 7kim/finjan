// The water left in the tank on the iPhone (#166): an estimate, and saying what was filled.

import { t, tankLines } from "../i18n/strings.js";
import { parseNumber } from "./editor_logic.js";

/** Show the panel. ``usual()`` is this person's usual, or null; the rest is as in beans.js. */
export function showTank({ call, $, profileId, usual, lang }) {
  let tank = null; // the hub's last answer
  let problem = null; // the key of the line under the panel's text
  let bad = false; // true when the typed amount can't be used

  function redraw() {
    const item = (textContent) => Object.assign(document.createElement("li"), { textContent, dir: "auto" });
    if (tank) $("tank-lines").replaceChildren(...tankLines(tank, usual(), lang()).map(item));
    $("tank-message").textContent = problem ? t(lang(), problem) : "";
    $("tank-message").hidden = problem === null;
    $("tank-error").textContent = bad ? t(lang(), "tank.bad_ml", { full: tank?.full_ml ?? "" }) : "";
    $("tank-error").hidden = !bad;
  }

  async function ask(options) {
    let answer = null;
    try {
      answer = await call("/tank", options);
    } catch {
      answer = null;
    }
    const taken = Boolean(answer?.ok && answer.data);
    if (taken) tank = answer.data;
    problem = taken ? null : options ? "beans.not_saved" : "tank.unread";
    redraw();
    return taken;
  }

  const BUTTONS = ["tank-full", "tank-added", "tank-holds"];

  async function send(ml, added) {
    bad = false;
    for (const id of BUTTONS) $(id).disabled = true;
    const saved = await ask({ method: "PUT", body: { ml, added, profile_id: profileId } });
    for (const id of BUTTONS) $(id).disabled = false;
    if (saved) $("tank-ml").value = "";
  }

  function typed(added) {
    const ml = parseNumber($("tank-ml").value);
    bad = ml === null || !tank || ml < 0 || ml > tank.full_ml;
    if (bad) return redraw();
    return send(ml, added);
  }

  $("tank-full").onclick = () => (tank ? send(tank.full_ml, false) : ask());
  $("tank-added").onclick = () => typed(true);
  $("tank-holds").onclick = () => typed(false);

  return { loaded: ask(), redraw };
}
