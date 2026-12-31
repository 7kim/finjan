// What the Pi's screensaver shows, chosen on the iPhone: one choice for everyone (decision 0084).

import { t } from "../i18n/strings.js";

const MODES = ["both", "bag", "examples"];

/** Show the panel. The rest is as in beans.js. */
export function showScreensaver({ call, $, profileId, lang }) {
  let mode = null; // the hub's last answer
  let note = null; // the key of the line under the choice

  function redraw() {
    $("saver-mode").replaceChildren(
      ...MODES.map((value) =>
        Object.assign(document.createElement("option"), { value, textContent: t(lang(), `saver.${value}`) }),
      ),
    );
    $("saver-mode").value = mode ?? "";
    $("saver-mode").disabled = mode === null;
    $("saver-note").textContent = note ? t(lang(), note) : "";
    $("saver-note").hidden = note === null;
  }

  async function ask(path, options) {
    try {
      const answer = await call(path, options);
      return answer?.ok ? answer.data : null;
    } catch {
      return null;
    }
  }

  async function load() {
    mode = (await ask("/idle"))?.screensaver?.mode ?? null;
    note = mode === null ? "saver.unread" : null;
    redraw();
  }

  async function save() {
    const body = { mode: $("saver-mode").value, profile_id: profileId };
    const saved = await ask("/screensaver", { method: "PUT", body });
    if (saved) mode = saved.mode;
    note = saved ? "saver.saved" : "beans.not_saved";
    redraw(); // after a failure this goes back to what the hub has
  }

  $("saver-mode").onchange = save;
  redraw();
  return { loaded: load(), redraw };
}
