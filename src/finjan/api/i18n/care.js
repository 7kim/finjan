// The machine care list (#58, decision 0050), the same on the Pi and the iPhone.
//
// Each task shows its state, dates and count, with Done today, and a snooze
// when it is due. A page that can type gives ``onEdit`` too, for the date and
// how often. Nothing here starts anything on the machine.

import { careLines, t } from "./strings.js";

export const SNOOZE_DAYS = 3;

/**
 * Draw the list into `care-list` and its problem line into `care-message`.
 * ``call``, ``$`` and ``lang`` are the page's own; ``profileId()`` is who is looking.
 */
export function careList({ call, $, lang, profileId, onEdit = null, onSaved = () => {} }) {
  let tasks = null; // the hub's last answer
  let problem = null; // the key of the line over the list
  let busy = false;

  function button(text, onTap) {
    const made = document.createElement("button");
    const props = { type: "button", className: "button secondary", textContent: text, disabled: busy };
    Object.assign(made, props);
    made.addEventListener("click", onTap);
    return made;
  }

  function line(className, text) {
    return Object.assign(document.createElement("span"), { className, textContent: text });
  }

  function redraw() {
    $("care-message").textContent = problem ? t(lang(), problem) : "";
    $("care-message").hidden = problem === null;
    if (!tasks) return;
    const items = tasks.map((task) => {
      const item = document.createElement("li");
      item.className = task.reminds ? "care-task is-due" : "care-task";
      item.append(
        line("name", t(lang(), `care.${task.task}`)),
        ...careLines(task, lang()).map((text) => line("detail", text)),
        button(t(lang(), "care.done"), () => send(task, "done", {})),
      );
      if (task.uses) {
        const used = t(lang(), "care.done_used", { supply: t(lang(), `supplies.${task.uses}`) });
        item.append(button(used, () => send(task, "done", { use_supply: true })));
      }
      if (task.reminds) {
        const snooze = () => send(task, "snooze", { days: SNOOZE_DAYS });
        item.append(button(t(lang(), "care.snooze"), snooze));
      }
      if (onEdit) item.append(button(t(lang(), "care.edit"), () => onEdit(task)));
      return item;
    });
    $("care-list").replaceChildren(...items);
  }

  /** Read the list, or send one change, and show the hub's answer. Gives the answer, or null. */
  async function ask(path, options) {
    let answer = null;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    if (answer?.ok && answer.data) {
      tasks = answer.data.tasks;
      problem = null;
    } else problem = options ? "beans.not_saved" : "care.unread";
    return answer;
  }

  async function send(task, what, body) {
    if (busy) return null;
    busy = true;
    redraw();
    const answer = await ask(`/care/${task.task}/${what}`, {
      method: "PUT",
      body: { ...body, profile_id: profileId() },
    });
    busy = false;
    redraw();
    if (answer?.ok) onSaved();
    return answer;
  }

  async function load() {
    await ask("/care");
    redraw();
  }

  return { load, redraw, send };
}
