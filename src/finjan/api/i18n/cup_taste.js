// How a cup tasted (#178, decision 0064), the same on the Pi and the iPhone.
//
// Four tastes, each scored 1 to 5 in one tap, or skipped. Only what the person taps is
// sent: a taste nobody scored stays null, never a number. Nothing waits on it. The
// same rows show under a finished cup and in the person's last cups, to change later.

import { showGraph } from "./brew_graph.js";
import { formatDay, t } from "./strings.js";

export const TASTES = ["sweetness", "acidity", "bitterness", "body"];
const SCORES = [1, 2, 3, 4, 5];

const make = (tag, props) => Object.assign(document.createElement(tag), props);

/** The scored tastes in words, such as "Sweetness 4 · Body 2". Empty when none is. */
export function tasteLine(taste, lang = "en") {
  return TASTES.filter((name) => taste[name] !== null)
    .map((name) => `${t(lang, `cup_taste.${name}`)} ${taste[name]}`)
    .join(" · ");
}

/**
 * The four rows, drawn into ``box`` with a line under them in ``note``. ``taste`` is what
 * the hub has. ``saved`` is told what it has after each save.
 */
function tasteRows({ box, note, call, path, taste, lang, clear, saved = () => {} }) {
  const chosen = { ...taste };
  let status = null; // the key of the line under the rows
  let saving = false;
  let changed = false;

  function redraw() {
    const rows = TASTES.map((name) => {
      const label = t(lang(), `cup_taste.${name}`);
      const button = (text, spoken, value) => {
        const made = make("button", { type: "button", className: "button secondary", textContent: text });
        made.setAttribute("aria-label", `${label}: ${spoken}`);
        if (value !== null) made.setAttribute("aria-pressed", String(chosen[name] === value));
        made.addEventListener("click", () => choose(name, value));
        return made;
      };
      const row = make("div", { className: "taste-row" });
      row.setAttribute("role", "group");
      row.setAttribute("aria-label", label);
      const scores = make("div", { className: "scores" });
      scores.append(...SCORES.map((n) => button(String(n), t(lang(), "rating.score_label", { score: n }), n)));
      const skip = button(t(lang(), clear), t(lang(), clear), null);
      skip.disabled = chosen[name] === null;
      row.append(make("span", { className: "taste-name", textContent: label }), scores, skip);
      return row;
    });
    box.replaceChildren(...rows);
    note.textContent = status ? t(lang(), status) : "";
    note.hidden = status === null;
  }

  function choose(name, value) {
    chosen[name] = value;
    changed = true;
    status = "cup_taste.saving";
    redraw(); // the tapped score shows at once (NFR-19)
    return save();
  }

  // One save at a time, always with all four, so quick taps can't arrive out of order.
  async function save() {
    if (saving) return;
    saving = true;
    let answer = null;
    while (changed) {
      changed = false;
      try {
        answer = await call(path, { method: "PUT", body: { ...chosen } });
      } catch {
        answer = null;
      }
    }
    saving = false;
    status = answer?.ok ? "cup_taste.saved" : "cup_taste.not_saved";
    if (answer?.ok) saved({ ...chosen });
    redraw();
  }

  redraw();
  return { redraw };
}

const NONE = Object.fromEntries(TASTES.map((name) => [name, null]));

/** Offer the rows under a finished ``brew`` in `cup-taste`, with Skip for all of it. */
export function offerTaste({ call, $, brew, lang, path }) {
  const box = $("cup-taste-rows");
  const rows = tasteRows({ box, note: $("cup-taste-note"), call, path, taste: NONE, lang, clear: "rating.skip" });
  const hide = () => {
    $("cup-taste").hidden = true;
  };
  $("cup-taste-skip").onclick = hide;
  $("cup-taste").hidden = false;
  return { brewId: brew.id, redraw: rows.redraw, hide };
}

/**
 * The person's last cups in `cups-list`, each with its scores and a button to change them.
 * ``cupsPath()`` and ``tastePath(brewId)`` are the surface's own routes.
 */
export function cupsList({ call, $, lang, cupsPath, tastePath }) {
  let cups = null; // the hub's last answer
  let unread = false;
  let open = null; // the brew id whose rows show
  let graphed = null; // the brew id whose graph shows (#172)
  let asked = 0; // only the newest person's answer counts
  let drawn = null; // the language on screen

  function item(cup) {
    const card = make("li", { className: "cup" });
    const facts = [formatDay(cup.brewed_at, lang())];
    if (cup.bean) facts.push(cup.bean);
    if (cup.score !== null) facts.push(t(lang(), "recipe.rated", { rating: cup.score }));
    const taste = make("span", { className: "detail" });
    const scored = () => {
      taste.textContent = tasteLine(cup.taste, lang()) || t(lang(), "cup_taste.none");
    };
    scored();
    const toggle = make("button", {
      type: "button",
      className: "button secondary",
      textContent: t(lang(), open === cup.brew_id ? "cup_taste.close" : "cup_taste.change"),
    });
    toggle.setAttribute("aria-expanded", String(open === cup.brew_id));
    toggle.addEventListener("click", () => {
      open = open === cup.brew_id ? null : cup.brew_id;
      redraw();
    });
    card.append(
      make("span", { className: "name", dir: "auto", textContent: cup.recipe }),
      make("span", { className: "detail", dir: "auto", textContent: facts.join(" · ") }),
      taste,
      toggle,
    );
    if (open === cup.brew_id) {
      const box = make("div", { className: "taste-rows" });
      const note = make("p", { className: "note" });
      note.setAttribute("role", "status");
      card.append(box, note);
      tasteRows({
        box,
        note,
        call,
        path: tastePath(cup.brew_id),
        taste: cup.taste,
        lang,
        clear: "cup_taste.remove",
        saved: (now) => {
          cup.taste = now;
          scored();
        },
      });
    }
    if (cup.has_graph) card.append(...graphOf(cup));
    return card;
  }

  function graphOf(cup) {
    const shown = graphed === cup.brew_id;
    const toggle = make("button", {
      type: "button",
      className: "button secondary",
      textContent: t(lang(), shown ? "graph.close" : "graph.open"),
    });
    toggle.setAttribute("aria-expanded", String(shown));
    toggle.addEventListener("click", () => {
      graphed = shown ? null : cup.brew_id;
      redraw();
    });
    if (!shown) return [toggle];
    const box = make("div", { className: "graph" });
    const others = cups.filter((one) => one.has_graph && one !== cup);
    showGraph({ box, call, lang: lang(), path: (id) => `${cupsPath()}/${id}/graph`, cup, others });
    return [toggle, box];
  }

  function redraw() {
    drawn = lang();
    $("cups-list").replaceChildren(...(cups ?? []).map(item));
    $("cups-message").textContent = unread
      ? t(lang(), "cup_taste.unread")
      : cups?.length === 0
        ? t(lang(), "cup_taste.no_cups")
        : "";
    $("cups-message").hidden = !unread && cups?.length !== 0;
  }

  /** Read the cups again. The last person's go first, so nobody sees another's. */
  async function load() {
    const mine = ++asked;
    cups = null;
    unread = false;
    open = null;
    graphed = null;
    redraw();
    let answer = null;
    try {
      answer = await call(cupsPath());
    } catch {
      answer = null;
    }
    if (mine !== asked) return;
    cups = answer?.ok && answer.data ? answer.data.cups : null;
    unread = cups === null;
    redraw();
  }

  // The iPhone redraws its home every few seconds: only a new language matters here, and
  // drawing again would take away a score that is being saved.
  return { load, redraw: () => drawn !== lang() && redraw() };
}
