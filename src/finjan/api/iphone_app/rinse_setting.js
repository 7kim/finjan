// The filter rinse before each brew (#160), each person's own, on their iPhone.

import { formatNumber, t } from "../i18n/strings.js";

const CHOICES = [null, 45, 60, 75]; // the hub's amounts, in ml

/** Show the panel. ``profile`` is this phone's person; ``call``, ``$`` and ``lang`` as in beans.js. */
export function showRinseSetting({ call, $, profile, lang }) {
  let note = null;

  function redraw() {
    $("rinse-panel").hidden = profile.keeps_data === false;
    $("rinse-ml").replaceChildren(
      ...CHOICES.map((ml) => {
        const option = document.createElement("option");
        option.value = ml === null ? "" : String(ml);
        option.textContent = t(lang(), ml === null ? "rinse.off" : "rinse.ml", { ml: formatNumber(ml ?? 0) });
        return option;
      }),
    );
    $("rinse-ml").value = String(profile.rinse_ml ?? "");
    $("rinse-note").textContent = note ? t(lang(), note) : "";
    $("rinse-note").hidden = note === null;
  }

  async function save() {
    const picked = $("rinse-ml").value;
    const ml = picked === "" ? null : Number(picked);
    let answer = null;
    try {
      const path = `/profiles/${encodeURIComponent(profile.id)}/filter-rinse`;
      answer = await call(path, { method: "PUT", body: { ml } });
    } catch {
      answer = null;
    }
    if (answer?.ok) profile.rinse_ml = ml; // the Confirm screen offers it from now on
    note = answer?.ok ? "decaf.saved" : "beans.not_saved";
    redraw(); // after a failure this goes back to what the hub has
  }

  $("rinse-ml").onchange = save;
  redraw();
  return { redraw };
}
