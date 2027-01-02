// Machine care on the iPhone (#58): the shared list, and changing a task's date or how often.

import { careList } from "../i18n/care.js";
import { t } from "../i18n/strings.js";
import { parseNumber } from "../i18n/recipe_editor.js";

const FIELDS = ["done_on", "count", "interval"];

/** Show the panel and run its form. The arguments are as in beans.js. */
export function showCare({ call, $, profileId, lang, show, home, onSaved }) {
  let editing = null; // the task whose form is open
  let bad = null; // the field with a problem
  let failed = false;
  const list = careList({ call, $, lang, profileId: () => profileId, onEdit: edit, onSaved });

  function renderForm() {
    $("care-title").textContent = t(lang(), `care.${editing.task}`);
    $("care-count-field").hidden = !editing.count_unit;
    $("care-interval-field").hidden = !editing.interval_unit;
    $("care-whichever").hidden = !(editing.count_unit && editing.interval_unit);
    if (editing.count_unit) {
      $("care-label-count").textContent = t(lang(), `care.every_${editing.count_unit}`);
    }
    if (editing.interval_unit) {
      $("care-label-interval").textContent = t(lang(), `care.every_${editing.interval_unit}`);
    }
    for (const field of FIELDS) {
      $(`care-error-${field}`).textContent = bad === field ? t(lang(), `care.bad_${field}`) : "";
      $(`care-error-${field}`).hidden = bad !== field;
    }
    $("care-form-message").textContent = failed ? t(lang(), "beans.not_saved") : "";
    $("care-form-message").hidden = !failed;
  }

  function edit(task) {
    editing = task;
    bad = null;
    failed = false;
    for (const field of FIELDS) $(`care-field-${field}`).value = String(task[field] ?? "");
    renderForm();
    show("care-edit");
  }

  /** Send one change. False when the hub refused it, with the problem next to its field. */
  async function change(what, body) {
    const answer = await list.send(editing, what, body);
    if (answer?.ok) return true;
    const fields = answer?.data?.error?.fields ?? [];
    bad = FIELDS.find((field) => fields.some((found) => found.field === field)) ?? null;
    failed = bad === null;
    return false;
  }

  async function save() {
    bad = null;
    failed = false;
    const rule = {};
    for (const field of ["count", "interval"]) {
      if (!editing[`${field}_unit`]) continue;
      const typed = parseNumber($(`care-field-${field}`).value);
      if (typed === null || !Number.isInteger(typed)) bad ??= field;
      else if (typed !== editing[field]) rule[field] = typed;
    }
    const day = $("care-field-done_on").value;
    if (bad) return renderForm();
    $("care-save").disabled = true;
    // Only what changed is sent, so the log has no entry for the rest.
    const saved =
      (Object.keys(rule).length === 0 || (await change("rule", rule))) &&
      (!day || day === editing.done_on || (await change("done", { done_on: day })));
    $("care-save").disabled = false;
    if (!saved) return renderForm();
    editing = null;
    return home();
  }

  $("care-save").onclick = save;
  $("care-cancel").onclick = () => {
    editing = null;
    return home();
  };

  function redraw() {
    list.redraw();
    if (editing) renderForm();
  }

  return { loaded: list.load(), load: list.load, redraw };
}
