// Recipes made in Finjan on the iPhone (#42): the list on the home screen, and the editor.
//
// The list and every save are this phone's own profile's, the one the hub named
// when the phone opened (decision 0026), so a recipe belongs to the person who
// made it and there is still no profile picker. The editor sends what was typed;
// the hub checks it against the machine's limits and names each field that
// failed (decision 0033), and the editor shows that next to the field.
//
// A recipe's History (#43) lists every version the hub kept, newest first, with
// who saved it, from where and when, and restores any earlier one, which the hub
// saves as the newest (decision 0040).

import {
  DRIPPERS,
  PATTERNS,
  TEMPERATURE_KINDS,
  draftFromForm,
  editorTitle,
  errorId,
  fieldId,
  formFromRecipe,
  localProblems,
  madeLine,
  madePath,
  madeXBloomLine,
  newForm,
  newPour,
  restorePath,
  restoreProblem,
  saveProblem,
  versionView,
  versionsPath,
} from "../i18n/recipe_editor.js";
import { t } from "../i18n/strings.js";

const NUMBER_FIELDS = ["dose_g", "ratio", "ice_g", "grind", "grinder_speed_rpm"];
const POUR_NUMBERS = ["water_ml", "flow_ml_s", "pause_s"];
const LABELS = {
  water_ml: "editor.water",
  flow_ml_s: "editor.flow",
  pause_s: "editor.pause",
};
const KIND_WORDS = {
  degrees: "editor.temp_degrees",
  "room temperature": "editor.temp_room",
  "boiling point": "editor.temp_boiling",
};

function element(tag, props = {}) {
  const made = document.createElement(tag);
  Object.assign(made, props);
  return made;
}

function options(select, values, words) {
  select.replaceChildren(
    ...values.map((value) => element("option", { value, textContent: words(value) })),
  );
}

/**
 * Show this profile's recipes made in Finjan on the home screen, and run the
 * editor. ``call`` is the app's call to the hub, ``$`` finds an element by id,
 * ``lang`` gives the app's language now, ``show`` shows one of the app's views
 * and ``home`` goes back to the home screen. The answer's ``redraw`` shows the
 * panel, or the editor while it is open, again in a new language.
 */
export function showMadeRecipes({ call, $, profileId, profileName = null, lang, show, home }) {
  let list = null; // the hub's last answer
  let unread = false;
  let editing = null; // { recipeId, form } while the editor is open
  let problemsFor = () => new Map(); // the language -> field -> words, from the phone or the hub
  let message = null; // a function of the language, for the line over Save
  let saving = false;
  let history = null; // { versions, message, restoring } while History is open

  // --- The list on the home screen ------------------------------------------

  function renderList() {
    $("made-message").textContent = unread ? t(lang(), "app.made_unread") : "";
    $("made-message").hidden = !unread;
    if (!list) return;
    const items = list.recipes.map((made) => {
      const button = element("button", { type: "button", className: "recipe made" });
      const name = element("span", { className: "name", dir: "auto", textContent: made.name });
      const line = element("span", { className: "detail", textContent: madeLine(made, lang()) });
      const xbloom = element("span", {
        className: `detail xbloom ${made.xbloom?.state ?? ""}`.trim(),
        textContent: madeXBloomLine(made, lang()),
      });
      xbloom.hidden = !xbloom.textContent;
      button.append(name, line, xbloom);
      button.addEventListener("click", () => openEditor(made));
      const item = element("li");
      item.append(button);
      return item;
    });
    $("made-recipes").replaceChildren(...items);
    $("no-made").hidden = items.length > 0;
  }

  async function load() {
    let answer;
    try {
      answer = await call(madePath(profileId));
    } catch {
      answer = null;
    }
    if (answer?.ok && answer.data) {
      $("made-panel").hidden = false;
      list = answer.data;
      unread = false;
    } else if (answer?.data?.error?.code === "profile_keeps_nothing") {
      $("made-panel").hidden = true; // the guest keeps no recipes of its own
      return;
    } else {
      unread = true;
    }
    renderList();
  }

  // --- The editor -------------------------------------------------------------

  function readForm() {
    const form = editing.form;
    form.name = $("field-name").value;
    form.dripper = $("field-dripper").value;
    for (const field of NUMBER_FIELDS) form[field] = $(fieldId(field)).value;
    form.pours.forEach((pour, index) => {
      const at = (field) => $(fieldId(`pours.${index}.${field}`));
      for (const field of POUR_NUMBERS) pour[field] = at(field).value;
      pour.temperature_kind = at("temperature_kind").value;
      pour.temperature = at("temperature").value;
      pour.pattern = at("pattern").value;
      pour.agitate_before = at("agitate_before").checked;
      pour.agitate_after = at("agitate_after").checked;
    });
    form.bypass_on = $("field-bypass").checked;
    form.bypass.water_ml = $("field-bypass-water_ml").value;
    form.bypass.temperature_kind = $("field-bypass-temperature_kind").value;
    form.bypass.temperature = $("field-bypass-temperature").value;
    return form;
  }

  function labelled(field, key, input) {
    const box = element("div", { className: "field" });
    const label = element("label", { className: "label", textContent: t(lang(), key) });
    label.htmlFor = input.id;
    const problem = element("p", { id: errorId(field), className: "message field-message" });
    problem.setAttribute("role", "alert");
    input.setAttribute("aria-describedby", problem.id);
    box.append(label, input, problem);
    return box;
  }

  function numberInput(field, value) {
    const input = element("input", { id: fieldId(field), type: "text", value, className: "number" });
    input.setAttribute("inputmode", "decimal");
    return input;
  }

  function temperatureInputs(at, kind, degrees) {
    const select = element("select", { id: fieldId(`${at}temperature_kind`) });
    options(select, TEMPERATURE_KINDS, (value) => t(lang(), KIND_WORDS[value]));
    select.value = kind;
    const input = numberInput(`${at}temperature`, degrees);
    input.hidden = kind !== "degrees";
    select.addEventListener("change", () => {
      input.hidden = select.value !== "degrees";
    });
    const box = labelled(`${at}temperature`, "editor.temperature", select);
    box.append(input);
    return box;
  }

  function pourRow(pour, index) {
    const at = `pours.${index}.`;
    const row = element("fieldset", { className: "pour" });
    row.append(element("legend", { textContent: t(lang(), "editor.pour", { number: index + 1 }) }));
    row.append(labelled(`${at}water_ml`, LABELS.water_ml, numberInput(`${at}water_ml`, pour.water_ml)));
    row.append(temperatureInputs(at, pour.temperature_kind, pour.temperature));
    const pattern = element("select", { id: fieldId(`${at}pattern`) });
    options(pattern, PATTERNS, (value) => t(lang(), `pattern.${value}`));
    pattern.value = pour.pattern;
    row.append(labelled(`${at}pattern`, "editor.pattern", pattern));
    for (const field of ["flow_ml_s", "pause_s"]) {
      row.append(labelled(`${at}${field}`, LABELS[field], numberInput(`${at}${field}`, pour[field])));
    }
    const agitation = element("div", { className: "field" });
    for (const field of ["agitate_before", "agitate_after"]) {
      const box = element("input", { id: fieldId(`${at}${field}`), type: "checkbox", checked: pour[field] });
      const label = element("label", { className: "tick" });
      label.htmlFor = box.id;
      label.append(box, element("span", { textContent: t(lang(), `editor.${field}`) }));
      agitation.append(label);
    }
    const problem = element("p", { id: errorId(`${at}agitate`), className: "message field-message" });
    problem.setAttribute("role", "alert");
    agitation.append(problem);
    row.append(agitation);
    const remove = element("button", {
      type: "button",
      className: "button secondary",
      textContent: t(lang(), "editor.remove_pour"),
    });
    remove.addEventListener("click", () => {
      readForm();
      editing.form.pours.splice(index, 1);
      problemsFor = () => new Map();
      message = null;
      renderEditor();
    });
    row.append(remove);
    return row;
  }

  function showProblems() {
    // Every field's own line, then any problem the page has no field for.
    const left = problemsFor(lang());
    const fields = ["name", "dripper", ...NUMBER_FIELDS, "pours", "bypass.water_ml", "bypass.temperature"];
    editing.form.pours.forEach((_, index) => {
      for (const field of [...POUR_NUMBERS, "temperature", "pattern", "agitate"]) {
        fields.push(`pours.${index}.${field}`);
      }
    });
    for (const field of fields) {
      const shown = $(errorId(field));
      if (!shown) continue;
      shown.textContent = left.get(field) ?? "";
      shown.hidden = !left.has(field);
      left.delete(field);
    }
    const lines = [];
    if (message) lines.push(message(lang()));
    lines.push(...left.values());
    $("editor-message").textContent = lines.join("\n");
    $("editor-message").hidden = lines.length === 0;
  }

  function renderEditor() {
    const form = editing.form;
    $("editor-title").textContent = editorTitle(editing.recipeId, lang());
    $("field-name").value = form.name;
    options($("field-dripper"), DRIPPERS, (value) => t(lang(), `dripper.${value}`));
    $("field-dripper").value = form.dripper;
    for (const field of NUMBER_FIELDS) $(fieldId(field)).value = form[field];
    $("pours").replaceChildren(...form.pours.map(pourRow));
    $("field-bypass").checked = form.bypass_on;
    $("bypass-fields").hidden = !form.bypass_on;
    $("field-bypass-water_ml").value = form.bypass.water_ml;
    options($("field-bypass-temperature_kind"), TEMPERATURE_KINDS, (value) =>
      t(lang(), KIND_WORDS[value]),
    );
    $("field-bypass-temperature_kind").value = form.bypass.temperature_kind;
    $("field-bypass-temperature").value = form.bypass.temperature;
    $("field-bypass-temperature").hidden = form.bypass.temperature_kind !== "degrees";
    $("editor-history").hidden = editing.recipeId === null;
    $("editor-save").disabled = saving;
    $("editor-save").textContent = t(lang(), saving ? "editor.saving" : "editor.save");
    showProblems();
  }

  function openEditor(made = null) {
    editing = {
      recipeId: made === null ? null : made.id,
      form: made === null ? newForm() : formFromRecipe(made),
    };
    problemsFor = () => new Map();
    message = null;
    saving = false;
    renderEditor();
    show("editor");
  }

  async function save() {
    if (saving) return;
    const { draft, problems } = draftFromForm(readForm());
    if (problems.length > 0) {
      problemsFor = (now) => localProblems(problems, now);
      message = (now) => t(now, "editor.fix_fields");
      return renderEditor();
    }
    saving = true;
    message = null;
    problemsFor = () => new Map();
    renderEditor();
    const { recipeId } = editing;
    let answer;
    try {
      answer = await call(madePath(profileId, recipeId), {
        method: recipeId === null ? "POST" : "PUT",
        body: draft,
      });
    } catch {
      answer = null;
    }
    saving = false;
    if (answer?.ok) {
      editing = null;
      return home();
    }
    problemsFor = (now) => saveProblem(answer, now).fields;
    message = (now) => saveProblem(answer, now).message;
    renderEditor();
  }

  // --- A recipe's history (#43) ----------------------------------------------

  const names = () => (profileName ? { [profileId]: profileName } : {});

  function renderHistory() {
    $("history-title").textContent = t(lang(), "history.title", { name: editing.form.name });
    const message = history.message ? history.message(lang()) : "";
    $("history-message").textContent = message;
    $("history-message").hidden = !message;
    const items = (history.versions ?? []).map((version, index) => {
      const shown = versionView(version, { newest: index === 0, lang: lang(), names: names() });
      const item = element("li", { className: "version" });
      item.append(element("span", { className: "name", textContent: shown.title }));
      item.append(element("span", { className: "detail", dir: "auto", textContent: shown.name }));
      item.append(element("span", { className: "detail", textContent: shown.saved }));
      if (shown.restoredFrom) {
        item.append(element("span", { className: "detail", textContent: shown.restoredFrom }));
      }
      item.append(element("span", { className: "detail", textContent: shown.summary }));
      if (shown.current) {
        item.append(element("span", { className: "badge", textContent: t(lang(), "history.now") }));
      } else {
        const restore = element("button", {
          type: "button",
          className: "button secondary",
          disabled: history.restoring !== null,
          textContent: t(
            lang(),
            history.restoring === version.number ? "history.restoring" : "history.restore",
          ),
        });
        restore.addEventListener("click", () => restoreVersion(version.number));
        item.append(restore);
      }
      return item;
    });
    $("history-versions").replaceChildren(...items);
  }

  async function loadHistory() {
    let answer;
    try {
      answer = await call(versionsPath(profileId, editing.recipeId));
    } catch {
      answer = null;
    }
    if (!history) return;
    if (answer?.ok && answer.data) history.versions = answer.data.versions;
    else history.message = (now) => t(now, "history.unread");
    renderHistory();
  }

  function openHistory() {
    readForm(); // keep what was typed, for Back
    history = { versions: [], message: null, restoring: null };
    renderHistory();
    show("history");
    return loadHistory();
  }

  async function restoreVersion(number) {
    if (!history || history.restoring !== null) return;
    history.restoring = number;
    history.message = null;
    renderHistory();
    let answer;
    try {
      answer = await call(restorePath(profileId, editing.recipeId, number), { method: "POST" });
    } catch {
      answer = null;
    }
    history.restoring = null;
    if (answer?.ok && answer.data) {
      // The restored recipe is the newest now: the editor shows it from here on.
      editing = { recipeId: answer.data.id, form: formFromRecipe(answer.data) };
      const to = answer.data.version;
      history.message = (now) => t(now, "history.restored", { from: number, to });
      return loadHistory();
    }
    history.message = (now) => restoreProblem(answer, now);
    renderHistory();
  }

  function closeHistory() {
    history = null;
    problemsFor = () => new Map();
    message = null;
    renderEditor();
    show("editor");
  }

  $("editor-history").onclick = openHistory;
  $("history-back").onclick = closeHistory;
  $("new-recipe").onclick = () => openEditor(null);
  $("editor-save").onclick = save;
  $("editor-cancel").onclick = () => {
    editing = null;
    home();
  };
  $("add-pour").onclick = () => {
    readForm();
    editing.form.pours.push(newPour());
    renderEditor();
  };
  $("field-bypass").onchange = () => {
    $("bypass-fields").hidden = !$("field-bypass").checked;
  };
  $("field-bypass-temperature_kind").onchange = () => {
    $("field-bypass-temperature").hidden = $("field-bypass-temperature_kind").value !== "degrees";
  };

  function redraw() {
    if (history) renderHistory();
    else if (editing) {
      readForm(); // keep what was typed, then show it all in the new language
      renderEditor();
    } else renderList();
  }

  return { loaded: load(), redraw, openEditor, save, openHistory, restoreVersion };
}
