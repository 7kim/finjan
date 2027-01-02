// The water left in the tank on the iPhone (#252): the hub counts it, so there is nothing to tap.

import { t, tankLeft } from "../i18n/strings.js";

/** The panel. ``load()`` reads the hub's estimate, in cups of this person's usual. */
export function showTank({ call, $, profileId, lang }) {
  let tank = null; // the hub's last answer
  let unread = false;

  function redraw() {
    $("tank-left").textContent = tankLeft(tank, lang());
    $("tank-message").textContent = unread ? t(lang(), "tank.unread") : "";
    $("tank-message").hidden = !unread;
  }

  async function load() {
    let answer = null;
    try {
      answer = await call(`/tank?profile_id=${encodeURIComponent(profileId)}`);
    } catch {
      answer = null;
    }
    unread = !(answer?.ok && answer.data);
    if (!unread) tank = answer.data;
    redraw();
  }

  return { load, redraw };
}
