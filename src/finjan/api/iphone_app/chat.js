// The chat with Gahwaji (#69). The conversation lives only in this page: the hub keeps none
// of it, so each question goes with the turns before it. "New chat" and closing Finjan forget it.

import { t } from "../i18n/strings.js";

const ANSWER_MS = 70000; // the hub gives up on a slow AI before this
const MOST_TURNS = 21; // the hub takes no more, and the first is always the person's
const MOST_TEXT = 20000;
const PROBLEMS = {
  ai_not_connected: "hub.ai_not_connected",
  ai_key_refused: "chat.key_refused",
  ai_limit_reached: "chat.limit_reached",
  ai_unavailable: "hub.ai_unavailable",
};

/** The chat. ``call``, ``$`` and ``lang`` as in beans.js; ``problem`` shows a lost sign-in. */
export function showChat({ call, $, lang, problem }) {
  let owner = null; // whose conversation this is
  let turns = [];
  let waiting = false;
  let note = null;

  function redraw() {
    const shown = turns.map(({ role, text }) => {
      const item = document.createElement("li");
      item.className = `turn ${role}`;
      const who = document.createElement("span");
      who.className = "label";
      who.textContent = t(lang(), role === "user" ? "chat.you" : "surface.gahwaji");
      const said = document.createElement("p");
      said.dir = "auto";
      said.textContent = text;
      item.append(who, said);
      return item;
    });
    $("chat-turns").replaceChildren(...shown);
    $("chat-empty").hidden = turns.length > 0;
    $("chat-new").hidden = turns.length === 0;
    $("chat-wait").textContent = waiting ? t(lang(), "chat.thinking") : "";
    $("chat-message").textContent = note ? t(lang(), note) : "";
    $("chat-message").hidden = note === null;
    for (const id of ["chat-text", "chat-send"]) $(id).disabled = waiting;
    return shown.at(-1);
  }

  function forget() {
    turns = [];
    waiting = false;
    note = null;
    $("chat-text").value = "";
    redraw();
  }

  async function send(event) {
    event.preventDefault();
    const text = $("chat-text").value.trim();
    if (!text || waiting) return;
    const asked = [...turns, { role: "user", text }];
    turns = asked;
    waiting = true;
    note = null;
    $("chat-text").value = "";
    redraw()?.scrollIntoView?.({ block: "nearest" });
    const messages = asked
      .slice(-MOST_TURNS)
      .map((turn) => ({ role: turn.role, text: turn.text.slice(0, MOST_TEXT) }));
    let answer = null;
    try {
      answer = await call("/phone/chat", { method: "POST", body: { messages }, timeoutMs: ANSWER_MS });
    } catch {
      answer = null;
    }
    // A new chat, or another person, since: this answer belongs to neither.
    if (turns !== asked) return;
    waiting = false;
    if (answer?.ok) {
      turns = [...asked, { role: "assistant", text: answer.data.text }];
      redraw()?.scrollIntoView?.({ block: "start" });
      return;
    }
    // The question goes back in the box, so sending again asks it once.
    turns = asked.slice(0, -1);
    $("chat-text").value = text;
    note = PROBLEMS[answer?.data?.error?.code] ?? "chat.no_reply";
    redraw();
    if (answer?.status === 401 || answer?.status === 403) problem(answer.status, answer.data);
  }

  $("chat-form").onsubmit = send;
  $("chat-new").onclick = forget;
  return {
    redraw,
    /** Show this person's conversation. Another person's on the same phone is forgotten. */
    open(profileId) {
      if (owner !== profileId) forget();
      owner = profileId;
      redraw();
    },
    forget,
  };
}
