// The filter rinse on the Confirm screen (#160), on both pages.
//
// The hub rinses (decision 0077). This offers it to a person who has it on, shows how it went,
// and holds Confirm back while the water runs: the coffee brews only after a new tap, once the
// cup is emptied and back. A tap is one request, never sent again by itself (NFR-04).

import { formatNumber, t } from "./strings.js";

const POLL_MS = 1000;
const PAPER_FILTERS = ["omni", "other"];

/** True when this recipe goes through a paper filter and the person has the rinse on. */
export function offersRinse(profile, recipe) {
  return Boolean(profile?.rinse_ml && recipe && PAPER_FILTERS.includes(recipe.dripper));
}

/**
 * Run the panel on a page. ``path(profile)`` is the page's own rinse route; ``requestView`` and
 * ``errorView`` are the page's own words for a brew request; ``onBusy(busy)`` locks
 * Confirm while the water runs.
 */
export function rinsePanel({ call, $, lang, path, newKey, requestView, errorView, onBusy, pollMs = POLL_MS }) {
  let profile = null;
  let recipe = null;
  let phase = "offer"; // offer, rinsing, done, failed
  let failed = null; // (lang) => the view of what went wrong

  function redraw() {
    // What became of a rinse shows on any recipe's screen: the cup must still be emptied.
    const offered = offersRinse(profile, recipe);
    $("rinse").hidden = phase === "offer" && !offered;
    const wrong = phase === "failed" ? failed(lang()) : null;
    const amount = formatNumber(profile?.rinse_ml ?? 0);
    $("rinse-text").textContent = wrong
      ? `${wrong.title}. ${wrong.message}`
      : t(lang(), `rinse.${phase}`, { ml: amount });
    $("rinse-start").hidden = phase === "rinsing" || phase === "done" || !offered;
    $("rinse-start").textContent = t(lang(), "rinse.start");
  }

  function move(to, words = null) {
    phase = to;
    failed = words;
    redraw();
    onBusy(phase === "rinsing");
    // Confirm is always in reach on a small phone, so "Empty the cup" must be in sight too.
    if (phase === "done") $("rinse").scrollIntoView?.({ block: "center" });
  }

  /** The Confirm screen opened for this person and recipe. A running rinse stays on screen. */
  function open(who, what) {
    profile = who;
    recipe = what;
    if (phase !== "rinsing") phase = "offer";
    redraw();
    onBusy(phase === "rinsing");
  }

  function follow(request) {
    const view = requestView(request, lang());
    if (!view.over) {
      setTimeout(() => poll(request.request_id), pollMs);
    } else if (view.kind === "finished") {
      move("done");
    } else {
      move("failed", (l) => requestView(request, l));
    }
  }

  async function poll(id) {
    try {
      const answer = await call(`/queue/${id}`);
      if (answer.ok && answer.data) return follow(answer.data);
      return move("failed", (l) => errorView(answer.status, answer.data, l));
    } catch {
      // Reading again is safe: it never starts anything.
      setTimeout(() => poll(id), pollMs);
      return undefined;
    }
  }

  async function start() {
    if (phase === "rinsing") return undefined;
    move("rinsing");
    try {
      const answer = await call(path(profile), {
        method: "POST",
        body: { filter_empty: true, dripper: recipe.dripper },
        headers: { "Idempotency-Key": newKey() },
        timeoutMs: 40000,
      });
      if (answer.ok && answer.data) return follow(answer.data);
      return move("failed", (l) => errorView(answer.status, answer.data, l));
    } catch {
      // It may be running: say so, and leave the machine to the person.
      return move("failed", (l) => ({
        title: t(l, "rinse.title"),
        message: t(l, "rinse.unreachable"),
      }));
    }
  }

  $("rinse-start").onclick = start;
  return { open, redraw, start, running: () => phase === "rinsing" };
}
