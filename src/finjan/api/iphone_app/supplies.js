// Paper filters, grinder tablets and descaler (#169, decision 0076): how many are left, and
// the shopping list. Shared by everyone.
//
// Each new count goes with the one this phone showed, so a tap sent twice takes one.

import { formatNumber, t } from "../i18n/strings.js";
import { parseNumber } from "../i18n/recipe_editor.js";

const MAX = 9999;
const FIELDS = ["added", "count", "low_level"];

/** A whole number from 0 to 9999, or null. */
function whole(typed) {
  const number = parseNumber(typed);
  return Number.isInteger(number) && number >= 0 && number <= MAX ? number : null;
}

/** How many are left, in words. */
export function supplyLine(supply, lang = "en") {
  if (supply.count === null) return t(lang, "supplies.not_counted");
  return t(lang, supply.low ? "supplies.low" : "supplies.left", { count: formatNumber(supply.count) });
}

/** Show the panel and run its form. The arguments are as in care.js. */
export function showSupplies({ call, $, profileId, lang, show, home, onSaved = () => {} }) {
  let found = null; // the hub's last answer
  let problem = null; // the key of the line over the list
  let editing = null; // the supply whose form is open
  let bad = null; // the field with a problem
  let busy = false;

  function make(tag, props, ...children) {
    const made = Object.assign(document.createElement(tag), props);
    made.append(...children);
    return made;
  }

  function button(key, onclick) {
    const props = { type: "button", className: "button secondary", disabled: busy, onclick };
    return make("button", { ...props, textContent: t(lang(), key) });
  }

  const name = (supply) => t(lang(), `supplies.${supply.item}`);

  function row(supply) {
    const { count, on_list: listed } = supply;
    return make(
      "li",
      { className: supply.low ? "care-task is-due" : "care-task" },
      make("span", { className: "name", textContent: name(supply) }),
      make("span", { className: "detail", textContent: supplyLine(supply, lang()) }),
      ...(count > 0 ? [button("supplies.used", () => change(supply, { was: count, count: count - 1 }))] : []),
      button("supplies.edit", () => edit(supply)),
      button(listed ? "supplies.unlist" : "supplies.list", () => change(supply, { on_list: !listed })),
    );
  }

  function redraw() {
    for (const id of ["supplies-message", "supply-message"]) {
      $(id).textContent = problem ? t(lang(), problem) : "";
      $(id).hidden = problem === null;
    }
    const wanted = (found ?? []).filter((supply) => supply.on_list);
    $("supplies-list").replaceChildren(...(found ?? []).map(row));
    $("shopping").hidden = wanted.length === 0;
    $("shopping-list").replaceChildren(...wanted.map((one) => make("li", { textContent: name(one) })));
    $("shopping-clear").disabled = busy;
    if (!editing) return;
    $("supply-title").textContent = name(editing);
    $("supply-cleanings").hidden = editing.item === "paper_filters";
    $("supply-save").disabled = busy;
    for (const field of FIELDS) {
      $(`supply-error-${field}`).textContent = bad === field ? t(lang(), "supplies.bad_number") : "";
      $(`supply-error-${field}`).hidden = bad !== field;
    }
  }

  async function ask(path, options) {
    try {
      return await call(path, options);
    } catch {
      return null;
    }
  }

  async function load() {
    const answer = await ask("/supplies");
    if (answer?.ok) found = answer.data.supplies;
    problem = answer?.ok ? null : "supplies.unread";
    redraw();
  }

  /** Send one change. True when the hub saved it. */
  async function change(supply, body) {
    if (busy) return false;
    busy = true;
    redraw();
    const answer = await ask(`/supplies/${supply.item}`, {
      method: "PUT",
      body: { ...body, profile_id: profileId },
    });
    busy = false;
    if (answer?.ok) {
      found = answer.data.supplies;
      problem = null;
      onSaved();
    } else {
      // Another phone changed it, or this tap was saved and its answer was lost: show it as it is.
      const now = await ask("/supplies");
      if (now?.ok) found = now.data.supplies;
      problem = answer?.data?.error?.code === "supply_changed" ? "hub.supply_changed" : "beans.not_saved";
    }
    redraw();
    return Boolean(answer?.ok);
  }

  function edit(supply) {
    editing = supply;
    bad = null;
    problem = null;
    $("supply-field-added").value = "";
    $("supply-field-count").value = String(supply.count ?? "");
    $("supply-field-low_level").value = String(supply.low_level);
    redraw();
    show("supply-edit");
  }

  async function save() {
    const typed = Object.fromEntries(FIELDS.map((field) => [field, $(`supply-field-${field}`).value.trim()]));
    bad = FIELDS.find((field) => typed[field] !== "" && whole(typed[field]) === null) ?? null;
    if (typed.low_level === "") bad ??= "low_level";
    const added = whole(typed.added) ?? 0;
    const count = typed.count === "" && !added ? null : (whole(typed.count) ?? 0) + added;
    if (count > MAX) bad ??= added ? "added" : "count";
    if (bad) return redraw();
    const body = {};
    if (count !== null && count !== editing.count) Object.assign(body, { was: editing.count, count });
    const low = whole(typed.low_level);
    if (low !== editing.low_level) body.low_level = low;
    if (Object.keys(body).length > 0 && !(await change(editing, body))) {
      // The form follows the count as it is now, so a second Save is never for the old one.
      const now = found?.find((one) => one.item === editing.item);
      if (now && now.count !== editing.count) {
        editing = now;
        $("supply-field-added").value = "";
        $("supply-field-count").value = String(now.count ?? "");
      }
      return undefined;
    }
    editing = null;
    return home();
  }

  $("supply-save").onclick = save;
  $("supply-cancel").onclick = () => {
    editing = null;
    problem = null;
    return home();
  };
  $("shopping-clear").onclick = async () => {
    for (const one of (found ?? []).filter((supply) => supply.on_list)) {
      if (!(await change(one, { on_list: false }))) return;
    }
  };

  return { loaded: load(), load, redraw };
}
