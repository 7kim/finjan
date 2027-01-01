// Dial in a bean (#93): three test cups that differ only in grind, a rating after each, and
// the best saved as the bean's own recipe. The hub plans the cups and keeps where it stands,
// so this only shows its answer. Each cup is a card, and Confirm opens the usual Confirm screen.

import { formatGrams, formatNumber, t } from "../i18n/strings.js";
import { cardLines } from "./chat.js";
import { SCORES, ratingPath } from "./rating.js";

const DIAL_IN = "/phone/dial-in";

/** One cup in words: its grind, and its rating once it has one. */
export function cupLine(cup, at, lang = "en") {
  const words = { number: at + 1, grind: formatNumber(cup.grind), score: cup.score };
  if (cup.score !== null) return t(lang, "dial_in.cup_rated", words);
  return t(lang, cup.brew_id === null ? "dial_in.cup_next" : "dial_in.cup_unrated", words);
}

/** The recipes a dial-in can start from. The hub says no to one that doesn't grind. */
export function startingRecipes(recipes) {
  return recipes.filter(({ brewable, dripper }) => brewable && ["omni", "other"].includes(dripper));
}

/** The screen. ``onBrew`` gets the cup to brew; the other arguments are as in chat.js. */
export function showDialIn({ call, $, lang, problem, onBrew }) {
  let owner = null;
  let state = null; // the hub's last answer: { dial_in }
  let bag = null; // the bag in use, or null
  let recipes = [];
  let picked = null;
  let saved = null; // the recipe the last dial-in ended in
  let note = null;
  let busy = false;

  function make(tag, props) {
    return Object.assign(document.createElement(tag), props);
  }

  function button(key, kind, tap, props = {}) {
    return make("button", {
      type: "button",
      className: `button ${kind}`,
      textContent: t(lang(), key),
      disabled: busy,
      onclick: tap,
      ...props,
    });
  }

  function words(text, className = "note") {
    return make("p", { className, dir: "auto", textContent: text });
  }

  function startParts() {
    if (!bag) return [words(t(lang(), "dial_in.no_bag"))];
    if (recipes.length === 0) return [words(t(lang(), "dial_in.no_recipe"))];
    const label = make("label", { className: "label", textContent: t(lang(), "dial_in.from") });
    label.htmlFor = "dial-in-recipe";
    const choice = make("select", { id: "dial-in-recipe", onchange: () => (picked = choice.value) });
    choice.append(
      ...recipes.map(({ id, name }) => make("option", { value: id, textContent: name })),
    );
    choice.value = picked;
    const field = make("div", { className: "field" });
    field.append(label, choice);
    return [
      words(t(lang(), "dial_in.bag", { name: bag.name, grams: formatGrams(bag.grams_left, lang()) })),
      field,
      button("dial_in.start", "primary", () =>
        change(DIAL_IN, { method: "POST", body: { recipe_id: picked } }),
      ),
    ];
  }

  function card(title, name, lines, confirm) {
    const box = make("div", { className: "card" });
    const list = make("ul", { className: "lines" });
    list.append(...lines.map((text) => make("li", { dir: "auto", textContent: text })));
    box.append(
      make("strong", { textContent: title }),
      make("span", { className: "usual-name", dir: "auto", textContent: name }),
      list,
      confirm,
    );
    return box;
  }

  function cupParts(found) {
    const list = make("ul", { className: "lines" });
    list.append(...found.cups.map((cup, at) => make("li", { textContent: cupLine(cup, at, lang()) })));
    const parts = [words(t(lang(), "dial_in.bean", { name: found.bean })), list];
    const last = found.cups.at(-1);
    if (found.next) {
      const { next } = found;
      const shown = { ...next, adjusts: next.by === 0 ? null : { setting: "grind", by: next.by } };
      const title = t(lang(), "dial_in.brew_cup", { number: found.cups.length, all: found.of });
      parts.push(
        bag?.id === found.bag_id
          ? card(title, next.name, cardLines(shown, lang()), button("card.confirm", "primary", () => onBrew(next)))
          : words(t(lang(), "dial_in.other_bag", { name: found.bean })),
      );
    } else if (found.best === null) {
      const scores = make("div", { className: "scores", role: "group" });
      scores.append(
        ...SCORES.map((score) =>
          button("rating.score_label", "secondary score", () => rate(last.brew_id, score), {
            textContent: String(score),
            ariaLabel: t(lang(), "rating.score_label", { score }),
          }),
        ),
      );
      parts.push(words(t(lang(), "dial_in.rate", { number: found.cups.length }), "label"), scores);
    } else {
      const { grind, score } = found.cups[found.best];
      const best = { number: found.best + 1, grind: formatNumber(grind), score };
      parts.push(
        card(t(lang(), "dial_in.save"), found.bean, [t(lang(), "dial_in.best", best)],
          button("card.confirm", "primary", save)),
      );
    }
    parts.push(
      button("dial_in.stop", "secondary", () => change(DIAL_IN, { method: "DELETE" })),
      words(t(lang(), "dial_in.stop_note")),
    );
    return parts;
  }

  function redraw() {
    const parts = [];
    if (saved) parts.push(words(t(lang(), "dial_in.saved", { name: saved.name })));
    if (state) parts.push(...(state.dial_in ? cupParts(state.dial_in) : startParts()));
    $("dial-in-body").replaceChildren(...parts);
    $("dial-in-message").textContent = note ? t(lang(), note) : "";
    $("dial-in-message").hidden = note === null;
  }

  /** One request. The answer, or null once the person was told why not. */
  async function ask(path, options) {
    const here = owner;
    let answer = null;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    if (owner !== here) return null;
    if (answer?.ok) return answer.data;
    const code = answer?.data?.error?.code;
    note = code === "dial_in_not_now" ? "hub.dial_in_not_now" : "chat.no_reply";
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
    return null;
  }

  async function during(work) {
    if (busy) return;
    busy = true;
    note = null;
    redraw();
    await work();
    busy = false;
    redraw();
  }

  const change = (path, options) =>
    during(async () => {
      saved = null;
      const answer = await ask(path, options);
      // What the hub refused may have moved on elsewhere, so show how it stands.
      if (answer) state = answer;
      else state = (await quietly(DIAL_IN)) ?? state;
    });

  const rate = (brewId, score) =>
    during(async () => {
      const rated = await ask(ratingPath(brewId), { method: "PUT", body: { score } });
      if (rated) state = (await ask(DIAL_IN)) ?? state;
    });

  const save = () =>
    during(async () => {
      const made = await ask(`${DIAL_IN}/recipe`, { method: "POST" });
      if (made) saved = made;
      state = (await quietly(DIAL_IN)) ?? state;
    });

  /** A read after a refusal, which leaves what the person was told in place. */
  async function quietly(path) {
    const told = note;
    const answer = await ask(path);
    note = told;
    return answer;
  }

  return {
    redraw,
    /** Read it all again: a cup may have been brewed or rated since. */
    open(profileId) {
      if (owner !== profileId) picked = state = null;
      owner = profileId;
      saved = null;
      return during(async () => {
        const [stock, list, found] = await Promise.all([
          ask("/beans"),
          ask(`/profiles/${encodeURIComponent(profileId)}/recipes`),
          ask(DIAL_IN),
        ]);
        bag = stock?.bags.find(({ in_use: inUse }) => inUse) ?? null;
        recipes = startingRecipes(list?.recipes ?? []);
        if (!recipes.some(({ id }) => id === picked)) picked = recipes[0]?.id ?? null;
        // Without all three, what shows could be wrong, so only the message does.
        state = stock && list && found ? found : null;
      });
    },
  };
}
