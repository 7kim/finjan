// The blind taste test (#102): two of the person's recipes in a hidden order, a rating for
// each, then which was which. The hub picks the order and never sends it here, so this screen
// can't give it away. Each cup's button opens the usual Confirm screen.

import { t } from "../i18n/strings.js";
import { SCORES, ratingPath } from "./rating.js";

const BLIND_TEST = "/phone/blind-test";

/** "Cup A" or "Cup B", by its place. */
export const cupName = (at, lang = "en") => t(lang, at === 0 ? "blind.cup_a" : "blind.cup_b");

/** One cup of the open test in words. */
export function blindCupLine(cup, at, lang = "en") {
  const words = { cup: cupName(at, lang), score: cup.score };
  if (cup.score !== null) return t(lang, "blind.rated", words);
  return t(lang, cup.brew_id === null ? "blind.to_brew" : "blind.to_rate", words);
}

/** A finished test in words: which was which, and which the person liked more. */
export function resultLines({ recipes, scores }, lang = "en") {
  const lines = recipes.map((name, at) =>
    t(lang, "blind.was", { cup: cupName(at, lang), name, score: scores[at] }),
  );
  const [a, b] = scores;
  const liked = t(lang, "blind.liked", { name: recipes[a > b ? 0 : 1] });
  return [...lines, a === b ? t(lang, "blind.tie") : liked];
}

/** The recipes one can be compared with: the hub wants the same dripper and dose. */
export function partners(choices, id) {
  const one = choices.find((choice) => choice.id === id);
  return choices.filter(
    (other) => other !== one && other.dripper === one?.dripper && other.dose_g === one?.dose_g,
  );
}

/** The screen. ``onBrew({ name, recipe_id, water_ml })`` opens the Confirm screen; the rest is as in
 * dial_in.js. */
export function showBlindTest({ call, $, lang, problem, onBrew }) {
  let owner = null;
  let state = null; // the hub's last answer
  let picked = [null, null];
  let revealed = false; // the newest result is from this visit
  let note = null;
  let busy = false;

  function make(tag, props, ...children) {
    const made = Object.assign(document.createElement(tag), props);
    made.append(...children);
    return made;
  }

  function button(text, kind, onclick, more = {}) {
    const props = { type: "button", className: `button ${kind}`, textContent: text, disabled: busy };
    return make("button", { ...props, onclick, ...more });
  }

  const words = (text, className = "note") =>
    make("p", { className, dir: "auto", textContent: text });

  const list = (lines) =>
    make(
      "ul",
      { className: "lines" },
      ...lines.map((textContent) => make("li", { dir: "auto", textContent })),
    );

  function pick(at, id) {
    picked[at] = id;
    const others = partners(state.choices, picked[0]);
    if (!others.some((other) => other.id === picked[1])) picked[1] = others[0]?.id ?? null;
  }

  function choice(at, options) {
    const id = `blind-recipe-${at + 1}`;
    const label = make("label", {
      className: "label",
      htmlFor: id,
      textContent: t(lang(), at === 0 ? "blind.first" : "blind.second"),
    });
    const select = make(
      "select",
      { id, disabled: busy },
      ...options.map(({ id: value, name }) => make("option", { value, textContent: name })),
    );
    select.value = picked[at];
    select.onchange = () => {
      pick(at, select.value);
      redraw();
      $(id).focus?.();
    };
    return make("div", { className: "field" }, label, select);
  }

  function startParts() {
    if (state.choices.length === 0) return [words(t(lang(), "blind.none"))];
    return [
      choice(0, state.choices),
      choice(1, partners(state.choices, picked[0])),
      words(t(lang(), "blind.same")),
      button(t(lang(), "blind.start"), "primary", () =>
        change({ method: "POST", body: { recipe_ids: [...picked] } }),
      ),
    ];
  }

  function rateParts(cup, at) {
    const scores = SCORES.map((score) =>
      button(String(score), "secondary score", () => rate(cup.brew_id, score), {
        ariaLabel: `${cupName(at, lang())}: ${t(lang(), "rating.score_label", { score })}`,
      }),
    );
    return [
      words(t(lang(), "blind.rate", { cup: cupName(at, lang()) }), "label"),
      make("div", { className: "scores", role: "group" }, ...scores),
    ];
  }

  function testParts(test) {
    const parts = [
      words(t(lang(), "blind.between", { one: test.recipes[0], two: test.recipes[1] })),
      list(test.cups.map((cup, at) => blindCupLine(cup, at, lang()))),
    ];
    test.cups.forEach((cup, at) => {
      if (cup.brew_id !== null && cup.score === null) parts.push(...rateParts(cup, at));
    });
    if (test.next !== null) {
      const name = cupName(test.next, lang());
      const next = { name, recipe_id: test.recipe_id, water_ml: test.water_ml };
      parts.push(
        words(t(lang(), "blind.prepare")),
        button(t(lang(), "blind.brew", { cup: name }), "primary", () => onBrew(next)),
      );
    }
    parts.push(
      button(t(lang(), "blind.stop"), "secondary", () => change({ method: "DELETE" })),
      words(t(lang(), "blind.stop_note")),
    );
    return parts;
  }

  function redraw() {
    const parts = [];
    if (state) {
      const past = [...state.results];
      if (revealed && past.length > 0) {
        parts.push(
          make(
            "div",
            { className: "card" },
            make("strong", { textContent: t(lang(), "blind.reveal") }),
            list(resultLines(past.shift(), lang())),
          ),
        );
      }
      parts.push(...(state.test ? testParts(state.test) : startParts()));
      if (past.length > 0) {
        parts.push(make("h3", { textContent: t(lang(), "blind.past") }));
        for (const result of past) {
          const day = new Date(result.started_at).toLocaleDateString(lang());
          parts.push(words(day, "label"), list(resultLines(result, lang())));
        }
      }
    }
    $("blind-test-body").replaceChildren(...parts);
    $("blind-test-message").textContent = note ? t(lang(), note) : "";
    $("blind-test-message").hidden = note === null;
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
    note = code === "blind_test_not_now" ? "hub.blind_test_not_now" : "chat.no_reply";
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
    return null;
  }

  function heard(answer) {
    if (!answer) return;
    revealed ||= Boolean(state?.test) && answer.results[0]?.started_at !== state.results[0]?.started_at;
    state = answer;
    const first = state.choices.find(({ id }) => id === picked[0]) ?? state.choices[0];
    pick(0, first?.id ?? null);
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

  /** Read it again, leaving what the person was just told in place. */
  async function reread() {
    const told = note;
    heard(await ask(BLIND_TEST));
    note = told ?? note;
  }

  const change = (options) =>
    during(async () => {
      revealed = false;
      const answer = await ask(BLIND_TEST, options);
      if (answer) heard(answer);
      else await reread(); // it may have moved on elsewhere
    });

  const rate = (brewId, score) =>
    during(async () => {
      await ask(ratingPath(brewId), { method: "PUT", body: { score } });
      await reread();
    });

  return {
    redraw,
    /** Read it again: a cup may have been brewed or rated since. */
    open(profileId) {
      if (owner !== profileId) {
        state = null;
        picked = [null, null];
        revealed = false;
      }
      owner = profileId;
      return during(async () => heard(await ask(BLIND_TEST)));
    },
    /** Leaving the screen puts a result with the past ones. */
    leave() {
      revealed = false;
    },
  };
}
