// Rate the cup in one tap after it brews, or skip (#55, FR-29, decision 0034).
//
// Once a brew has finished, the progress screen shows five scores, 1 to 5, and
// Skip. One tap on a score saves it for the brew's own profile, the person who
// brewed it; a second tap changes it. Skip only hides the scores: nothing is
// sent, and nothing waits on a rating, so the next brew starts as before. The
// guest keeps no ratings, so it is never asked.
//
// The same module is in ../pi_screen/rating.js; this one uses the phone's own route,
// which takes the profile from the phone's sign-in, so a phone rates only its own cups.

import { t } from "../i18n/strings.js";

/** The scores a cup can get, lowest first. */
export const SCORES = [1, 2, 3, 4, 5];

/** True for a brew whose cup can be rated now: it finished, and it isn't the guest's. */
export function canRate(brew) {
  return Boolean(brew) && Number.isInteger(brew.id) && brew.status === "finished" && brew.profile !== "guest";
}

/** The hub path that saves the cup's score, from this phone: only its own profile's brews. */
export function ratingPath(brewId) {
  return `/phone/brews/${encodeURIComponent(brewId)}/rating`;
}

/** The line under the scores: saving, saved or not saved. ``null`` before a tap. */
export function ratingNote(status, score, lang = "en") {
  if (status === "saving") return t(lang, "rating.saving");
  if (status === "saved") return t(lang, "rating.saved", { score });
  if (status === "failed") return t(lang, "rating.not_saved");
  return null;
}

// Skip is wired once; it hides whichever offer is on screen now.
const skips = new WeakMap();

function wireSkip(button, hide) {
  if (!skips.has(button)) button.addEventListener("click", () => skips.get(button)());
  skips.set(button, hide);
}

/**
 * Offer to rate ``brew``'s cup in the rating panel of the result screen.
 *
 * ``call`` is the screen's own call to the hub API, ``$`` finds an element by
 * id, and ``lang`` gives the screen's language now. The answer's ``redraw``
 * shows the panel again in a new language, and ``hide`` takes it away, as for
 * the next brew. For a brew that can't be rated the panel stays hidden.
 */
export function showRating({ call, $, brew, lang, path = ratingPath }) {
  const panel = $("rating");
  let score = null; // the score tapped last
  let status = "idle"; // idle, saving, saved or failed
  let taps = 0; // only the newest tap's answer counts

  function render() {
    const buttons = SCORES.map((choice) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary score";
      button.textContent = String(choice);
      button.setAttribute("aria-label", t(lang(), "rating.score_label", { score: choice }));
      button.setAttribute("aria-pressed", String(choice === score));
      button.addEventListener("click", () => rate(choice));
      return button;
    });
    $("rating-scores").replaceChildren(...buttons);
    const note = ratingNote(status, score, lang());
    $("rating-note").textContent = note ?? "";
    $("rating-note").hidden = note === null;
  }

  async function rate(choice) {
    const tap = ++taps;
    score = choice;
    status = "saving";
    render(); // the tapped score shows at once (NFR-19)
    let answer;
    try {
      answer = await call(path(brew.id), { method: "PUT", body: { score: choice } });
    } catch {
      answer = null;
    }
    if (tap !== taps || panel.hidden) return; // a newer tap, or Skip, came since
    status = answer?.ok ? "saved" : "failed";
    render();
  }

  function hide() {
    taps += 1;
    panel.hidden = true;
  }

  if (!canRate(brew)) {
    hide();
    return { brewId: brew?.id ?? null, redraw() {}, hide };
  }
  wireSkip($("rating-skip"), hide);
  render();
  panel.hidden = false;
  return { brewId: brew.id, redraw: () => !panel.hidden && render(), hide, rate };
}
