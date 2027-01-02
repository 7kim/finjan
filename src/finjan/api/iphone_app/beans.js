// The shared beans on the iPhone (#51): the bag in use, every bag, and adding one by typing.
//
// Every phone sees the same bags, since beans are shared (decision 0017). The
// panel on the home screen says what the bag in use has left, and warns when
// it is below the low level. A tap of "Use this bag" makes another bag the one
// each brew takes its dose from. "Add a bag" opens a form; the hub checks each
// field and names any that can't be right, and the form shows that there.
// Bags list oldest roast first, or by where they stand in their resting range,
// and the panel offers the oldest that has finished resting (#52).
// Adding a bag needs no internet: the hub keeps the bags on the Pi.

import {
  BAG_FIELDS,
  COFFEE_FIELDS,
  REST_FIELDS,
  bagDraftFromForm,
  bagSaveProblem,
  newBagForm,
  offeredBag,
  restFromForm,
  shownBags,
  stockLine,
} from "./beans_logic.js";
import { localProblems, parseNumber } from "../i18n/recipe_editor.js";
import { bagLine, bagStatus, formatGrams, t } from "../i18n/strings.js";

function element(tag, props = {}) {
  const made = document.createElement(tag);
  Object.assign(made, props);
  return made;
}

/**
 * Show the beans panel on the home screen, and run the add-a-bag form. ``call``
 * is the app's call to the hub, ``$`` finds an element by id, ``profileId`` is
 * this phone's person (for the log), ``lang`` gives the app's language now,
 * ``show`` shows one of the app's views and ``home`` goes back to the home
 * screen. ``onFirstRecipe`` opens a bag's starting recipe (#94). The answer's ``redraw`` shows the panel, or the form, again in a new
 * language.
 */
export function showBeans({ call, $, profileId, lang, show, home, onFirstRecipe }) {
  let stock = null; // the hub's last answer
  let unread = false;
  let lowNote = null; // a function of the language, for the line under the level
  let lowProblem = null; // the same, for the level's field
  let adding = null; // the form's values while it is open
  let resting = null; // the bag whose resting days are open, with what was typed
  let naming = null; // the bag whose variety and process are open, with what was typed
  let problemsFor = () => new Map();
  let message = null;
  let saving = false;

  // --- The panel ----------------------------------------------------------------

  function renderPanel() {
    $("beans-message").textContent = unread ? t(lang(), "beans.unread") : "";
    $("beans-message").hidden = !unread;
    $("low-note").textContent = lowNote ? lowNote(lang()) : "";
    $("low-note").hidden = lowNote === null;
    $("error-low_grams").textContent = lowProblem ? lowProblem(lang()) : "";
    $("error-low_grams").hidden = lowProblem === null;
    if (!stock) return;
    const line = stockLine(stock, lang());
    $("beans-line").textContent = line.text;
    $("beans-line").className = line.low ? "note warning" : "note";
    const offered = offeredBag(stock);
    $("beans-offer").textContent = offered ? t(lang(), "beans.offer", { name: offered.name }) : "";
    $("beans-offer").hidden = offered === null;
    $("beans-offer-use").hidden = offered === null;
    $("bags-tools").hidden = stock.bags.length < 2;
    const shown = shownBags(stock.bags, $("bags-sort").value, $("bags-filter").value);
    $("bags-none").hidden = shown.length > 0 || stock.bags.length === 0;
    const items = shown.map((bag) => {
      const item = element("li", { className: "bag" });
      const name = element("span", { className: "name", dir: "auto", textContent: bag.name });
      const detail = element("span", { className: "detail", textContent: bagLine(bag, lang()) });
      const status = element("span", { className: "detail", textContent: bagStatus(bag, lang()) });
      const rest = element("button", {
        type: "button",
        className: "button secondary",
        textContent: t(lang(), "beans.rest_edit"),
      });
      rest.addEventListener("click", () => openRest(bag));
      const coffee = element("button", {
        type: "button",
        className: "button secondary",
        textContent: t(lang(), "beans.coffee_edit"),
      });
      coffee.addEventListener("click", () => openCoffee(bag));
      const decaf = element("button", {
        type: "button",
        className: "button secondary",
        textContent: t(lang(), bag.decaf ? "decaf.unmark" : "decaf.mark"),
      });
      decaf.addEventListener("click", () => markDecaf(bag));
      const first = element("button", {
        type: "button",
        className: "button secondary",
        textContent: t(lang(), "first.open"),
      });
      first.addEventListener("click", () => onFirstRecipe(bag));
      item.append(name, detail, status, first, coffee, rest, decaf);
      if (bag.in_use) {
        item.append(element("span", { className: "badge", textContent: t(lang(), "beans.in_use_badge") }));
      } else {
        const use = element("button", {
          type: "button",
          className: "button secondary",
          textContent: t(lang(), "beans.use"),
        });
        use.addEventListener("click", () => useBag(bag.id));
        item.append(use);
      }
      return item;
    });
    $("bags").replaceChildren(...items);
    if (document.activeElement !== $("field-low_grams")) {
      $("field-low_grams").value = String(stock.low_below_g);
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
    const answer = await ask("/beans");
    if (answer?.ok && answer.data) {
      stock = answer.data;
      unread = false;
    } else unread = true;
    renderPanel();
  }

  async function useBag(bagId) {
    const answer = await ask("/beans/in-use", {
      method: "PUT",
      body: { bag_id: bagId, profile_id: profileId },
    });
    if (answer?.ok && answer.data) {
      stock = answer.data;
      unread = false;
    } else unread = true;
    renderPanel();
  }

  async function markDecaf(bag) {
    const answer = await ask(`/beans/bags/${bag.id}/decaf`, {
      method: "PUT",
      body: { decaf: !bag.decaf, profile_id: profileId },
    });
    if (answer?.ok) return load();
    unread = true;
    renderPanel();
  }

  async function saveLevel() {
    const grams = parseNumber($("field-low_grams").value);
    lowNote = null;
    if (grams === null) {
      lowProblem = (now) => t(now, "beans.bad_grams");
      return renderPanel();
    }
    lowProblem = null;
    const answer = await ask("/beans/low-level", {
      method: "PUT",
      body: { grams, profile_id: profileId },
    });
    if (answer?.ok && answer.data) {
      stock = answer.data;
      lowNote = (now) => t(now, "beans.low_saved", { grams: formatGrams(stock.low_below_g, now) });
    } else if (answer?.data?.error?.fields?.length) {
      lowProblem = (now) => t(now, "beans.bad_grams");
    } else {
      lowNote = (now) => t(now, "beans.not_saved");
    }
    $("field-low_grams").blur?.();
    renderPanel();
  }

  // --- The add-a-bag form -----------------------------------------------------

  function readForm() {
    for (const field of BAG_FIELDS) adding[field] = $(`bag-field-${field}`).value;
  }

  function renderForm() {
    $("bag-title").textContent = t(lang(), "beans.new_title");
    for (const field of BAG_FIELDS) $(`bag-field-${field}`).value = adding[field];
    const problems = problemsFor(lang());
    for (const field of BAG_FIELDS) {
      const words = problems.get(field) ?? "";
      $(`bag-error-${field}`).textContent = words;
      $(`bag-error-${field}`).hidden = !words;
    }
    $("bag-message").textContent = message ? message(lang()) : "";
    $("bag-message").hidden = message === null;
    $("bag-save").disabled = saving;
  }

  function openForm() {
    adding = newBagForm();
    problemsFor = () => new Map();
    message = null;
    renderForm();
    show("bag");
  }

  async function save() {
    if (saving) return;
    readForm();
    const { draft, problems } = bagDraftFromForm(adding, profileId);
    if (problems.length > 0) {
      problemsFor = (now) => localProblems(problems, now);
      message = (now) => t(now, "editor.fix_fields");
      return renderForm();
    }
    saving = true;
    message = null;
    problemsFor = () => new Map();
    renderForm();
    const answer = await ask("/beans/bags", { method: "POST", body: draft });
    saving = false;
    if (answer?.ok) {
      adding = null;
      return home();
    }
    problemsFor = (now) => bagSaveProblem(answer, now).fields;
    message = (now) => bagSaveProblem(answer, now).message;
    renderForm();
  }

  // --- A bag's resting days (#52) -----------------------------------------------

  function readRest() {
    for (const field of REST_FIELDS) resting.form[field] = $(`rest-field-${field}`).value;
  }

  function renderRest() {
    $("rest-title").textContent = t(lang(), "beans.rest_title", { name: resting.bag.name });
    const problems = problemsFor(lang());
    for (const field of REST_FIELDS) {
      const words = problems.get(field) ?? "";
      $(`rest-field-${field}`).value = resting.form[field];
      $(`rest-error-${field}`).textContent = words;
      $(`rest-error-${field}`).hidden = !words;
    }
    $("rest-message").textContent = message ? message(lang()) : "";
    $("rest-message").hidden = message === null;
    $("rest-save").disabled = saving;
  }

  function openRest(bag) {
    const form = Object.fromEntries(REST_FIELDS.map((field) => [field, String(bag[field] ?? "")]));
    resting = { bag, form };
    problemsFor = () => new Map();
    message = null;
    renderRest();
    show("bag-rest");
  }

  async function saveRest() {
    if (saving) return;
    readRest();
    const { range, problems } = restFromForm(resting.form);
    if (problems.length > 0) {
      problemsFor = (now) => localProblems(problems, now);
      message = (now) => t(now, "editor.fix_fields");
      return renderRest();
    }
    saving = true;
    message = null;
    problemsFor = () => new Map();
    renderRest();
    const answer = await ask(`/beans/bags/${resting.bag.id}/resting`, {
      method: "PUT",
      body: { ...range, profile_id: profileId },
    });
    saving = false;
    if (answer?.ok) {
      $("rest-save").disabled = false;
      resting = null;
      return home();
    }
    problemsFor = (now) => bagSaveProblem(answer, now).fields;
    message = (now) => bagSaveProblem(answer, now).message;
    renderRest();
  }

  // --- A bag's variety and process ------------------------------------------------

  function readCoffee() {
    for (const field of COFFEE_FIELDS) naming.form[field] = $(`coffee-field-${field}`).value;
  }

  function renderCoffee() {
    $("coffee-title").textContent = t(lang(), "beans.coffee_title", { name: naming.bag.name });
    const problems = problemsFor(lang());
    for (const field of COFFEE_FIELDS) {
      const words = problems.get(field) ?? "";
      $(`coffee-field-${field}`).value = naming.form[field];
      $(`coffee-error-${field}`).textContent = words;
      $(`coffee-error-${field}`).hidden = !words;
    }
    $("coffee-message").textContent = message ? message(lang()) : "";
    $("coffee-message").hidden = message === null;
    $("coffee-save").disabled = saving;
  }

  function openCoffee(bag) {
    naming = { bag, form: Object.fromEntries(COFFEE_FIELDS.map((field) => [field, bag[field] ?? ""])) };
    problemsFor = () => new Map();
    message = null;
    renderCoffee();
    show("bag-coffee");
  }

  async function saveCoffee() {
    if (saving) return;
    readCoffee();
    saving = true;
    message = null;
    problemsFor = () => new Map();
    renderCoffee();
    const typed = COFFEE_FIELDS.map((field) => [field, naming.form[field].trim() || null]);
    const answer = await ask(`/beans/bags/${naming.bag.id}/coffee`, {
      method: "PUT",
      body: { ...Object.fromEntries(typed), profile_id: profileId },
    });
    saving = false;
    if (answer?.ok) {
      $("coffee-save").disabled = false;
      naming = null;
      return home();
    }
    problemsFor = (now) => bagSaveProblem(answer, now).fields;
    message = (now) => bagSaveProblem(answer, now).message;
    renderCoffee();
  }

  $("coffee-save").onclick = saveCoffee;
  $("coffee-cancel").onclick = () => {
    naming = null;
    home();
  };
  $("bags-sort").onchange = renderPanel;
  $("bags-filter").onchange = renderPanel;
  $("beans-offer-use").onclick = () => useBag(stock.offered_bag_id);
  $("rest-save").onclick = saveRest;
  $("rest-cancel").onclick = () => {
    resting = null;
    home();
  };
  $("add-bag").onclick = openForm;
  $("low-save").onclick = saveLevel;
  $("bag-save").onclick = save;
  $("bag-cancel").onclick = () => {
    adding = null;
    home();
  };

  function redraw() {
    if (adding) {
      readForm();
      renderForm();
    } else if (resting) {
      readRest();
      renderRest();
    } else if (naming) {
      readCoffee();
      renderCoffee();
    } else renderPanel();
  }

  return { loaded: load(), redraw, openForm, save, useBag, saveLevel };
}
