// The live brew panel of the Pi touchscreen and the iPhone app (#36, FR-04).
//
// Both surfaces show the running brew the same way, so it is written once,
// here, next to the words it uses: what the machine is doing, a ring that
// fills with the water poured in ml (decisions 0081 and 0082) and the time left as the machine reports them, and the temperature as the recipe's
// target, named as a target, because the machine never reports a measured
// one. The hub streams the status (decision 0022): when the machine stops
// reporting, the status goes stale and its readings are null, and the panel
// says so instead of showing old numbers. When the screen loses the hub
// itself, the panel says that too, and shows no numbers until the stream is
// back. See decision 0036.
//
// On the Pi's touchscreen anyone gets a Stop button for the running brew, since
// it is the one control everyone at the machine can reach. On a phone only the
// person whose brew it is gets one. The hub checks it again, and a stop is sent
// once, never retried (NFR-04).
//
// `liveView` is a plain function, so `node --test` checks it. `livePanel` draws
// it into the page's `live*` elements and listens to the hub's stream with the
// browser's own `EventSource`, which reconnects by itself.

import { formatMl, formatNumber, formatSeconds, hubText, t } from "./strings.js";

/** The hub's live brew stream (decision 0022). */
export const STREAM_PATH = "/api/v1/live-brew/stream";

const WATER_TEST = "rinse-water-test";

/** The recipe's target temperature for the pour, as words: never a measured one. */
export function targetText(target, lang = "en") {
  if (target === null || target === undefined) return t(lang, "live.not_reported");
  if (target === "room temperature") return t(lang, "live.room_temperature");
  if (target === "boiling point") return t(lang, "live.boiling_point");
  if (typeof target === "number") return t(lang, "unit.celsius", { value: formatNumber(target) });
  return String(target);
}

/** How many ml past a pour's end still counts as its end, as the readings are whole ml. */
const POUR_END_ML = 1;

/** What the machine is doing now, in a few words, from its own readings. */
export function stateKey({ pour, pours_ml: plan, water_ml: poured, grinding }) {
  if (pour === null || pour === undefined) return grinding ? "live.grinding" : "live.ready_soon";
  if (!plan || typeof poured !== "number") return "live.pouring";
  const end = plan.slice(0, pour).reduce((sum, ml) => sum + ml, 0);
  if (poured < end - POUR_END_ML) return "live.pouring";
  return pour < plan.length ? "live.resting" : "live.last_drops";
}

/** The water in the ring: each pour's ml and how much of it has poured. */
function ringView(status, lang) {
  const plan = status.pours_ml ?? (status.water_of_ml ? [status.water_of_ml] : null);
  if (!plan) return null;
  let left = status.water_ml ?? 0;
  const parts = plan.map((ml) => {
    const poured = Math.min(Math.max(left, 0), ml);
    left -= ml;
    return { ml, poured };
  });
  const total = plan.reduce((sum, ml) => sum + ml, 0);
  const before = status.pour === null || status.pour === undefined;
  const poured = status.water_ml ?? (before ? 0 : null);
  return {
    parts,
    busy: before,
    poured: poured === null ? "–" : formatNumber(Math.round(poured)),
    total: t(lang, "live.of", { total: formatMl(total, lang) }),
  };
}

const RADIUS = 86;
const ROUND = 2 * Math.PI * RADIUS;
const GAP = 24; // between two pours: the round ends take half of it

/** The ring as SVG: one arc for each pour, as long as its water, filled as it pours. */
export function ringSvg({ parts, busy }) {
  const gap = parts.length > 1 ? GAP : 0;
  const perMl = (ROUND - gap * parts.length) / parts.reduce((sum, { ml }) => sum + ml, 0);
  const arc = (name, length, from) =>
    `<circle class="${name}" cx="100" cy="100" r="${RADIUS}" ` +
    `stroke-dasharray="${length.toFixed(1)} ${ROUND.toFixed(1)}" stroke-dashoffset="${(-from).toFixed(1)}"/>`;
  let from = gap / 2;
  const tracks = [];
  const fills = [];
  for (const { ml, poured } of parts) {
    tracks.push(arc("track", ml * perMl, from));
    if (poured > 0) fills.push(arc("fill", poured * perMl, from));
    from += ml * perMl + gap;
  }
  const sweep = busy ? arc("sweep", ROUND / 6, 0) : "";
  return `<svg viewBox="0 0 200 200" aria-hidden="true"><g transform="rotate(-90 100 100)">${tracks.join("")}${fills.join("")}</g>${sweep}</svg>`;
}

function pourText(status, lang) {
  if (status.pour === null || status.pour === undefined) return null;
  if (status.pours) return t(lang, "live.pour", { pour: status.pour, pours: status.pours });
  return t(lang, "live.pour_only", { pour: status.pour });
}

/** A built-in brew's name in the screen's language, or the recipe's own. */
function brewName(status, lang) {
  if (status.recipe_id === WATER_TEST) return t(lang, "water_test.title");
  if (status.recipe_id?.startsWith("rinse-")) return t(lang, "rinse.title");
  return status.recipe_name ?? "";
}

function timeLeftText(status, lang) {
  if (status.seconds_left === null || status.seconds_left === undefined) {
    return t(lang, "live.not_reported");
  }
  const value = formatSeconds(status.seconds_left);
  return status.seconds_left_estimated ? t(lang, "live.about", { value }) : value;
}

/**
 * What the panel shows for one live status, or null when no brew is running.
 *
 * ``viewer`` is the profile looking at the screen: the person who tapped their
 * name on the Pi, or the phone's own person. On a phone only they get a Stop
 * button, and only for their own brew. ``anyone`` is for the Pi's touchscreen,
 * the one control everyone at the machine can reach: Stop shows for any
 * running brew, whoever tapped their name, or nobody. ``lost`` is true while the
 * screen can't hear the hub.
 */
export function liveView(status, lang = "en", { viewer = null, lost = false, anyone = false } = {}) {
  if (!status || status.phase !== "brewing") return null;
  const mine = anyone || (viewer !== null && viewer !== undefined && status.profile === viewer);
  const view = {
    brewId: status.brew_id ?? null,
    recipe: brewName(status, lang),
    canStop: mine && status.brew_id !== null && status.brew_id !== undefined,
    stopHint: null,
    stale: false,
    staleTitle: null,
    staleMessage: null,
    ring: null,
    state: null,
    pour: null,
    rows: [],
  };
  if (!mine) view.stopHint = t(lang, viewer ? "live.not_yours" : "live.tap_name_to_stop");
  if (lost || status.stale) {
    // No numbers at all: old ones would read as current (FR-04).
    view.stale = true;
    view.staleTitle = t(lang, lost ? "live.lost_title" : "live.stale_title");
    view.staleMessage = t(lang, lost ? "live.lost_message" : "live.stale_message");
    return view;
  }
  if (status.recipe_id?.startsWith("blind-")) {
    // A blind taste test (#102): the hub sends no numbers, as they would tell the cups apart.
    view.pour = t(lang, "live.blind");
    return view;
  }
  if (status.recipe_id === WATER_TEST) return view; // its name says it all
  view.ring = ringView(status, lang);
  view.state = t(lang, stateKey(status));
  view.pour = pourText(status, lang);
  view.rows = [
    { label: t(lang, "live.time_left"), value: timeLeftText(status, lang) },
    { label: t(lang, "live.target"), value: targetText(status.target_temperature, lang) },
  ];
  return view;
}

/** The line under Stop after a tap: sent, or why it wasn't, in the screen's language. */
export function stopNote(answer, lang = "en") {
  if (answer === null) return { text: t(lang, "live.stop_unreachable"), again: true };
  if (answer.ok) return { text: t(lang, "live.stop_sent"), again: false };
  const error = answer.data?.error;
  if (!error) return { text: t(lang, "view.error_status", { status: answer.status }), again: true };
  // A stop the machine didn't take can be tapped again by the person; nothing retries it.
  return {
    text: hubText(lang, `hub.${error.code}`, error.message),
    again: error.code === "brew_not_stopped",
  };
}

/**
 * The live panel on a page with the elements `live`, `live-recipe`, `live-ring`,
 * `live-arcs`, `live-water`, `live-total`, `live-state`, `live-pour`, `live-readings`, `live-stale`, `live-hint`, `live-note` and `stop`.
 *
 * ``call(path, options)`` is the page's own call to the hub, which sends its
 * surface; it resolves to ``{ok, status, data}`` and throws when the hub can't be
 * reached. ``lang()`` and ``viewer()`` give the language and the profile looking
 * now. ``stopPath(brewId, viewer, owner)`` is the surface's own stop route, with
 * ``owner`` the running brew's own profile. ``anyoneCanStop`` is true on the Pi
 * (see :func:`liveView`). ``shown()``
 * is false while the page shouldn't show a brew at all, such as before a phone
 * has signed in.
 */
export function livePanel({
  $,
  doc,
  call,
  lang,
  viewer,
  stopPath,
  anyoneCanStop = false,
  shown = () => true,
  EventSourceImpl,
}) {
  const panel = {
    status: null,
    lost: false,
    note: null, // { brewId, key: () => text, again }
    stopping: false,
    drawn: null, // the ring's arcs, as last drawn
    source: null,
  };

  function say(id, text) {
    // The same words again would be read out again.
    if ($(id).textContent !== (text ?? "")) $(id).textContent = text ?? "";
    $(id).hidden = text === null;
  }

  function redraw() {
    const view = shown()
      ? liveView(panel.status, lang(), { viewer: viewer(), lost: panel.lost, anyone: anyoneCanStop })
      : null;
    $("live").hidden = view === null;
    if (view === null) return;
    $("live-recipe").textContent = view.recipe;
    $("live-recipe").dir = "auto"; // a recipe's own name keeps its own direction
    const svg = view.ring === null ? "" : ringSvg(view.ring);
    // Only when it changed, so its turning arc doesn't start over with each reading.
    if (panel.drawn !== svg) $("live-arcs").innerHTML = svg;
    panel.drawn = svg;
    $("live-ring").hidden = view.ring === null;
    $("live-water").textContent = view.ring?.poured ?? "";
    $("live-total").textContent = view.ring?.total ?? "";
    say("live-state", view.state);
    say("live-pour", view.pour);
    const rows = view.rows.flatMap((row) => {
      const label = doc.createElement("dt");
      label.textContent = row.label;
      const value = doc.createElement("dd");
      value.textContent = row.value;
      return [label, value];
    });
    $("live-readings").replaceChildren(...rows);
    $("live-readings").hidden = rows.length === 0;
    $("live-stale").textContent = view.stale ? `${view.staleTitle}. ${view.staleMessage}` : "";
    $("live-stale").hidden = !view.stale;
    $("live-hint").textContent = view.stopHint ?? "";
    $("live-hint").hidden = view.stopHint === null;
    const note = panel.note !== null && panel.note.brewId === view.brewId ? panel.note : null;
    $("live-note").textContent = note ? note.text(lang()) : "";
    $("live-note").hidden = note === null;
    $("stop").hidden = !view.canStop || (note !== null && !note.again && !panel.stopping);
    $("stop").disabled = panel.stopping;
  }

  function heard(status) {
    if (!status || typeof status !== "object") return;
    const older = panel.status !== null && status.sequence < panel.status.sequence && !panel.lost;
    if (older) return;
    panel.status = status;
    panel.lost = false;
    redraw();
  }

  function lostTheHub() {
    // The browser reconnects by itself; the first event back is the status now.
    panel.lost = true;
    redraw();
  }

  /** Send one stop, and give its note. Null when there is no brew here to stop. */
  async function tapStop() {
    const view = liveView(panel.status, lang(), { viewer: viewer(), anyone: anyoneCanStop });
    const owner = panel.status?.profile ?? null;
    if (!view || !view.canStop || panel.stopping) return null;
    const brewId = view.brewId;
    panel.stopping = true;
    panel.note = { brewId, text: (l) => t(l, "live.stopping"), again: false };
    redraw(); // the tap shows at once (NFR-19)
    let answer = null;
    try {
      answer = await call(stopPath(brewId, viewer(), owner), { method: "POST" });
    } catch {
      answer = null;
    }
    panel.stopping = false;
    const again = stopNote(answer, lang()).again;
    panel.note = { brewId, text: (l) => stopNote(answer, l).text, again };
    redraw();
    return panel.note;
  }

  function start() {
    const Impl = EventSourceImpl ?? globalThis.EventSource;
    if (typeof Impl !== "function") return; // no stream here: the panel stays hidden
    panel.source = new Impl(STREAM_PATH);
    panel.source.onmessage = (event) => {
      try {
        heard(JSON.parse(event.data));
      } catch {
        // Not a status: keep the last one.
      }
    };
    panel.source.onerror = lostTheHub;
  }

  $("stop").addEventListener("click", tapStop);
  return { start, redraw, heard, lostTheHub, tapStop, status: () => panel.status };
}
