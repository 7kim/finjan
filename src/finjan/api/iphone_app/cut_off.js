// The hour after which Finjan suggests decaf (#78), each person's own, on their iPhone.

import { t } from "../i18n/strings.js";

const FIRST = 5; // the hub's earliest cut-off; one holds past midnight until then

/** Show the panel. ``profile`` is this phone's person; ``call``, ``$`` and ``lang`` as in beans.js. */
export function showCutOff({ call, $, profile, lang }) {
  let hour = profile.caffeine_cut_off_hour ?? null;
  let note = null;

  function redraw() {
    $("cut-off-panel").hidden = profile.keeps_data === false;
    const choices = [null, ...Array.from({ length: 24 - FIRST }, (_, at) => at + FIRST)];
    $("cut-off-hour").replaceChildren(
      ...choices.map((choice) => {
        const option = document.createElement("option");
        option.value = choice === null ? "" : String(choice);
        option.textContent = choice === null ? t(lang(), "decaf.off") : `${choice}:00`;
        return option;
      }),
    );
    $("cut-off-hour").value = hour === null ? "" : String(hour);
    $("cut-off-note").textContent = note ? t(lang(), note) : "";
    $("cut-off-note").hidden = note === null;
  }

  async function save() {
    const picked = $("cut-off-hour").value;
    const chosen = picked === "" ? null : Number(picked);
    let answer = null;
    try {
      answer = await call(`/profiles/${encodeURIComponent(profile.id)}/caffeine-cut-off`, {
        method: "PUT",
        body: { hour: chosen },
      });
    } catch {
      answer = null;
    }
    if (answer?.ok) hour = chosen;
    note = answer?.ok ? "decaf.saved" : "beans.not_saved";
    redraw(); // after a failure this goes back to the hour the hub has
  }

  $("cut-off-hour").onchange = save;
  redraw();
  return { redraw };
}
