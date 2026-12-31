// Connect Claude (#247, decision 0083): one line to run on a computer, and the computers connected.
//
// The line holds a one-time code. The computer swaps it for its own secret, which this
// phone never sees. The hub knows whose phone this is, so it lists only that person's.

import { errorMessage } from "./logic.js";
import { formatClock, formatDay, t } from "../i18n/strings.js";

const NAMES = { claude: "Claude", codex: "Codex" };

/** The line to run on the computer: short, as it may have to be typed. */
export const connectLine = (origin, code) => `curl -s ${origin}/connect | bash -s ${code}`;

/** ``call``, ``$`` and ``lang`` as in picks.js. */
export function showConnect({ call, $, lang, origin = globalThis.location?.origin }) {
  let made = null; // the code in the line
  let computers = null; // the hub's last answer
  let failed = null; // what went wrong, in the language shown
  let visit = 0;

  const when = (time) => `${formatDay(time, lang())}, ${formatClock(time)}`;

  function row(computer) {
    const item = document.createElement("li");
    const words = document.createElement("p");
    words.textContent = t(lang(), "connect.computer", {
      ai: NAMES[computer.ai],
      since: when(computer.signed_in_at),
      seen: when(computer.last_seen_at),
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "button secondary";
    remove.textContent = t(lang(), "water.remove");
    remove.addEventListener("click", async () => {
      remove.disabled = true;
      // Its own answer may be an error for one already gone: the list says what is left.
      if (await ask(`/phone/computers/${computer.id}`, "DELETE")) await load();
      else remove.disabled = false;
    });
    item.append(words, remove);
    return item;
  }

  function redraw() {
    $("connect-made").hidden = made === null;
    $("connect-line").textContent = made ? connectLine(origin, made.code) : "";
    $("connect-until").textContent = made
      ? t(lang(), "connect.until", { time: formatClock(made.expires_at) })
      : "";
    $("connect-message").textContent = failed ? failed(lang()) : "";
    $("connect-message").hidden = failed === null;
    $("connect-none").hidden = computers === null || computers.length > 0;
    $("connect-computers").replaceChildren(...(computers ?? []).map(row));
  }

  async function ask(path, method) {
    const now = visit;
    let answer = null;
    try {
      answer = await call(path, { method });
    } catch {
      answer = null;
    }
    if (now !== visit) return null;
    failed = answer?.ok
      ? null
      : (words) => (answer ? errorMessage(answer.data?.error, words) : t(words, "app.unreachable"));
    redraw();
    return answer?.ok ? answer.data : null;
  }

  async function load() {
    const found = await ask("/phone/computers", "GET");
    if (found) computers = found.phones;
    redraw();
  }

  async function make() {
    $("connect-make").disabled = true;
    const code = await ask("/phone/computers/code", "POST");
    $("connect-make").disabled = false;
    if (code) made = code;
    redraw();
  }

  function open() {
    visit += 1;
    made = null;
    computers = null;
    failed = null;
    $("connect-make").disabled = false;
    redraw();
    return load();
  }

  $("connect-make").addEventListener("click", make);
  $("connect-check").addEventListener("click", load);

  return { open, redraw };
}
