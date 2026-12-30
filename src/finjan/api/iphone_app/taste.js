// What Gahwaji remembers of this person's taste (#74), under the chat, with Delete for each.
// Notes are saved only from a card in the chat (#71). The hub knows whose phone this is.

import { t } from "../i18n/strings.js";

const NOTES = "/phone/taste-notes";

/** The list. The arguments are as in chat.js. */
export function showTaste({ call, $, lang, problem }) {
  let owner = null;
  let notes = null; // the hub's last answer
  let failed = null;
  let busy = false;

  function redraw() {
    const rows = (notes ?? []).map(({ id, note }) => {
      const row = document.createElement("li");
      const words = document.createElement("span");
      words.dir = "auto";
      words.textContent = note;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button secondary";
      remove.textContent = t(lang(), "taste.delete");
      remove.ariaLabel = t(lang(), "taste.delete_one", { note });
      remove.disabled = busy;
      remove.onclick = () => ask(`${NOTES}/${id}`, { method: "DELETE" }, "taste.not_deleted");
      row.append(words, remove);
      return row;
    });
    $("taste-notes").replaceChildren(...rows);
    $("taste-empty").hidden = notes === null || notes.length > 0;
    $("taste-message").textContent = failed ? t(lang(), failed) : "";
    $("taste-message").hidden = failed === null;
  }

  async function ask(path, options, sorry) {
    const here = owner;
    busy = true;
    failed = null;
    redraw();
    let answer = null;
    try {
      answer = await call(path, options);
    } catch {
      answer = null;
    }
    if (owner !== here) return; // another person's phone screen by now
    busy = false;
    if (answer?.ok) notes = answer.data.notes;
    else failed = sorry;
    redraw();
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
    // Gone already, such as by Undo on its card: show the list as it is now.
    else if (answer?.status === 404 && options) await load();
  }

  const load = () => ask(NOTES, undefined, "taste.unread");

  return {
    load,
    redraw,
    open(profileId) {
      if (owner !== profileId) notes = null;
      owner = profileId;
      return load();
    },
    forget() {
      owner = null;
      notes = null;
      failed = null;
      busy = false;
      redraw();
    },
  };
}
