// "What should I brew?" (#95): one to three of this person's own recipes for now.
//
// The hub picks them with no AI (decision 0068). A pick's Brew opens the usual Confirm
// screen. When it needs another bag, the button says so and puts that bag in use first.

import { bagLine, formatNumber, t } from "../i18n/strings.js";

/** Why a recipe was picked, in one line. */
export function pickLine(pick, lang = "en") {
  return pick.reasons
    .map((reason) =>
      reason === "rated"
        ? t(lang, "recipe.rated", { rating: formatNumber(pick.rating) })
        : t(lang, `picks.${reason}`),
    )
    .join(" · ");
}

/** ``call``, ``$`` and ``lang`` as in chat.js. ``onBrew(pick)`` opens the Confirm screen. */
export function showPicks({ call, $, lang, onBrew }) {
  let profileId = null;
  let found = null; // the hub's last answer
  let note = null;
  let busy = false;

  function make(tag, values, ...children) {
    const made = Object.assign(document.createElement(tag), values);
    made.append(...children);
    return made;
  }

  function item(pick) {
    const { bag } = pick;
    const swap = bag && !bag.in_use;
    const button = make("button", {
      type: "button",
      className: "button primary",
      dir: "auto",
      disabled: busy,
      textContent: swap ? t(lang(), "picks.use_and_brew", { name: bag.name }) : t(lang(), "pi.brew"),
      onclick: () => brew(pick),
    });
    const lines = [pickLine(pick, lang()), bag && `${bag.name}: ${bagLine(bag, lang())}`];
    return make(
      "li",
      { className: "recipe" },
      make("span", { className: "name", dir: "auto", textContent: pick.name }),
      ...lines
        .filter(Boolean)
        .map((textContent) => make("span", { className: "detail", textContent })),
      button,
    );
  }

  function redraw() {
    $("picks-message").textContent = note ? t(lang(), note) : "";
    $("picks-message").hidden = note === null;
    const none = found?.none_because;
    $("picks-none").textContent = none ? t(lang(), `picks.${none}`) : "";
    $("picks-none").hidden = !none;
    $("picks-list").replaceChildren(...(found?.picks ?? []).map(item));
  }

  async function load() {
    const asked = profileId;
    let answer = null;
    try {
      answer = await call(`/profiles/${encodeURIComponent(asked)}/picks`);
    } catch {
      answer = null;
    }
    if (asked !== profileId) return;
    found = answer?.ok ? answer.data : null;
    if (!found) note = "picks.unread";
    redraw();
  }

  async function brew(pick) {
    if (busy) return undefined;
    if (!pick.bag || pick.bag.in_use) return onBrew(pick);
    busy = true;
    note = null;
    redraw();
    let answer = null;
    try {
      answer = await call("/beans/in-use", {
        method: "PUT",
        body: { bag_id: pick.bag.id, profile_id: profileId },
      });
    } catch {
      answer = null;
    }
    busy = false;
    if (!answer?.ok) note = "beans.not_saved";
    redraw();
    // Gone to another screen meanwhile: nothing opens over it.
    return answer?.ok && !$("picks").hidden ? onBrew(pick) : undefined;
  }

  function open(id) {
    profileId = id;
    found = null;
    note = null;
    redraw();
    return load();
  }

  return { open, redraw };
}
