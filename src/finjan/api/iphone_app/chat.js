// The chat with Gahwaji (#69). The conversation lives only in this page: the hub keeps none
// of it, so each question goes with the turns before it. "New chat" and closing Finjan forget it.
//
// What Gahwaji would do comes as a card (#71). Only a tap on Confirm does it, and the hub does
// what its own copy of the card says.

import { decafLine, decafPath } from "../i18n/decaf.js";
import { recipeLines } from "../i18n/recipe_lines.js";
import { cupInPlace, formatGrams, formatNumber, plainDay, queueLine, t } from "../i18n/strings.js";
import { newIdempotencyKey, tooSoon } from "./logic.js";

const ANSWER_MS = 70000; // the hub gives up on a slow AI before this
const MOST_TURNS = 21; // the hub takes no more, and the first is always the person's
const MOST_TEXT = 19000; // the hub takes 20,000, and a card's note goes with it
const PROBLEMS = {
  ai_not_connected: "hub.ai_not_connected",
  ai_key_refused: "chat.key_refused",
  ai_limit_reached: "chat.limit_reached",
  ai_unavailable: "hub.ai_unavailable",
  no_usual: "hub.no_usual",
  recipe_not_brewable: "hub.recipe_not_brewable",
  brew_not_stopped: "hub.brew_not_stopped",
  card_closed: "hub.card_closed",
  undo_too_late: "hub.undo_too_late",
};

/** No AI answered: the Pi's own commands still work, and Gahwaji says which (#90). */
const OFFLINE = ["ai_not_connected", "ai_key_refused", "ai_limit_reached", "ai_unavailable"].map(
  (code) => PROBLEMS[code],
);

/** What the hub answered by itself, with no AI (#90). */
function commandText({ did, queue }, lang) {
  if (did !== "next") return t(lang, `chat.${did}`);
  return queueLine(queue, lang) ?? t(lang, "chat.next_none");
}

/** Gahwaji's skills (#72). One with no blanks opens its own screen, or waits for its ticket. */
export const SKILLS = [
  { id: "coffee", blanks: ["recipe"] },
  { id: "picks", opens: true }, // its own screen (#95), so it needs no AI
  { id: "recipe", blanks: ["beans", "taste"] },
  { id: "taste", blanks: ["recipe", "fault"] }, // the recipe coach (#92)
  { id: "dial_in", opens: true }, // its own screen (#93), so it needs no AI
  { id: "beans", blanks: ["weight", "name", "roasted"] },
  { id: "schedule" }, // #65
  { id: "report", opens: true }, // its own screen (#96), so it needs no AI
  { id: "care", blanks: ["task"] },
  { id: "problem", blanks: ["what"] },
];

/** A skill's sentence cut at its blanks: text, then a blank's name, then text, and so on. */
export function sentenceParts(id, lang = "en") {
  return t(lang, `skill.${id}.sentence`).split(/\{(\w+)\}/);
}

/** The coach's one change in words (#92), such as "Only the grind changes: 50 to 47, finer". */
function adjustLine({ adjusts: { setting, by }, recipe }, lang) {
  const now = recipe[setting]; // a temperature has none: every pour moves
  return t(lang, `card.adjust_${setting}_${by < 0 ? "down" : "up"}`, {
    by: formatNumber(Math.abs(by)),
    was: formatNumber(now - by),
    now: formatNumber(now),
  });
}

/** Everything a card would brew or save, in words: what the person says yes to. */
export function cardLines(card, lang = "en") {
  if (card.bag) {
    const { weight_g: weight, origin, roast_date: roasted, price, rest_from_days: from } = card.bag;
    return [
      formatGrams(weight, lang),
      origin && t(lang, "card.origin", { origin }),
      roasted && t(lang, "beans.roasted", { date: plainDay(roasted, lang) }),
      price !== null && t(lang, "card.price", { price }),
      from !== null && t(lang, "card.rest", { from, to: card.bag.rest_to_days }),
    ].filter(Boolean);
  }
  if (!card.recipe) return []; // a taste note is all in the card's name
  const { recipe } = card;
  const steps = ["save", "sync", "ready", "brew"];
  return [
    card.adjusts && adjustLine(card, lang),
    ...(card.then_brew ? steps.map((step) => t(lang, `card.step_${step}`)) : []),
    ...recipeLines(recipe, card.water_ml, lang, card.one_time),
  ].filter(Boolean);
}

/** What Gahwaji is told became of its card. It is never shown, so it stays in English. */
function cardNote({ card, fate }) {
  const became = fate === "unsynced" ? "saved, but not in xBloom, so not brewed" : fate;
  return `[Finjan card: ${card.action} "${card.name}", ${became}]`;
}

/** The chat. ``call``, ``$`` and ``lang`` as in beans.js; ``problem`` shows a lost sign-in. */
export function showChat({ call, $, lang, problem, onBrew = () => {}, onSaved = () => {}, onOpen = () => {} }) {
  let owner = null; // whose conversation this is
  let turns = [];
  let waiting = false;
  let note = null;
  let menu = true; // the skill buttons show
  let skill = null; // the one whose sentence shows
  let drawn = null; // that sentence, as it stands on the page
  let parts = [];
  let shownAt = 0; // when the newest card came on screen, or last moved

  function button(key, kind, tap) {
    const made = document.createElement("button");
    made.type = "button";
    made.className = `button ${kind}`;
    made.textContent = t(lang(), key);
    made.disabled = Boolean(waiting);
    made.onclick = tap;
    return made;
  }

  /** What the person says is in place with this card's Confirm (decision 0085). */
  function inPlace(card) {
    const title = document.createElement("strong");
    title.textContent = t(lang(), "ready.legend");
    const list = document.createElement("ul");
    list.className = "lines";
    const ice = card.recipe?.ice_g;
    for (const words of [t(lang(), "ready.beans"), t(lang(), "ready.filter"), cupInPlace(ice, lang())]) {
      const line = document.createElement("li");
      line.textContent = words;
      list.append(line);
    }
    return [title, list];
  }

  // ``fate``: waiting, confirmed, unsynced, stopped or undone. Only the person's taps change it.
  function cardBox(turn) {
    const { card, fate } = turn;
    const box = document.createElement("div");
    box.className = fate === "waiting" ? "card" : "card over";
    const what = document.createElement("strong");
    what.dir = "auto";
    what.textContent = card.changes
      ? t(lang(), "card.change", { name: card.changes })
      : t(lang(), card.then_brew ? "card.save_and_brew" : `card.${card.action}`);
    const name = document.createElement("span");
    name.className = "usual-name";
    name.dir = "auto";
    name.textContent = card.name;
    const lines = document.createElement("ul");
    lines.className = "lines";
    lines.append(
      ...cardLines(card, lang()).map((text) => {
        const line = document.createElement("li");
        line.dir = "auto";
        line.textContent = text;
        return line;
      }),
    );
    box.append(what, name, lines);
    if (fate === "waiting") {
      const decaf = decafLine(turn.decaf, lang());
      if (decaf) {
        const late = document.createElement("p");
        late.className = "note";
        late.dir = "auto";
        late.textContent = decaf;
        box.append(late);
      }
      if (card.action === "brew") box.append(...inPlace(card));
      box.append(
        button("card.confirm", "primary", () => confirm(turn)),
        button("card.stop", "secondary", () => settle(turn, "stopped")),
      );
      return box;
    }
    const state = document.createElement("p");
    state.className = "note";
    const brewed = fate === "confirmed" && card.action === "brew";
    state.textContent = t(lang(), brewed ? "card.confirmed_brew" : `card.${fate}`);
    box.append(state);
    if (turn.canUndo) box.append(button("card.undo", "secondary", () => undo(turn)));
    return box;
  }

  function settle(turn, fate, canUndo = false) {
    turn.fate = fate;
    turn.canUndo = canUndo;
    note = null;
    redraw();
  }

  /** One request about a card. The answer, or null once the person was told why not. */
  async function act(path, options) {
    if (waiting) return null;
    const here = owner;
    waiting = "card.working";
    note = null;
    redraw();
    let answer = null;
    try {
      answer = await call(path, { method: "POST", timeoutMs: ANSWER_MS, ...options });
    } catch {
      answer = null;
    }
    if (owner !== here) return null;
    waiting = false;
    if (answer?.ok) return answer;
    note = PROBLEMS[answer?.data?.error?.code] ?? "chat.no_reply";
    redraw();
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
    return null;
  }

  /** After the caffeine cut-off, a brew card says so (#78). Confirm never waits for this. */
  async function suggestDecaf(turn) {
    const { card } = turn;
    shownAt = performance.now();
    if (card?.action !== "brew" || !card.recipe_id) return;
    let answer = null;
    try {
      answer = await call(decafPath(owner, card.recipe_id));
    } catch {
      return; // only a suggestion
    }
    if (turn.fate !== "waiting" || !answer.ok || !answer.data?.suggest) return;
    turn.decaf = answer.data;
    shownAt = performance.now(); // the line moves the buttons: a late tap on Stop is no yes
    redraw();
  }

  async function confirm(turn) {
    if (turn.card.action === "brew") return tooSoon(shownAt) ? undefined : onBrew(turn.card);
    turn.key ??= newIdempotencyKey(); // a second try after no reply saves nothing twice
    const answer = await act(`/phone/cards/${turn.card.id}/confirm`, {
      body: {},
      headers: { "Idempotency-Key": turn.key },
    });
    if (!answer) return undefined;
    if (turn.card.then_brew) return goOn(turn, answer.data);
    settle(turn, "confirmed", answer.data.can_undo);
    return saved(turn);
  }

  /** "Save it and brew it" (#76): once saved and in xBloom, the brew's own card takes over. */
  function goOn(turn, { next, can_undo: canUndo }) {
    if (!next) return settle(turn, "unsynced", canUndo);
    turn.text = [turn.text, t(lang(), "card.saved_synced")].filter(Boolean).join("\n");
    turn.card = next;
    settle(turn, "waiting"); // the brew waits for its own Confirm
    suggestDecaf(turn);
    return undefined;
  }

  async function undo(turn) {
    if (!(await act(`/phone/cards/${turn.card.id}/undo`, {}))) return;
    settle(turn, "undone");
    saved(turn);
  }

  /** The list of what Gahwaji remembers is read again when a card changed it (#74). */
  function saved({ card }) {
    if (card.action === "remember_taste") onSaved();
  }

  function pick(id) {
    menu = id === null;
    skill = id;
    redraw();
    if (id !== null) parts.find((part) => part.blank)?.focus?.();
  }

  function drawSkills() {
    $("skills").hidden = !menu;
    $("skills").replaceChildren(
      ...SKILLS.map(({ id, blanks, opens }) => {
        const made = button(`skill.${id}`, "secondary", () => (opens ? onOpen(id) : pick(id)));
        if (!blanks && !opens) {
          made.textContent = t(lang(), "skill.coming", { name: t(lang(), `skill.${id}`) });
          made.disabled = true;
        }
        return made;
      }),
    );
    $("skills-open").hidden = menu;
    $("skills-open").disabled = Boolean(waiting);
    $("skill-form").hidden = skill === null;
    const wanted = skill && `${skill} ${lang()}`;
    if (wanted === drawn) return; // what was typed in the blanks stays
    drawn = wanted;
    parts = skill === null ? [] : sentenceParts(skill, lang()).map((text, at) => {
      if (at % 2 === 0) {
        const words = document.createElement("span");
        words.textContent = text;
        return words;
      }
      const blank = document.createElement("input");
      blank.blank = true;
      blank.type = "text";
      blank.required = true;
      blank.maxLength = 200;
      blank.dir = "auto";
      blank.placeholder = t(lang(), `skill.${skill}.${text}`);
      blank.ariaLabel = blank.placeholder;
      blank.size = blank.placeholder.length;
      blank.value = "";
      return blank;
    });
    $("skill-sentence").replaceChildren(...parts);
  }

  function redraw() {
    drawSkills();
    const shown = turns.map((turn) => {
      const { role, text } = turn;
      const item = document.createElement("li");
      item.className = `turn ${role}`;
      const who = document.createElement("span");
      who.className = "label";
      who.textContent = t(lang(), role === "user" ? "chat.you" : "surface.gahwaji");
      const said = document.createElement("p");
      said.dir = "auto";
      said.textContent = text;
      item.append(who);
      if (text) item.append(said);
      if (turn.card) item.append(cardBox(turn));
      return item;
    });
    $("chat-turns").replaceChildren(...shown);
    $("chat-empty").hidden = turns.length > 0;
    $("chat-new").hidden = turns.length === 0;
    $("chat-wait").textContent = waiting ? t(lang(), waiting) : "";
    const lines = [note, OFFLINE.includes(note) && "chat.offline"].filter(Boolean);
    $("chat-message").textContent = lines.map((key) => t(lang(), key)).join(" ");
    $("chat-message").hidden = note === null;
    for (const id of ["chat-text", "chat-send"]) $(id).disabled = Boolean(waiting);
    return shown.at(-1);
  }

  function forget() {
    turns = [];
    waiting = false;
    note = null;
    menu = true;
    skill = null;
    $("chat-text").value = "";
    redraw();
  }

  function send(event) {
    event.preventDefault();
    return ask($("chat-text").value.trim());
  }

  /** The filled-in sentence is a question like any other. */
  function sendSkill(event) {
    event.preventDefault();
    if (parts.some((part) => part.blank && !part.value.trim())) return undefined;
    return ask(parts.map((part) => (part.blank ? part.value.trim() : part.textContent)).join(""));
  }

  async function ask(text) {
    if (!text || waiting) return;
    menu = false;
    skill = null;
    // A new question closes a card nobody confirmed, so an old one is never tapped by mistake.
    for (const turn of turns) if (turn.fate === "waiting") turn.fate = "stopped";
    const asked = [...turns, { role: "user", text }];
    turns = asked;
    waiting = "chat.thinking";
    note = null;
    $("chat-text").value = "";
    redraw()?.scrollIntoView?.({ block: "nearest" });
    const messages = asked
      .slice(-MOST_TURNS)
      .map((turn) => ({
        role: turn.role,
        text: [turn.text.slice(0, MOST_TEXT), turn.card && cardNote(turn)].filter(Boolean).join("\n"),
      }));
    let answer = null;
    try {
      answer = await call("/phone/chat", { method: "POST", body: { messages }, timeoutMs: ANSWER_MS });
    } catch {
      answer = null;
    }
    // A new chat, or another person, since: this answer belongs to neither.
    if (turns !== asked) return;
    waiting = false;
    if (answer?.ok) {
      const { card, did } = answer.data;
      const said = did ? commandText(answer.data, lang()) : answer.data.text;
      turns = [...asked, { role: "assistant", text: said, card, fate: card ? "waiting" : null }];
      redraw()?.scrollIntoView?.({ block: "start" });
      suggestDecaf(turns.at(-1));
      return;
    }
    // The question goes back in the box, so sending again asks it once.
    turns = asked.slice(0, -1);
    $("chat-text").value = text;
    note = PROBLEMS[answer?.data?.error?.code] ?? "chat.no_reply";
    redraw();
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
  }

  $("chat-form").onsubmit = send;
  $("skill-form").onsubmit = sendSkill;
  $("skills-open").onclick = () => pick(null);
  $("chat-new").onclick = forget;
  return {
    redraw,
    /** Show this person's conversation. Another person's on the same phone is forgotten. */
    open(profileId) {
      if (owner !== profileId) forget();
      owner = profileId;
      shownAt = performance.now();
      redraw();
    },
    forget,
    /** The hub took the brew this card offered. */
    confirmed(cardId) {
      const turn = turns.find(({ card }) => card?.id === cardId);
      if (turn) turn.fate = "confirmed";
    },
  };
}
